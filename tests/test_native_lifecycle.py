"""Target-lease behavior and the unmodified upstream recording lifecycle.

The CAN backends and camera are synthetic. These checks exercise the real
LeRobot recorder/storage code; they do not test a robot's physical response.
"""

import time
from dataclasses import replace

import pytest

from lerobot_robot_piper_v3.control import FollowerGroup
from lerobot_robot_piper_v3.mock_backend import MockBackend
from lerobot_robot_piper_v3.model import AXES, Limits, SafetyFault


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def make_group():
    clock = Clock()
    backends = {side: MockBackend(f"mock_{side}", "follower", clock=clock) for side in ("left", "right")}
    group = FollowerGroup(
        backends,
        allow_motion=True,
        command_timeout_action="pause",
        clock=clock,
        sleep=clock.advance,
        watchdog=False,
    )
    group.connect()
    action = {
        f"{side}.{axis}.pos": value
        for side, backend in backends.items()
        for axis, value in zip(AXES, backend.sample.values, strict=True)
    }
    group.send_action(action)
    return group, backends, clock, action


def test_explicit_target_lease_expires_without_sending_or_reenabling():
    group, backends, clock, action = make_group()
    try:
        calls = {side: list(backend.calls) for side, backend in backends.items()}
        clock.advance(10.0)
        assert group.get_observation() == action
        assert group.is_paused and group.fault is None
        assert {side: backend.calls for side, backend in backends.items()} == calls
        # A newly supplied target passes startup alignment and begins the next
        # lease. The plugin never replays its previously cached target itself.
        new_action = {**action, "right.joint_1.pos": 1.0}
        assert group.send_action(new_action) == new_action
        assert not group.is_paused and group.fault is None
        for side, backend in backends.items():
            assert len(backend.commands) == 2
            assert [entry[0] for entry in backend.calls[len(calls[side]) :]] == ["write"]
    finally:
        group.disconnect()


@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize("axis", ["joint_1", "gripper"])
def test_new_lease_rechecks_both_arms_with_strict_startup_tolerance(side, axis):
    group, backends, clock, action = make_group()
    try:
        clock.advance(1.0)
        action[f"{side}.{axis}.pos"] += 6.0
        with pytest.raises(SafetyFault, match="alignment"):
            group.send_action(action)
        assert group.fault is not None
        assert all(len(backend.commands) == 1 for backend in backends.values())
        # An alignment refusal remains latched even after the target is fixed.
        action[f"{side}.{axis}.pos"] -= 6.0
        with pytest.raises(SafetyFault):
            group.send_action(action)
    finally:
        group.disconnect()


@pytest.mark.parametrize("problem", ["stale", "error", "mode", "motor", "gripper"])
def test_idle_lease_never_clears_feedback_or_hardware_faults(problem):
    group, backends, clock, action = make_group()
    try:
        clock.advance(1.0)
        group.get_observation()
        assert group.is_paused
        original = backends["right"].sample
        updates = {
            "error": {"error_code": 1},
            "mode": {"ctrl_mode": 2, "teach_status": 1},
            "motor": {"enabled": (True, True, False, True, True, True)},
            "gripper": {"gripper_enabled": False},
        }
        if problem == "stale":
            backends["right"].frame_time_overrides[0x2A6] = clock() - 1.0
        else:
            backends["right"].sample = replace(original, **updates[problem])
        with pytest.raises(SafetyFault):
            group.send_action(action)
        fault = group.fault
        assert fault is not None
        backends["right"].frame_time_overrides.clear()
        backends["right"].sample = original
        for operation in (lambda: group.send_action(action), group.resume):
            with pytest.raises(SafetyFault):
                operation()
            assert group.fault == fault
        assert all(len(backend.commands) == 1 for backend in backends.values())
    finally:
        group.disconnect()


def test_manual_pause_requires_manual_resume_even_after_an_expired_lease():
    group, backends, clock, action = make_group()
    try:
        clock.advance(1.0)
        group.get_observation()
        group.pause()
        with pytest.raises(SafetyFault, match="call resume"):
            group.send_action(action)
        assert group.is_paused and group.fault is None
        assert all(len(backend.commands) == 1 for backend in backends.values())
        group.resume()
        group.send_action(action)
        assert all(len(backend.commands) == 2 for backend in backends.values())
    finally:
        group.disconnect()


def test_slow_paired_write_is_a_fault_instead_of_an_idle_lease():
    group, backends, clock, action = make_group()
    try:
        original = backends["left"].write

        def slow_write(*args):
            original(*args)
            clock.advance(1.0)

        backends["left"].write = slow_write
        clock.advance(0.02)
        with pytest.raises(SafetyFault, match="timed out"):
            group.send_action(action)
        assert group.fault is not None
        assert len(backends["left"].commands) == 2
        assert len(backends["right"].commands) == 1
        with pytest.raises(SafetyFault):
            group.send_action(action)
    finally:
        group.disconnect()


