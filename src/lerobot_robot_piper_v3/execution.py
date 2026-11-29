"""Finite replay and policy rollout using the pinned LeRobot 0.7.0 interfaces.

All file/schema/model loading precedes CAN connection. The normal PiPER startup,
freshness, tracking and rate guards remain active during execution. Closing a
connection sends no park/zero/disable command and does not promise a physical stop.
"""

import hashlib
import json
import logging
import math
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np

from .config_execution import (
    ExecutionDatasetConfig,
    PreparePolicyConfig,
    ReplayConfig,
    RolloutConfig,
    positive_number,
)
from .devices import BiPiperV3Follower, BiPiperV3FollowerConfig, PiperV3Follower, PiperV3FollowerConfig
from .model import AXES, Limits, SafetyFault

logger = logging.getLogger(__name__)
UNITS = {"joint_position": "degree", "gripper_position": "mm"}
_TIMESTAMP_TOLERANCE_S = 1e-3


@dataclass(frozen=True)
class SourceSchema:
    info: dict[str, Any]
    features: dict[str, dict]
    action_names: tuple[str, ...]
    state_names: tuple[str, ...]
    fps: float


@dataclass(frozen=True)
class ReplayPlan:
    schema: SourceSchema
    actions: tuple[tuple[float, ...], ...]
    timestamps: tuple[float, ...]
    fps: float


def _make_robot(config):
    if not isinstance(config, (PiperV3FollowerConfig, BiPiperV3FollowerConfig)):
        raise ValueError("Execution requires piper_v3_follower or bi_piper_v3_follower")
    config.validate_follower()
    if not config.allow_motion:
        raise ValueError("Execution requires explicit --robot.allow_motion=true, including mock runs")
    cls = BiPiperV3Follower if isinstance(config, BiPiperV3FollowerConfig) else PiperV3Follower
    return cls(config)


def _named_vector_feature(features: dict, key: str, expected: tuple[str, ...]) -> tuple[str, ...]:
    feature = features.get(key, {})
    names = feature.get("names")
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise ValueError(f"{key} must declare ordered channel names")
    if tuple(names) != expected:
        raise ValueError(f"{key} channel names/order must exactly match this robot: {list(expected)}")
    if feature.get("dtype") != "float32" or tuple(feature.get("shape", ())) != (len(names),):
        raise ValueError(f"{key} must have float32 shape ({len(names)},)")
    return tuple(names)


def load_source_schema(source: ExecutionDatasetConfig, robot) -> SourceSchema:
    path = source.root / "meta" / "info.json"
    if not path.is_file():
        raise FileNotFoundError(f"Local dataset metadata is missing: {path}")
    info = json.loads(path.read_text(encoding="utf-8"))
    contract_path = source.root / "meta" / "piper_v3_contract.json"
    if not contract_path.is_file():
        raise FileNotFoundError(f"PiPER dataset contract is missing: {contract_path}")
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    if contract.get("piper_v3_units") != UNITS:
        raise ValueError(
            f"Dataset must declare piper_v3_units={UNITS}; normalized/radian data is not accepted"
        )
    if (
        contract.get("piper_v3_schema_version") != 1
        or contract.get("piper_v3_action_semantics") != "absolute_targets"
    ):
        raise ValueError("Dataset must declare PiPER schema version 1 and absolute_targets action semantics")
    if info.get("robot_type") != robot.robot_type:
        raise ValueError(f"Dataset robot_type must be {robot.robot_type!r}")
    fps = info.get("fps")
    positive_number(fps, "dataset fps")
    features = info.get("features")
    if not isinstance(features, dict):
        raise ValueError("Dataset features must be a dictionary")
    action_names = _named_vector_feature(features, "action", tuple(robot.action_features))
    state_names = _named_vector_feature(features, "observation.state", tuple(robot.action_features))
    return SourceSchema(info, features, action_names, state_names, float(fps))


def _effective_fps(requested: float | None, schema: SourceSchema, limits: Limits, *, replay: bool) -> float:
    fps = schema.fps if requested is None else requested
    positive_number(fps, "fps")
    if replay and fps > schema.fps:
        raise ValueError("Replay fps cannot exceed the recorded fps; speeding up targets is not supported")
    if not replay and not math.isclose(fps, schema.fps, rel_tol=0, abs_tol=1e-9):
        raise ValueError("Policy fps must match the training dataset fps")
    if 1.0 / fps >= limits.command_timeout_s:
        raise ValueError("fps is too low for robot.command_timeout_s; command deadlines remain enforced")
    return float(fps)


