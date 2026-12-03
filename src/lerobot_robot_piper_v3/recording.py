"""Bounded PiPER recording with explicit pause/save/reset/resume boundaries.

This entry point uses LeRobot's real Robot, Teleoperator and LeRobotDataset
interfaces. It does not replace or monkeypatch the upstream record command.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import logging
import math
import select
import signal
import sys
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import draccus
from lerobot.configs.video import RGBEncoderConfig
from lerobot.datasets.lerobot_dataset import LeRobotDataset
from lerobot.robots.config import RobotConfig
from lerobot.teleoperators.config import TeleoperatorConfig
from lerobot.utils.constants import DEFAULT_FEATURES
from lerobot.utils.feature_utils import build_dataset_frame, hw_to_dataset_features
from lerobot.utils.import_utils import make_device_from_device_class, register_third_party_plugins

from .devices import (
    BiPiperV3FollowerConfig,
    BiPiperV3LeaderConfig,
    PiperV3FollowerConfig,
    PiperV3LeaderConfig,
    _ports,
)

logger = logging.getLogger(__name__)
DATASET_UNITS = {"joint_position": "degree", "gripper_position": "mm"}
DATASET_SCHEMA_VERSION = 1
ACTION_SEMANTICS = "absolute_targets"
_SESSION_FILE = "meta/piper_v3_recording.json"
CONTRACT_FILE = "meta/piper_v3_contract.json"


def _positive(value: int | float, name: str, *, allow_zero: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if value < 0 or (value == 0 and not allow_zero):
        raise ValueError(f"{name} must be {'nonnegative' if allow_zero else 'positive'}")


@dataclass(kw_only=True)
class RecordDatasetConfig:
    repo_id: str
    root: Path
    single_task: str
    num_episodes: int = 1
    episode_time_s: float = 10.0
    reset_time_s: float = 5.0
    video: bool = True
    vcodec: str = "h264"
    image_writer_threads: int = 4

    def __post_init__(self) -> None:
        self.root = Path(self.root).expanduser().resolve()
        if len(self.repo_id.split("/")) != 2 or any(not part.strip() for part in self.repo_id.split("/")):
            raise ValueError("dataset.repo_id must have the form 'owner/dataset_name'")
        if not self.single_task.strip():
            raise ValueError("dataset.single_task must describe the recorded task")
        for name in ("num_episodes", "image_writer_threads"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"dataset.{name} must be a positive integer")
        _positive(self.episode_time_s, "dataset.episode_time_s")
        _positive(self.reset_time_s, "dataset.reset_time_s", allow_zero=True)


@dataclass(kw_only=True)
class RecordConfig:
    robot: RobotConfig
    teleop: TeleoperatorConfig
    dataset: RecordDatasetConfig
    fps: int = 30
    resume: bool = False
    wait_for_enter: bool | None = None
    reset_timeout_s: float = 120.0

    def __post_init__(self) -> None:
        if not isinstance(self.robot, (PiperV3FollowerConfig, BiPiperV3FollowerConfig)):
            raise ValueError("piper-v3-record requires a PiPER V3 follower configuration")
        if not isinstance(self.teleop, (PiperV3LeaderConfig, BiPiperV3LeaderConfig)):
            raise ValueError("piper-v3-record requires a PiPER V3 leader configuration")
        if isinstance(self.fps, bool) or not isinstance(self.fps, int) or self.fps <= 0:
            raise ValueError("fps must be a positive integer")
        if 1 / self.fps >= self.robot.command_timeout_s:
            raise ValueError("The frame interval must be shorter than robot.command_timeout_s")
        if not self.robot.allow_motion:
            raise ValueError("Recording sends targets; explicitly set --robot.allow_motion=true")
        if self.robot.backend != self.teleop.backend:
            raise ValueError("A recording session cannot mix mock and real arm backends")
        robot_ports, teleop_ports = _ports(self.robot), _ports(self.teleop)
        if set(robot_ports) != set(teleop_ports):
            raise ValueError("Robot and teleoperator must use the same single-arm or bimanual layout")
        all_ports = [*robot_ports.values(), *teleop_ports.values()]
        if len(set(all_ports)) != len(all_ports):
            raise ValueError("Every leader and follower must use a distinct CAN port")
        _positive(self.reset_timeout_s, "reset_timeout_s")
        if self.wait_for_enter is None:
            self.wait_for_enter = self.robot.backend == "real"
        if self.dataset.video:
            for name, camera in self.robot.cameras.items():
                if camera.width % 2 or camera.height % 2:
                    raise ValueError(
                        f"Video camera {name!r} needs even width and height for yuv420p encoding"
                    )


@dataclass(frozen=True)
class RecordResult:
    dataset_root: str
    episodes_recorded: int
    frames_recorded: int
    total_episodes: int
    total_frames: int
    interrupted: bool
    timing_overruns: int


def _data_source(config: RecordConfig) -> dict[str, Any]:
    return {
        "robot": config.robot.backend,
        "teleop": config.teleop.backend,
        "cameras": {
            name: "mock" if camera.type == "piper_mock" else "real"
            for name, camera in config.robot.cameras.items()
        },
    }


def _feature_signature(features: dict[str, dict]) -> dict[str, dict]:
    return {
        key: {"dtype": feature["dtype"], "shape": list(feature["shape"]), "names": feature.get("names")}
        for key, feature in features.items()
        if key not in DEFAULT_FEATURES
    }


def _dataset_contract(config: RecordConfig) -> dict[str, Any]:
    event_input = config.teleop.leader_input_mode == "event_hold"
    return {
        "piper_v3_units": dict(DATASET_UNITS),
        "piper_v3_schema_version": DATASET_SCHEMA_VERSION,
        "piper_v3_action_semantics": ACTION_SEMANTICS,
        "piper_v3_data_source": _data_source(config),
        "piper_v3_repo_id": config.dataset.repo_id,
        "piper_v3_timestamp_semantics": "nominal_frame_index_divided_by_fps",
        "piper_v3_leader_input_semantics": "event_target_hold" if event_input else "continuous_samples",
        "piper_v3_leader_idle_liveness": "unknown" if event_input else "periodic_frames",
    }


def _normalized_input_contract(contract: dict[str, Any]) -> dict[str, Any]:
    """Interpret untouched 0.2.0 contracts as their original periodic input.

    Normalize only in memory: resuming a legacy dataset must not rewrite its
    provenance. A partially present or changed input contract still fails the
    exact compatibility check.
    """
    result = dict(contract)
    if "piper_v3_leader_input_semantics" not in result and "piper_v3_leader_idle_liveness" not in result:
        result.update(
            piper_v3_leader_input_semantics="continuous_samples",
            piper_v3_leader_idle_liveness="periodic_frames",
        )
    return result


def _validate_resume(config: RecordConfig, robot: Any, features: dict) -> None:
    """Reject a mismatched or unfinished dataset before opening any hardware."""
    info_path = config.dataset.root / "meta/info.json"
    if not info_path.is_file():
        raise FileNotFoundError(f"Resume requires an existing local dataset: {info_path}")
    info = json.loads(info_path.read_text(encoding="utf-8"))
    expected = {
        "robot_type": robot.robot_type,
        "fps": config.fps,
    }
    for key, value in expected.items():
        if info.get(key) != value:
            raise ValueError(f"Cannot resume: metadata {key!r} does not match this session")
    if _feature_signature(info["features"]) != _feature_signature(features):
        raise ValueError("Cannot resume: action/state channel order or camera features differ")
    contract_path = config.dataset.root / CONTRACT_FILE
    if not contract_path.is_file():
        raise ValueError(f"Cannot resume: dataset is missing its physical-unit contract ({CONTRACT_FILE})")
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    if _normalized_input_contract(contract) != _dataset_contract(config):
        raise ValueError(
            "Cannot resume: physical units, action semantics, leader input semantics or data source do not match"
        )
    session_path = config.dataset.root / _SESSION_FILE
    if session_path.is_file():
        session = json.loads(session_path.read_text(encoding="utf-8"))
        if session.get("state") != "closed":
            raise ValueError("Previous recording was not finalized; inspect the dataset before resuming")
    _validate_local_storage(config.dataset.root, info)


def _validate_local_storage(root: Path, info: dict) -> None:
    """Check local episode references, Parquet footers and video headers.

    This is a structural check before hardware connection, not a complete scan
    of every video frame or a cryptographic integrity check.
    """
    import av
    import pyarrow.parquet as pq

    def local_path(relative: str) -> Path:
        path = (root / relative).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError(f"Cannot resume: required local dataset file is missing: {relative}")
        return path

    try:
        if info["total_tasks"]:
            tasks = pq.ParquetFile(local_path("meta/tasks.parquet"))
            if tasks.metadata.num_rows != info["total_tasks"]:
                raise ValueError("Cannot resume: task metadata row count differs")
        if not info["total_episodes"]:
            if info["total_frames"]:
                raise ValueError("Cannot resume: frames exist without episode metadata")
            return
        json.loads(local_path("meta/stats.json").read_text(encoding="utf-8"))
        episode_files = sorted((root / "meta/episodes").rglob("*.parquet"))
        if not episode_files:
            raise ValueError("Cannot resume: local episode metadata is missing")
        episodes = []
        for path in episode_files:
            parquet = pq.ParquetFile(path)
            columns = [name for name in parquet.schema_arrow.names if not name.startswith("stats/")]
            episodes.extend(parquet.read(columns=columns).to_pylist())
        episodes.sort(key=lambda row: row["episode_index"])
        if [row["episode_index"] for row in episodes] != list(range(info["total_episodes"])):
            raise ValueError("Cannot resume: episode indices are incomplete or duplicated")
        data_lengths: dict[Path, int] = {}
        videos: dict[Path, tuple[str, float]] = {}
        frame_index = 0
        video_features = {key: value for key, value in info["features"].items() if value["dtype"] == "video"}
        for episode in episodes:
            length = episode["length"]
            if (
                length <= 0
                or episode["dataset_from_index"] != frame_index
                or episode["dataset_to_index"] != frame_index + length
            ):
                raise ValueError("Cannot resume: episode frame ranges are inconsistent")
            frame_index += length
            data_path = local_path(
                info["data_path"].format(
                    chunk_index=episode["data/chunk_index"], file_index=episode["data/file_index"]
                )
            )
            data_lengths[data_path] = data_lengths.get(data_path, 0) + length
            for key in video_features:
                prefix = f"videos/{key}"
                path = local_path(
                    info["video_path"].format(
                        video_key=key,
                        chunk_index=episode[f"{prefix}/chunk_index"],
                        file_index=episode[f"{prefix}/file_index"],
                    )
                )
                end = episode[f"{prefix}/to_timestamp"]
                videos[path] = (key, max(end, videos.get(path, (key, 0.0))[1]))
        if frame_index != info["total_frames"]:
            raise ValueError("Cannot resume: metadata total_frames differs from episode ranges")
        for path, length in data_lengths.items():
            if pq.ParquetFile(path).metadata.num_rows != length:
                raise ValueError(f"Cannot resume: Parquet row count differs for {path.name}")
        for path, (key, required_duration) in videos.items():
            with av.open(str(path)) as container:
                stream = container.streams.video[0]
                height, width, _ = video_features[key]["shape"]
                if (stream.height, stream.width) != (height, width):
                    raise ValueError(f"Cannot resume: video dimensions differ for {key}")
                if (
                    stream.duration is None
                    or float(stream.duration * stream.time_base) + 1 / info["fps"] < required_duration
                ):
                    raise ValueError(
                        f"Cannot resume: video duration is shorter than episode references for {key}"
                    )
    except (OSError, KeyError, IndexError) as exc:
        raise ValueError(f"Cannot resume: local dataset storage is incomplete or unreadable: {exc}") from exc


def _session_state(root: Path, state: str, **fields: Any) -> None:
    path = root / _SESSION_FILE
    temp_path = path.with_suffix(".tmp")
    temp_path.write_text(json.dumps({"state": state, **fields}, indent=2) + "\n", encoding="utf-8")
    temp_path.replace(path)


@contextlib.contextmanager
def _dataset_lock(root: Path):
    """Prevent two instances of this recorder from appending concurrently."""
    root.parent.mkdir(parents=True, exist_ok=True)
    lock_path = root.parent / f".{root.name}.piper-v3-record.lock"
    with lock_path.open("a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f"Another PiPER recorder is writing {root}") from exc
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _open_dataset(config: RecordConfig, robot: Any, features: dict) -> LeRobotDataset:
    options = {
        "repo_id": config.dataset.repo_id,
        "root": config.dataset.root,
        "video_backend": "pyav",
        "rgb_encoder": RGBEncoderConfig(vcodec=config.dataset.vcodec),
        "encoder_threads": 1,
        "image_writer_threads": config.dataset.image_writer_threads if robot.cameras else 0,
    }
    if config.resume:
        _validate_resume(config, robot, features)
        return LeRobotDataset.resume(**options)
    if config.dataset.root.exists():
        raise FileExistsError("Dataset directory already exists; choose a new root or use --resume=true")
    dataset = LeRobotDataset.create(
        **options,
        fps=config.fps,
        features=features,
        robot_type=robot.robot_type,
        use_videos=config.dataset.video,
    )
    # LeRobot 0.7 has a typed DatasetInfo; unknown info.json fields are dropped
    # on reload. Keep physical-unit provenance in a stable companion document.
    try:
        (dataset.root / CONTRACT_FILE).write_text(
            json.dumps(_dataset_contract(config), indent=2) + "\n", encoding="utf-8"
        )
    except BaseException:
        try:
            dataset.finalize()
        except Exception:
            logger.exception("Dataset cleanup failed after contract creation failed")
        raise
    return dataset


def _wait_ready(config: RecordConfig, robot: Any, stop: threading.Event, *, initial: bool) -> None:
    """Keep reading feedback while paused; never move an arm for a reset."""
    if not initial and config.dataset.reset_time_s:
        deadline = time.monotonic() + config.dataset.reset_time_s
        while not stop.is_set() and time.monotonic() < deadline:
            robot.get_observation()
            stop.wait(min(0.05, max(0.0, deadline - time.monotonic())))
    if not config.wait_for_enter or stop.is_set():
        return
    print("Align each leader with its follower. Press Enter to start the next episode, or Ctrl+C to finish.")
    deadline = time.monotonic() + config.reset_timeout_s
    while not stop.is_set():
        if time.monotonic() >= deadline:
            raise TimeoutError("Operator confirmation timed out while motion was paused")
        robot.get_observation()
        if select.select([sys.stdin], [], [], 0.05)[0]:
            if not sys.stdin.readline():
                raise EOFError("Operator input closed while motion was paused")
            return


def record(config: RecordConfig, *, stop_event: threading.Event | None = None) -> RecordResult:
    """Record complete episodes locally and discard an interrupted partial one.

    ``num_episodes`` is the number of *additional* episodes in this invocation.
    Saved actions are the physical targets accepted by ``robot.send_action``.
    Dataset timestamps follow LeRobot's nominal frame-index/FPS convention;
    they are not hardware capture timestamps.
    """
    stop = stop_event if stop_event is not None else threading.Event()
    if config.wait_for_enter and not sys.stdin.isatty():
        raise ValueError(
            "Operator confirmation requires a terminal; use --wait_for_enter=false for batch mode"
        )
    robot = make_device_from_device_class(config.robot)
    teleop = make_device_from_device_class(config.teleop)
    if list(robot.action_features) != list(teleop.action_features):
        raise ValueError("Leader and follower action channel order must match")
    features = {
        **hw_to_dataset_features(robot.action_features, "action"),
        **hw_to_dataset_features(robot.observation_features, "observation", use_video=config.dataset.video),
    }
    with _dataset_lock(config.dataset.root):
        dataset = _open_dataset(config, robot, features)
        initial_episodes, initial_frames = dataset.meta.total_episodes, dataset.meta.total_frames
        frames_per_episode = math.ceil(config.dataset.episode_time_s * config.fps)
        overruns = 0
        interrupted = False
        save_failed = False
        phase = "preparing"
        failure: BaseException | None = None
        try:
            _session_state(dataset.root, "recording", phase=phase)
            # Dataset writers and camera warmup are prepared before any target.
            teleop.connect()
            robot.connect()
            robot.pause_motion()
            warmup_observation = robot.get_observation()
            build_dataset_frame(features, warmup_observation, "observation")
            build_dataset_frame(features, teleop.get_action(), "action")

            for episode in range(config.dataset.num_episodes):
                _wait_ready(config, robot, stop, initial=episode == 0)
                if stop.is_set():
                    interrupted = True
                    break
                phase = "capturing"
                _session_state(dataset.root, "recording", phase=phase)
                robot.resume_motion()
                for _ in range(frames_per_episode):
                    if stop.is_set():
                        interrupted = True
                        break
                    tick = time.monotonic()
                    observation = robot.get_observation()
                    action = teleop.get_action()
                    if stop.is_set():
                        interrupted = True
                        break
                    sent_action = robot.send_action(action)
                    frame = {
                        **build_dataset_frame(features, observation, "observation"),
                        **build_dataset_frame(features, sent_action, "action"),
                        "task": config.dataset.single_task,
                    }
                    dataset.add_frame(frame)
                    remaining = 1 / config.fps - (time.monotonic() - tick)
                    if remaining > 0:
                        stop.wait(remaining)
                    else:
                        overruns += 1
                # Pause before disk writes, encoding, operator input or reset.
                robot.pause_motion()
                if interrupted or stop.is_set():
                    interrupted = True
                    break
                phase = "saving"
                _session_state(dataset.root, "recording", phase=phase)
                try:
                    dataset.save_episode(parallel_encoding=False)
                except BaseException:
                    save_failed = True
                    raise
                phase = "paused"
                _session_state(dataset.root, "recording", phase=phase)
                logger.info(
                    "Saved episode %d with %d frames", dataset.meta.total_episodes - 1, frames_per_episode
                )
                if stop.is_set():
                    interrupted = True
                    break
        except KeyboardInterrupt:
            interrupted = True
        except BaseException as exc:
            failure = exc
            raise
        finally:
            # Close command-producing devices before potentially slow finalization.
            cleanup_errors: list[BaseException] = []
            try:
                if robot.is_connected and not robot.is_motion_paused:
                    robot.pause_motion()
            except Exception:
                logger.exception("Could not pause a faulted session; closing its connections")
            for device in (robot, teleop):
                try:
                    device.disconnect()
                except BaseException as exc:
                    cleanup_errors.append(exc)
                    logger.exception("Device cleanup failed; continuing dataset finalization")
            finalized = False
            try:
                if dataset.has_pending_frames():
                    # Drain pending image writes before removing temporary images.
                    if dataset.writer.image_writer is not None:
                        dataset.writer.image_writer.wait_until_done()
                    dataset.clear_episode_buffer()
                dataset.finalize()
                finalized = True
            except BaseException as exc:
                cleanup_errors.append(exc)
                logger.exception("Dataset finalization failed; inspect it before resuming")
            finally:
                try:
                    _session_state(
                        dataset.root,
                        "closed" if finalized and not save_failed else "needs_review",
                        outcome="failed"
                        if failure is not None or save_failed or cleanup_errors
                        else "interrupted"
                        if interrupted
                        else "complete",
                        total_episodes=dataset.meta.total_episodes,
                        total_frames=dataset.meta.total_frames,
                    )
                except BaseException as exc:
                    cleanup_errors.append(exc)
                    logger.exception("Could not persist the recording outcome")
            if cleanup_errors and failure is None:
                raise BaseExceptionGroup("Recording cleanup encountered errors", cleanup_errors)
        return RecordResult(
            dataset_root=str(dataset.root),
            episodes_recorded=dataset.meta.total_episodes - initial_episodes,
            frames_recorded=dataset.meta.total_frames - initial_frames,
            total_episodes=dataset.meta.total_episodes,
            total_frames=dataset.meta.total_frames,
            interrupted=interrupted,
            timing_overruns=overruns,
        )


@contextlib.contextmanager
def _stop_signals(stop: threading.Event):
    # A stop request during save is deferred until that episode has finalized.
    # Interrupting LeRobot's writer halfway through a save is not transactional.
    previous = {}

    def request_stop(signum, frame):
        stop.set()

    try:
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous[signum] = signal.signal(signum, request_stop)
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def main() -> None:
    # Register supported live-camera configuration types without opening devices.
    from lerobot.cameras.opencv import OpenCVCameraConfig  # noqa: F401
    from lerobot.cameras.realsense import RealSenseCameraConfig  # noqa: F401

    register_third_party_plugins()
    config = draccus.parse(RecordConfig)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    stop = threading.Event()
    with _stop_signals(stop):
        result = record(config, stop_event=stop)
    print(json.dumps(asdict(result), indent=2))
    if result.interrupted:
        raise SystemExit(130)


if __name__ == "__main__":
    main()