def test_background_monitor_keeps_checking_feedback_after_lease_expiry():
    backends = {side: MockBackend(f"mock_{side}", "follower") for side in ("left", "right")}
    group = FollowerGroup(
        backends,
        limits=replace(Limits(), command_timeout_s=0.06),
        allow_motion=True,
        command_timeout_action="pause",
    )
    try:
        group.connect()
        group.send_action(group.get_observation())
        deadline = time.monotonic() + 1.0
        while not group.is_paused and time.monotonic() < deadline:
            time.sleep(0.01)
        assert group.is_paused and group.fault is None
        assert all(len(backend.commands) == 1 for backend in backends.values())
        backends["right"].sample = replace(backends["right"].sample, enabled=(False,) * 6)
        deadline = time.monotonic() + 1.0
        while group.fault is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert group.fault is not None and "lost" in group.fault
        assert all(len(backend.commands) == 1 for backend in backends.values())
    finally:
        group.disconnect()


def native_record_config(tmp_path, *, episodes=2, cameras=True):
    pytest.importorskip("lerobot")
    from lerobot.configs.dataset import DatasetRecordConfig
    from lerobot.scripts.lerobot_record import RecordConfig

    from lerobot_robot_piper_v3.devices import BiPiperV3FollowerConfig, BiPiperV3LeaderConfig
    from lerobot_robot_piper_v3.mock_camera import PiperMockCameraConfig

    return RecordConfig(
        robot=BiPiperV3FollowerConfig(
            backend="mock",
            left_port="mock_f1",
            right_port="mock_f2",
            allow_motion=True,
            command_timeout_action="pause",
            cameras={"front": PiperMockCameraConfig(width=64, height=64, fps=20)} if cameras else {},
            calibration_dir=tmp_path / "calibration",
        ),
        teleop=BiPiperV3LeaderConfig(
            backend="mock",
            left_port="mock_l1",
            right_port="mock_l2",
            calibration_dir=tmp_path / "calibration",
        ),
        dataset=DatasetRecordConfig(
            root=tmp_path / "dataset",
            repo_id="local/native_record_test",
            single_task="Synthetic native recording test",
            fps=20,
            num_episodes=episodes,
            episode_time_s=0.2,
            reset_time_s=0.15,
            push_to_hub=False,
            no_stamp=True,
        ),
        play_sounds=False,
    )


@pytest.fixture
def native_record_session(monkeypatch):
    pytest.importorskip("lerobot")
    pytest.importorskip("av")
    from lerobot.scripts import lerobot_record

    factory = lerobot_record.make_robot_from_config
    robots = []
    events = {"exit_early": False, "rerecord_episode": False, "stop_recording": False}

    def make_robot(config):
        robot = factory(config)
        robots.append(robot)
        return robot

    monkeypatch.setattr(lerobot_record, "make_robot_from_config", make_robot)
    monkeypatch.setattr(lerobot_record, "init_keyboard_listener", lambda: (None, events))
    return lerobot_record, robots, events


def test_native_record_two_rgb_episodes_reset_and_resume_across_slow_saves(
    tmp_path, monkeypatch, native_record_session
):
    import numpy as np
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    native, robots, _ = native_record_session
    cfg = native_record_config(tmp_path)
    save = LeRobotDataset.save_episode
    loop = native.record_loop
    saves = []
    resets = []

    def slow_save(dataset, *args, **kwargs):
        robot = robots[-1]
        counts = [len(b.commands) for b in robot._group.backends.values()]
        # Exercise a real storage gap beyond the normal 250 ms deadline.
        time.sleep(cfg.robot.command_timeout_s + 0.06)
        assert robot.is_motion_paused and robot._group.fault is None
        assert [len(b.commands) for b in robot._group.backends.values()] == counts
        assert robot.get_observation()["front"].shape == (64, 64, 3)
        saves.append(dataset.num_episodes)
        return save(dataset, *args, **kwargs)

    def observed_loop(*args, **kwargs):
        robot = kwargs["robot"]
        before = [len(b.commands) for b in robot._group.backends.values()]
        result = loop(*args, **kwargs)
        if kwargs.get("dataset") is None:
            after = [len(b.commands) for b in robot._group.backends.values()]
            # Upstream reset time is unrecorded teleoperation, not a pause.
            assert all(end > start for start, end in zip(before, after, strict=True))
            resets.append(True)
        return result

    monkeypatch.setattr(LeRobotDataset, "save_episode", slow_save)
    monkeypatch.setattr(native, "record_loop", observed_loop)
    first = native.record(cfg)
    assert first.num_episodes == 2
    first_frames = first.num_frames
    assert first_frames >= 2
    second = native.record(replace(cfg, resume=True, dataset=replace(cfg.dataset, num_episodes=1)))
    assert second.num_episodes == 3 and second.num_frames > first_frames
    assert len(saves) == 3 and len(resets) == 1
    assert all(not robot.is_connected and robot._group.fault is None for robot in robots)
    for robot in robots:
        for backend in robot._group.backends.values():
            assert sum(entry[0] == "enable" for entry in backend.calls) == 1
            assert sum(entry[0] == "set_mode" for entry in backend.calls) == 1

    restored = LeRobotDataset(cfg.dataset.repo_id, root=cfg.dataset.root, video_backend="pyav")
    assert restored.num_episodes == 3
    assert restored.features["action"]["names"] == list(robots[0].action_features)
    assert len(restored.features["action"]["names"]) == 14
    for index in (0, len(restored) - 1):
        row = restored[index]
        assert tuple(row["action"].shape) == (14,)
        assert tuple(row["observation.state"].shape) == (14,)
        assert tuple(row["observation.images.front"].shape) == (3, 64, 64)
        np.testing.assert_array_equal(row["action"].numpy(), row["observation.state"].numpy())