def _finite_vector(value, length: int, label: str) -> tuple[float, ...]:
    if hasattr(value, "detach"):
        value = value.detach().cpu().numpy()
    array = np.asarray(value)
    if array.shape != (length,) or array.dtype.kind not in "fiu" or not np.isfinite(array).all():
        raise ValueError(f"{label} must be a finite numeric vector of shape ({length},)")
    return tuple(float(x) for x in array)


def _axis_limit(name: str, limits: Limits) -> tuple[float, float, float]:
    axis = name.removesuffix(".pos").split(".")[-1]
    if axis == "gripper":
        return limits.gripper_min_mm, limits.gripper_max_mm, limits.max_target_rate_mm_s
    idx = AXES.index(axis)
    return limits.joint_min_deg[idx], limits.joint_max_deg[idx], limits.max_target_rate_deg_s


def _validate_values(values: tuple[float, ...], names: tuple[str, ...], limits: Limits, label: str) -> None:
    for name, value in zip(names, values, strict=True):
        lower, upper, _ = _axis_limit(name, limits)
        if not lower <= value <= upper:
            raise ValueError(f"{label}: {name}={value} is outside [{lower}, {upper}] in degree/mm units")


def _scalar(row: dict, key: str, *, integer: bool = False) -> float | int:
    value = row[key]
    if hasattr(value, "detach"):
        value = value.detach().cpu().numpy()
    array = np.asarray(value)
    if array.size != 1 or array.dtype.kind not in "fiu" or not np.isfinite(array).all():
        raise ValueError(f"Dataset {key} must be a finite scalar")
    number = float(array.reshape(-1)[0])
    if integer:
        if number != int(number):
            raise ValueError(f"Dataset {key} must be an integer")
        return int(number)
    return number


def _local_replay_rows(source: ExecutionDatasetConfig):
    # The public LeRobotDataset constructor downloads missing files. Use its
    # same pinned metadata/reader classes, with download disabled explicitly,
    # so a damaged local dataset fails before hardware is opened.
    from lerobot.datasets.dataset_metadata import LeRobotDatasetMetadata
    from lerobot.datasets.dataset_reader import DatasetReader
    from lerobot.datasets.storage import DEFAULT_STORAGE_FORMAT

    class LocalMetadata(LeRobotDatasetMetadata):
        def _pull_from_repo(self, *args, **kwargs):
            raise FileNotFoundError(f"Incomplete local dataset metadata: {self.root}")

    meta = LocalMetadata(source.repo_id, root=source.root, revision="local")
    if meta.storage_format != DEFAULT_STORAGE_FORMAT:
        raise ValueError("Replay currently supports the standard local LeRobot parquet storage format")
    if source.episode >= meta.total_episodes:
        raise ValueError(f"Episode {source.episode} is outside this dataset")
    reader = DatasetReader(
        meta=meta,
        root=source.root,
        episodes=[source.episode],
        tolerance_s=_TIMESTAMP_TOLERANCE_S,
        video_backend="pyav",
        delta_timestamps=None,
        image_transforms=None,
    )
    # Selecting columns before iteration avoids image/video decoding during replay.
    rows = reader.load_and_activate().select_columns(
        ["action", "observation.state", "timestamp", "frame_index", "episode_index", "index"]
    )
    expected = next(
        (int(item["length"]) for item in meta.episodes if int(item["episode_index"]) == source.episode),
        None,
    )
    if not len(rows) or expected is None or len(rows) != expected:
        raise ValueError("Episode data is missing, incomplete, or disagrees with episode metadata")
    return rows


def prepare_replay(config: ReplayConfig, robot) -> ReplayPlan:
    """Validate the entire selected episode before connection or the first write."""
    schema = load_source_schema(config.dataset, robot)
    limits = config.robot.make_limits()
    fps = _effective_fps(config.fps, schema, limits, replay=True)
    rows = _local_replay_rows(config.dataset)
    actions, timestamps = [], []
    first_index = None
    previous = None
    for idx, row in enumerate(rows):
        if _scalar(row, "episode_index", integer=True) != config.dataset.episode:
            raise ValueError("Replay contains a different episode")
        if _scalar(row, "frame_index", integer=True) != idx:
            raise ValueError("Replay frame_index must be contiguous and start at zero")
        absolute_index = _scalar(row, "index", integer=True)
        first_index = absolute_index if first_index is None else first_index
        if absolute_index != first_index + idx:
            raise ValueError("Replay absolute indices must be contiguous and ordered")
        timestamp = _scalar(row, "timestamp")
        if timestamp < 0 or abs(timestamp - idx / schema.fps) > _TIMESTAMP_TOLERANCE_S:
            raise ValueError("Replay timestamps must be ordered and match frame_index / recorded fps")
        values = _finite_vector(row["action"], len(schema.action_names), f"frame {idx} action")
        state = _finite_vector(row["observation.state"], len(schema.state_names), f"frame {idx} state")
        _validate_values(values, schema.action_names, limits, f"frame {idx} action")
        _validate_values(state, schema.state_names, limits, f"frame {idx} state")
        if previous is not None:
            for name, value, prior in zip(schema.action_names, values, previous, strict=True):
                if abs(value - prior) > _axis_limit(name, limits)[2] / fps + 1e-6:
                    raise ValueError(
                        f"Replay target jump at frame {idx}, {name}, exceeds the configured rate"
                    )
        previous = values
        actions.append(values)
        timestamps.append(float(timestamp))
    return ReplayPlan(schema, tuple(actions), tuple(timestamps), fps)


def _wait_tick(origin: float, index: int, fps: float, end: float) -> bool:
    deadline = origin + index / fps
    now = time.monotonic()
    if deadline >= end or now >= end:
        return False
    if index and now - deadline > max(1.0 / fps, 0.02):
        raise SafetyFault("Execution missed its cadence; refusing a burst of catch-up commands")
    if deadline > now:
        time.sleep(min(deadline, end) - now)
    return time.monotonic() < end


def _result(mode: str, robot, steps: int, fps: float, start: float, reason: str, last_action: dict) -> dict:
    return {
        "mode": mode,
        "steps": steps,
        "action_dimensions": len(robot.action_features),
        "hardware_opened": robot.config.backend == "real",
        "backend": robot.config.backend,
        "fps": fps,
        "elapsed_s": round(time.monotonic() - start, 6),
        "stop_reason": reason,
        "last_action": last_action,
    }


def run_replay(config: ReplayConfig, *, robot=None) -> dict:
    selected = _make_robot(config.robot) if robot is None else robot
    if not config.robot.allow_motion:
        raise ValueError("Replay requires explicit robot.allow_motion=true")
    plan = prepare_replay(config, selected)
    steps, last_action, reason = 0, {}, "episode_end"
    try:
        selected.connect()
        start = time.monotonic()
        origin = start
        for idx, values in enumerate(plan.actions):
            if steps >= config.max_steps:
                reason = "max_steps"
                break
            if not _wait_tick(origin, idx, plan.fps, start + config.max_duration_s):
                reason = "max_duration_s"
                break
            action = dict(zip(plan.schema.action_names, values, strict=True))
            last_action = selected.send_action(action)
            steps += 1
            if steps == 1:
                # Initial enable is bounded separately and can be slower than one
                # control tick. Active cadence starts at the first accepted target.
                origin = time.monotonic()
        return _result("replay", selected, steps, plan.fps, start, reason, last_action)
    finally:
        selected.disconnect()


def _processor_files(path: Path, filename: str) -> dict:
    config_path = path / filename
    if not config_path.is_file():
        raise FileNotFoundError(f"Checkpoint processor is missing: {config_path}")
    pipeline = json.loads(config_path.read_text(encoding="utf-8"))
    for step in pipeline.get("steps", []):
        state_file = step.get("state_file")
        if state_file:
            full = (path / state_file).resolve()
            if not full.is_relative_to(path.resolve()) or not full.is_file():
                raise FileNotFoundError(f"Missing or external processor state file: {state_file}")
    return pipeline