def test_native_rerecord_discards_the_take_and_retains_one_complete_episode(
    tmp_path, monkeypatch, native_record_session
):
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    native, robots, events = native_record_session
    cfg = native_record_config(tmp_path, episodes=1, cameras=False)
    add_frame = LeRobotDataset.add_frame
    clear_buffer = LeRobotDataset.clear_episode_buffer
    inserted = 0
    discarded = []

    def press_rerecord_once(dataset, frame):
        nonlocal inserted
        add_frame(dataset, frame)
        inserted += 1
        if inserted == 2:
            events["rerecord_episode"] = True
            events["exit_early"] = True

    def observe_discard(dataset):
        discarded.append(True)
        return clear_buffer(dataset)

    monkeypatch.setattr(LeRobotDataset, "add_frame", press_rerecord_once)
    monkeypatch.setattr(LeRobotDataset, "clear_episode_buffer", observe_discard)
    result = native.record(cfg)
    assert len(discarded) == 1
    assert result.num_episodes == 1
    assert inserted == result.num_frames + 2
    assert all(not robot.is_connected and robot._group.fault is None for robot in robots)


def test_timeout_policy_is_explicit_and_defaults_to_latched_fault():
    pytest.importorskip("lerobot")
    from lerobot_robot_piper_v3.devices import PiperV3Follower, PiperV3FollowerConfig

    default = PiperV3FollowerConfig(port="mock_f", backend="mock")
    assert default.command_timeout_action == "fault"
    assert PiperV3Follower(default)._group.command_timeout_action == "fault"
    configured = replace(default, command_timeout_action="pause")
    assert PiperV3Follower(configured)._group.command_timeout_action == "pause"
    with pytest.raises(ValueError, match="command_timeout_action"):
        replace(default, command_timeout_action="ignore")


def test_native_replay_scalar_tensors_and_numpy_scalars_keep_physical_units():
    pytest.importorskip("lerobot")
    import numpy as np
    import torch

    from lerobot_robot_piper_v3.devices import BiPiperV3Follower, BiPiperV3FollowerConfig

    robot = BiPiperV3Follower(
        BiPiperV3FollowerConfig(backend="mock", left_port="mock_f1", right_port="mock_f2", allow_motion=True)
    )
    robot.connect()
    try:
        action = {
            name: torch.tensor(value, dtype=torch.float64) for name, value in robot.get_observation().items()
        }
        action["right.joint_1.pos"] = torch.tensor(1.25)
        action["left.gripper.pos"] = np.float32(21.5)
        sent = robot.send_action(action)
        assert sent["right.joint_1.pos"] == 1.25
        assert sent["left.gripper.pos"] == 21.5
        assert all(type(value) is float for value in sent.values())
        assert robot._group.backends["right"].commands[-1].joints_deg[0] == 1.25
        assert robot._group.backends["left"].commands[-1].gripper_mm == 21.5
    finally:
        robot.disconnect()


@pytest.mark.parametrize(
    "invalid",
    [
        "tensor_vector",
        "numpy_vector",
        "numpy_array_0d",
        "tensor_bool",
        "numpy_bool",
        "tensor_complex",
        "tensor_nan",
        "tensor_inf",
    ],
)
def test_native_replay_scalar_conversion_does_not_bypass_validation(invalid):
    pytest.importorskip("lerobot")
    import numpy as np
    import torch

    from lerobot_robot_piper_v3.devices import BiPiperV3Follower, BiPiperV3FollowerConfig

    invalid_values = {
        "tensor_vector": torch.tensor([1.0]),
        "numpy_vector": np.array([1.0]),
        "numpy_array_0d": np.array(1.0),
        "tensor_bool": torch.tensor(True),
        "numpy_bool": np.bool_(True),
        "tensor_complex": torch.tensor(1.0 + 0.0j),
        "tensor_nan": torch.tensor(float("nan")),
        "tensor_inf": torch.tensor(float("inf")),
    }
    robot = BiPiperV3Follower(
        BiPiperV3FollowerConfig(backend="mock", left_port="mock_f1", right_port="mock_f2", allow_motion=True)
    )
    robot.connect()
    try:
        action = robot.get_observation()
        action["right.joint_1.pos"] = invalid_values[invalid]
        with pytest.raises(SafetyFault, match="finite real"):
            robot.send_action(action)
        assert robot._group.fault is not None
        assert all(not backend.commands for backend in robot._group.backends.values())
        assert all(
            not any(entry[0] == "enable" for entry in backend.calls)
            for backend in robot._group.backends.values()
        )
    finally:
        robot.disconnect()