def _policy_contract(path: Path, source: ExecutionDatasetConfig, schema: SourceSchema) -> dict:
    """Bind the concrete checkpoint bytes to the training dataset's channel order."""
    training_path = path / "train_config.json"
    if not training_path.is_file():
        raise FileNotFoundError("Policy preparation requires the upstream train_config.json")
    training = json.loads(training_path.read_text(encoding="utf-8"))
    if (training.get("dataset") or {}).get("repo_id") != source.repo_id:
        raise ValueError("Reference dataset.repo_id disagrees with checkpoint train_config.json")
    model_config = json.loads((path / "config.json").read_text(encoding="utf-8"))
    trained_policy = training.get("policy") or {}
    for key in ("type", "input_features", "output_features"):
        if trained_policy.get(key) != model_config.get(key):
            raise ValueError(f"Checkpoint config.{key} disagrees with its saved training configuration")
    output = (model_config.get("output_features") or {}).get("action", {})
    if output.get("type") != "ACTION" or tuple(output.get("shape", ())) != (len(schema.action_names),):
        raise ValueError("Checkpoint action shape/type disagrees with the training dataset")
    files = {"config.json", "model.safetensors", "train_config.json"}
    for filename in ("policy_preprocessor.json", "policy_postprocessor.json"):
        files.add(filename)
        pipeline = _processor_files(path, filename)
        files.update(step["state_file"] for step in pipeline.get("steps", []) if step.get("state_file"))
    hashes = {}
    for filename in sorted(files):
        with (path / filename).open("rb") as stream:
            hashes[filename] = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "schema_version": 1,
        "dataset_repo_id": source.repo_id,
        "robot_type": schema.info["robot_type"],
        "fps": schema.fps,
        "features": schema.features,
        "piper_v3_units": UNITS,
        "piper_v3_action_semantics": "absolute_targets",
        "checkpoint_sha256": hashes,
    }


def write_policy_contract(policy_path: Path, dataset_root: Path, repo_id: str) -> dict:
    """Run immediately after training against that same finalized dataset.

    Native ACT checkpoints do not retain channel names. This explicit preparation
    step records their canonical training order and pins the checkpoint/processor
    bytes. It is not a signature proving an arbitrary model's training history.
    No robot or camera is constructed or opened here.
    """
    policy_path = Path(policy_path).expanduser()
    source = ExecutionDatasetConfig(repo_id=repo_id, root=dataset_root)
    info = json.loads((source.root / "meta" / "info.json").read_text(encoding="utf-8"))
    robot_type = info.get("robot_type")
    if robot_type == "bi_piper_v3_follower":
        prefixes = ("left.", "right.")
    elif robot_type == "piper_v3_follower":
        prefixes = ("",)
    else:
        raise ValueError("Policy preparation requires a PiPER V3 follower dataset")
    features = {f"{prefix}{axis}.pos": float for prefix in prefixes for axis in AXES}
    schema = load_source_schema(source, SimpleNamespace(robot_type=robot_type, action_features=features))
    contract = _policy_contract(policy_path, source, schema)
    destination = policy_path / "piper_v3_policy_contract.json"
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(contract, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(destination)
    return {
        "mode": "prepare_policy",
        "hardware_opened": False,
        "dataset_repo_id": repo_id,
        "contract_path": str(destination.resolve()),
        "action_dimensions": len(schema.action_names),
    }


def _verify_policy_contract(path: Path, source: ExecutionDatasetConfig, schema: SourceSchema) -> None:
    contract_path = path / "piper_v3_policy_contract.json"
    if not contract_path.is_file():
        raise FileNotFoundError(
            "Policy channel contract is missing; run piper-v3-prepare-policy immediately after training "
            "with the same dataset, checkpoint and processors"
        )
    stored = json.loads(contract_path.read_text(encoding="utf-8"))
    if stored != _policy_contract(path, source, schema):
        raise ValueError(
            "Policy contract mismatch: dataset schema/order/units/fps or checkpoint bytes changed"
        )


class LocalPolicyRunner:
    """Load the actual pretrained policy plus its saved normalizer pipelines."""

    def __init__(self, config: RolloutConfig, schema: SourceSchema, robot) -> None:
        import torch
        from lerobot.configs import FeatureType, PreTrainedConfig
        from lerobot.policies import get_policy_class, make_pre_post_processors
        from lerobot.utils.device_utils import is_torch_device_available
        from lerobot.utils.feature_utils import dataset_to_policy_features

        path = config.policy_path
        if (
            not path.is_dir()
            or not (path / "config.json").is_file()
            or not (path / "model.safetensors").is_file()
        ):
            raise FileNotFoundError(
                "policy_path must be a local pretrained_model directory with config and weights"
            )
        pre_info = _processor_files(path, "policy_preprocessor.json")
        post_info = _processor_files(path, "policy_postprocessor.json")
        _verify_policy_contract(path, config.dataset, schema)
        if not is_torch_device_available(config.device):
            raise ValueError(f"Requested inference device {config.device!r} is unavailable")
        training_path = path / "train_config.json"
        if training_path.is_file():
            training = json.loads(training_path.read_text(encoding="utf-8"))
            trained_repo = (training.get("dataset") or {}).get("repo_id")
            if trained_repo and trained_repo != config.dataset.repo_id:
                raise ValueError("Reference dataset.repo_id disagrees with checkpoint train_config.json")
        policy_config = PreTrainedConfig.from_pretrained(
            path, local_files_only=True, cli_overrides=[f"--device={config.device}", "--use_amp=false"]
        )
        if policy_config.use_peft:
            raise ValueError("This bounded runner requires a complete policy checkpoint, not a PEFT adapter")
        policy_features = dataset_to_policy_features(schema.features)
        inputs, outputs = policy_config.input_features or {}, policy_config.output_features or {}

        def same_feature(actual, expected):
            return actual.type == expected.type and tuple(actual.shape) == tuple(expected.shape)

        if set(outputs) != {"action"} or not same_feature(outputs["action"], policy_features["action"]):
            raise ValueError("Policy output must match the dataset's named degree/mm action vector")
        self.image_keys = {}
        self.state_required = False
        for key, feature in inputs.items():
            if key not in policy_features or not same_feature(feature, policy_features[key]):
                raise ValueError(f"Policy input {key!r} does not match the reference dataset schema")
            if key == "observation.state" and feature.type == FeatureType.STATE:
                self.state_required = True
            elif key.startswith("observation.images.") and feature.type == FeatureType.VISUAL:
                name = key.removeprefix("observation.images.")
                expected = tuple(schema.features[key]["shape"])
                if tuple(robot.observation_features.get(name, ())) != expected or expected[-1] != 3:
                    raise ValueError(f"Robot camera {name!r} must match checkpoint RGB shape {expected}")
                self.image_keys[key] = (name, expected)
            else:
                raise ValueError(f"Policy input {key!r} has no supported robot observation source")
        if not inputs:
            raise ValueError("Policy has no observation inputs")
        named_actions = getattr(policy_config, "action_feature_names", None)
        if named_actions and tuple(named_actions) != schema.action_names:
            raise ValueError("Policy action_feature_names disagree with reference dataset order")
        # Full checkpoint weights replace initialization weights; avoid downloading
        # ImageNet just to overwrite that backbone during strict checkpoint loading.
        if hasattr(policy_config, "pretrained_backbone_weights"):
            policy_config.pretrained_backbone_weights = None
        self.policy = get_policy_class(policy_config.type).from_pretrained(
            path, config=policy_config, local_files_only=True, strict=True
        )
        pre_overrides = (
            {"device_processor": {"device": config.device}}
            if any(step.get("registry_name") == "device_processor" for step in pre_info.get("steps", []))
            else {}
        )
        post_overrides = (
            {"device_processor": {"device": "cpu"}}
            if any(step.get("registry_name") == "device_processor" for step in post_info.get("steps", []))
            else {}
        )
        self.preprocessor, self.postprocessor = make_pre_post_processors(
            policy_config,
            pretrained_path=path,
            preprocessor_overrides=pre_overrides,
            postprocessor_overrides=post_overrides,
        )
        self.policy.eval()
        self.policy.reset()
        self.preprocessor.reset()
        self.postprocessor.reset()
        self.device = torch.device(config.device)
        self.config, self.schema, self.robot_type = config, schema, robot.robot_type

    def select_action(self, raw_observation: dict) -> dict[str, float]:
        import torch
        from lerobot.policies import prepare_observation_for_inference
        from lerobot.processor import policy_output_to_transition, transition_to_policy_action

        frame = {}
        if self.state_required:
            state = _finite_vector(
                [raw_observation[name] for name in self.schema.state_names],
                len(self.schema.state_names),
                "policy observation.state",
            )
            frame["observation.state"] = np.asarray(state, dtype=np.float32)
        for key, (name, shape) in self.image_keys.items():
            image = np.asarray(raw_observation[name])
            if image.shape != shape or image.dtype != np.uint8:
                raise ValueError(f"Policy camera {name!r} must provide uint8 RGB {shape}")
            frame[key] = image
        with torch.inference_mode():
            prepared = prepare_observation_for_inference(
                frame, self.device, self.config.task, self.robot_type
            )
            policy_input = self.preprocessor(prepared)
            output = self.policy.select_action(policy_input)
            output = transition_to_policy_action(policy_output_to_transition(output))
            output = self.postprocessor(output)
        if not isinstance(output, torch.Tensor):
            raise ValueError("Policy postprocessor must return a tensor")
        if output.ndim == 2 and output.shape[0] == 1:
            output = output[0]
        values = _finite_vector(output, len(self.schema.action_names), "policy postprocessed action")
        _validate_values(values, self.schema.action_names, self.config.robot.make_limits(), "policy action")
        return dict(zip(self.schema.action_names, values, strict=True))


def run_rollout(config: RolloutConfig, *, robot=None) -> dict:
    import torch

    selected = _make_robot(config.robot) if robot is None else robot
    if not config.robot.allow_motion:
        raise ValueError("Rollout requires explicit robot.allow_motion=true")
    schema = load_source_schema(config.dataset, selected)
    limits = config.robot.make_limits()
    fps = _effective_fps(config.fps, schema, limits, replay=False)
    previous_threads = torch.get_num_threads()
    attempted_connection = False
    try:
        if config.device == "cpu":
            torch.set_num_threads(config.cpu_threads)
        runner = LocalPolicyRunner(config, schema, selected)
        # Model and processors are loaded before connecting. First inference is
        # before the first send_action/enable; later inference keeps the original
        # command watchdog active. Never pause/resume to hide a slow policy.
        attempted_connection = True
        selected.connect()
        start = time.monotonic()
        origin = start
        steps, last_action, reason = 0, {}, "max_steps"
        for idx in range(config.max_steps):
            if not _wait_tick(origin, idx, fps, start + config.max_duration_s):
                reason = "max_duration_s"
                break
            sampled_at = time.monotonic()
            observation = selected.get_observation()
            action = runner.select_action(observation)
            now = time.monotonic()
            if now - sampled_at > min(limits.max_sample_age_s, limits.command_timeout_s):
                raise SafetyFault("Policy inference exceeded the observation/command freshness budget")
            if now - start >= config.max_duration_s:
                reason = "max_duration_s"
                break
            last_action = selected.send_action(action)
            steps += 1
            if steps == 1:
                origin = time.monotonic()
        return _result("rollout", selected, steps, fps, start, reason, last_action)
    finally:
        try:
            if attempted_connection:
                selected.disconnect()
        finally:
            if config.device == "cpu":
                torch.set_num_threads(previous_threads)


def replay_main() -> int:
    from lerobot.cameras.opencv import OpenCVCameraConfig  # noqa: F401
    from lerobot.cameras.realsense import RealSenseCameraConfig  # noqa: F401
    from lerobot.configs import parser

    @parser.wrap()
    def command(config: ReplayConfig):
        return run_replay(config)

    return _main(command)


def rollout_main() -> int:
    from lerobot.cameras.opencv import OpenCVCameraConfig  # noqa: F401
    from lerobot.cameras.realsense import RealSenseCameraConfig  # noqa: F401
    from lerobot.configs import parser

    @parser.wrap()
    def command(config: RolloutConfig):
        return run_rollout(config)

    return _main(command)


def prepare_policy_main() -> int:
    from lerobot.configs import parser

    @parser.wrap()
    def command(config: PreparePolicyConfig):
        return write_policy_contract(config.policy_path, config.dataset.root, config.dataset.repo_id)

    return _main(command)


def _main(command) -> int:
    try:
        result = command()
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except KeyboardInterrupt:
        print("Execution interrupted; connections closed. No physical-stop guarantee.", file=sys.stderr)
        return 130
    except Exception as exc:
        logger.debug("Execution failed", exc_info=True)
        print(f"Execution failed: {exc}", file=sys.stderr)
        return 1
