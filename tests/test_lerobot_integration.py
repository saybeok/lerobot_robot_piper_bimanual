"""LeRobot contracts exercised with actual LeRobot and mock PiPER backends.

These tests are skipped when LeRobot is not installed. A passing test with a
mock CAN backend is not evidence of real hardware timing or stopping behavior.
"""

import time
from dataclasses import dataclass

import pytest

pytest.importorskip("lerobot")

import draccus
import numpy as np
from lerobot.cameras import CameraConfig
from lerobot.robots.config import RobotConfig
from lerobot.teleoperators.config import TeleoperatorConfig
from lerobot.utils.errors import DeviceNotConnectedError
from lerobot.utils.import_utils import make_device_from_device_class

from lerobot_robot_piper_v3 import devices
from lerobot_robot_piper_v3.control import LeaderGroup
from lerobot_robot_piper_v3.devices import (
    BiPiperV3Follower,
    BiPiperV3FollowerConfig,
    BiPiperV3Leader,
    BiPiperV3LeaderConfig,
    PiperV3Follower,
    PiperV3FollowerConfig,
    PiperV3Leader,
    PiperV3LeaderConfig,
)
from lerobot_robot_piper_v3.mock_backend import MockBackend
from lerobot_robot_piper_v3.mock_camera import PiperMockCamera, PiperMockCameraConfig
from lerobot_robot_piper_v3.model import AXES


@dataclass
class SessionConfig:
    robot: RobotConfig
    teleop: TeleoperatorConfig


@pytest.fixture
def captured_backends(monkeypatch):
    result = {}

    def create(port, role, backend):
        assert backend == "mock"
        result[port] = MockBackend(port, role)
        return result[port]

    monkeypatch.setattr(devices, "_new_backend", create)
    return result


@pytest.mark.parametrize(
    ("config_class", "device_class", "ports", "channels"),
    [
        (PiperV3LeaderConfig, PiperV3Leader, {"port": "mock_l"}, 7),
        (PiperV3FollowerConfig, PiperV3Follower, {"port": "mock_f"}, 7),
        (BiPiperV3LeaderConfig, BiPiperV3Leader, {"left_port": "mock_l1", "right_port": "mock_l2"}, 14),
        (BiPiperV3FollowerConfig, BiPiperV3Follower, {"left_port": "mock_f1", "right_port": "mock_f2"}, 14),
    ],
)
def test_registered_device_factories_are_hardware_free(
    config_class, device_class, ports, channels, captured_backends, tmp_path
):
    cfg = config_class(backend="mock", calibration_dir=tmp_path, **ports)
    device = make_device_from_device_class(cfg)
    assert isinstance(device, device_class)
    assert not device.is_connected
    assert len(device.action_features) == channels
    assert all(value is float for value in device.action_features.values())
    assert all(not backend.opened and not backend.calls for backend in captured_backends.values())
    device.calibrate()
    device.configure()
    assert all(not backend.calls for backend in captured_backends.values())


def test_cli_polymorphic_types_ports_and_opt_in_parse_without_hardware():
    cfg = draccus.parse(
        SessionConfig,
        args=[
            "--robot.type=bi_piper_v3_follower",
            "--robot.left_port=can_follower1",
            "--robot.right_port=can_follower2",
            "--robot.backend=mock",
            "--robot.allow_motion=true",
            "--teleop.type=bi_piper_v3_leader",
            "--teleop.left_port=can_leader1",
            "--teleop.right_port=can_leader2",
            "--teleop.backend=mock",
        ],
    )
    assert isinstance(cfg.robot, BiPiperV3FollowerConfig)
    assert isinstance(cfg.teleop, BiPiperV3LeaderConfig)
    assert cfg.robot.allow_motion is True
    assert cfg.robot.left_port == "can_follower1"
    assert cfg.teleop.right_port == "can_leader2"


def test_event_input_cli_selects_controller_and_preserves_action_features():
    from lerobot_robot_piper_v3.event_input import EventLeaderGroup

    cfg = draccus.parse(
        SessionConfig,
        args=[
            "--robot.type=bi_piper_v3_follower",
            "--robot.left_port=mock_f1",
            "--robot.right_port=mock_f2",
            "--robot.backend=mock",
            "--teleop.type=bi_piper_v3_leader",
            "--teleop.left_port=mock_l1",
            "--teleop.right_port=mock_l2",
            "--teleop.backend=mock",
            "--teleop.leader_input_mode=event_hold",
            "--teleop.connect_timeout_s=60",
        ],
    )
    leader = make_device_from_device_class(cfg.teleop)
    assert isinstance(leader._group, EventLeaderGroup)
    assert leader._group.limits.connect_timeout_s == 60
    assert list(leader.action_features) == [
        f"{side}.{axis}.pos" for side in ("left", "right") for axis in AXES
    ]
    assert not leader.is_connected
    assert all(not backend.calls for backend in leader._group.backends.values())


def test_continuous_input_remains_default_and_unknown_modes_are_rejected():
    config = PiperV3LeaderConfig(port="mock_l", backend="mock")
    leader = PiperV3Leader(config)
    assert config.leader_input_mode == "continuous"
    assert type(leader._group) is LeaderGroup
    assert leader.input_status == {"input_mode": "continuous", "idle_liveness": "periodic_frames"}
    with pytest.raises(ValueError, match="leader_input_mode"):
        PiperV3LeaderConfig(port="mock_l", backend="mock", leader_input_mode="ignore_freshness")


def test_event_input_quiet_target_keeps_receive_times_and_fourteen_channels(captured_backends, tmp_path):
    leader = BiPiperV3Leader(
        BiPiperV3LeaderConfig(
            backend="mock",
            left_port="mock_l1",
            right_port="mock_l2",
            calibration_dir=tmp_path,
            leader_input_mode="event_hold",
        )
    )
    leader.connect()
    try:
        first = leader.get_action()
        for backend in captured_backends.values():
            backend.refresh_frames = False
        timestamps = {port: backend.sample.frame_times for port, backend in captured_backends.items()}
        time.sleep(leader.config.max_sample_age_s + 0.05)
        assert leader.get_action() == first
        assert len(first) == 14
        assert {port: backend.sample.frame_times for port, backend in captured_backends.items()} == timestamps
        status = leader.input_status
        for side in ("left", "right"):
            assert status[side]["state"] == "quiet_or_offline"
            assert status[side]["snapshot_sequence"] > 0
            assert status[side]["last_snapshot_age_s"] > leader.config.max_sample_age_s
            assert all(age > leader.config.max_sample_age_s for age in status[side]["frame_ages_s"].values())
        assert not any(backend.commands for backend in captured_backends.values())
    finally:
        leader.disconnect()


def test_mock_bimanual_action_and_state_contract(captured_backends, tmp_path):
    leader = BiPiperV3Leader(
        BiPiperV3LeaderConfig(
            backend="mock", left_port="mock_l1", right_port="mock_l2", calibration_dir=tmp_path
        )
    )
    follower = BiPiperV3Follower(
        BiPiperV3FollowerConfig(
            backend="mock",
            left_port="mock_f1",
            right_port="mock_f2",
            allow_motion=True,
            calibration_dir=tmp_path,
        )
    )
    expected_keys = [f"{side}.{axis}.pos" for side in ("left", "right") for axis in AXES]
    assert list(leader.action_features) == expected_keys
    assert follower.action_features == leader.action_features
    assert follower.observation_features == follower.action_features
    with pytest.raises(DeviceNotConnectedError):
        follower.get_observation()
    try:
        leader.connect()
        follower.connect()
        assert all(not b.commands for b in captured_backends.values())
        action = leader.get_action()
        sent = follower.send_action(action)
        observation = follower.get_observation()
        assert sent == action
        assert set(observation) == set(expected_keys)
        assert observation == action
        assert not captured_backends["mock_l1"].commands
        assert not captured_backends["mock_l2"].commands
    finally:
        follower.disconnect()
        leader.disconnect()
    assert all(not backend.opened for backend in captured_backends.values())


def test_duplicate_and_unconfigured_ports_are_rejected():
    with pytest.raises(ValueError, match="distinct"):
        BiPiperV3FollowerConfig(left_port="can0", right_port="can0")
    with pytest.raises(ValueError, match="nonempty"):
        PiperV3LeaderConfig(port="")
    with pytest.raises(TypeError):
        BiPiperV3FollowerConfig()


def test_gripper_per_side_mapping_is_explicit():
    cfg = BiPiperV3LeaderConfig(
        left_port="can_leader1",
        right_port="can_leader2",
        gripper_scale={"left": -1.0, "right": 1.0},
        gripper_offset_mm={"left": 30.0, "right": 0.0},
    )
    assert cfg.gripper_scale["left"] == -1.0
    with pytest.raises(ValueError, match="every arm"):
        BiPiperV3LeaderConfig(left_port="can_leader1", right_port="can_leader2", gripper_scale={"left": 1.0})


class FakeCamera:
    def __init__(self, *, connect_error=None, read_error=None):
        self.is_connected = False
        self.connect_error = connect_error
        self.read_error = read_error
        self.closed = 0

    def connect(self):
        if self.connect_error:
            raise self.connect_error
        self.is_connected = True

    def disconnect(self):
        self.closed += 1
        self.is_connected = False

    def read_latest(self, max_age_ms=250):
        if self.read_error:
            raise self.read_error
        assert max_age_ms == 250
        return np.zeros((24, 32, 3), dtype=np.uint8)


def test_camera_failure_cleans_both_arms_and_partially_open_cameras(monkeypatch, captured_backends, tmp_path):
    cameras = {
        "front": FakeCamera(),
        "wrist": FakeCamera(connect_error=RuntimeError("camera unavailable")),
    }
    monkeypatch.setattr(devices, "_make_cameras", lambda config: cameras)
    cfg = BiPiperV3FollowerConfig(
        backend="mock", left_port="mock_f1", right_port="mock_f2", calibration_dir=tmp_path
    )
    follower = BiPiperV3Follower(cfg)
    with pytest.raises(RuntimeError, match="camera unavailable"):
        follower.connect()
    assert not follower.is_connected
    assert all(not backend.opened for backend in captured_backends.values())
    assert cameras["front"].closed == cameras["wrist"].closed == 1
    follower.disconnect()
    assert cameras["front"].closed == cameras["wrist"].closed == 1


def test_camera_frames_match_observation_schema_and_stale_camera_closes_session(
    monkeypatch, captured_backends, tmp_path
):
    camera = FakeCamera()
    monkeypatch.setattr(devices, "_make_cameras", lambda config: {"front": camera})
    cfg = BiPiperV3FollowerConfig(
        backend="mock",
        left_port="mock_f1",
        right_port="mock_f2",
        calibration_dir=tmp_path,
        cameras={"front": CameraConfig(width=32, height=24, fps=30)},
    )
    follower = BiPiperV3Follower(cfg)
    assert follower.observation_features["front"] == (24, 32, 3)
    follower.connect()
    assert follower.get_observation()["front"].shape == (24, 32, 3)
    camera.read_error = TimeoutError("stale camera")
    with pytest.raises(TimeoutError, match="stale camera"):
        follower.get_observation()
    assert not follower.is_connected
    assert all(not backend.opened for backend in captured_backends.values())


def test_lerobot_dataset_vector_schema_matches_physical_channel_order(tmp_path):
    from lerobot.utils.feature_utils import build_dataset_frame, hw_to_dataset_features

    follower = BiPiperV3Follower(
        BiPiperV3FollowerConfig(
            backend="mock", left_port="mock_f1", right_port="mock_f2", calibration_dir=tmp_path
        )
    )
    features = {
        **hw_to_dataset_features(follower.action_features, "action"),
        **hw_to_dataset_features(follower.observation_features, "observation"),
    }
    try:
        follower.connect()
        values = follower.get_observation()
    finally:
        follower.disconnect()
    action_frame = build_dataset_frame(features, values, "action")
    state_frame = build_dataset_frame(features, values, "observation")
    assert features["action"]["shape"] == (14,)
    assert features["observation.state"]["shape"] == (14,)
    assert features["action"]["names"] == list(values)
    np.testing.assert_array_equal(action_frame["action"], state_frame["observation.state"])
    assert action_frame["action"].dtype == np.float32


def test_leader_cleanup_error_does_not_abort_upstream_follower_cleanup(monkeypatch, caplog):
    leader = PiperV3Leader(PiperV3LeaderConfig(port="mock_l", backend="mock"))
    follower = PiperV3Follower(PiperV3FollowerConfig(port="mock_f", backend="mock"))
    cleaned = []

    def failing_leader_cleanup():
        cleaned.append("leader")
        raise OSError("injected CAN close failure")

    def follower_cleanup():
        cleaned.append("follower")

    monkeypatch.setattr(leader._group, "disconnect", failing_leader_cleanup)
    monkeypatch.setattr(follower._group, "disconnect", follower_cleanup)
    # This is the exact sequential ordering used by lerobot-teleoperate.
    leader.disconnect()
    follower.disconnect()
    assert cleaned == ["leader", "follower"]
    assert "Leader cleanup failed" in caplog.text


def test_mock_camera_factory_nonblocking_rgb_and_freshness():
    now = [10.0]
    config = PiperMockCameraConfig(width=32, height=24, fps=10)
    assert isinstance(make_device_from_device_class(config), PiperMockCamera)
    camera = PiperMockCamera(config, clock=lambda: now[0])
    camera.connect()
    first = camera.read_latest(max_age_ms=100)
    assert first.shape == (24, 32, 3)
    assert first.dtype == np.uint8
    now[0] += 0.05
    np.testing.assert_array_equal(camera.read_latest(max_age_ms=100), first)
    with pytest.raises(TimeoutError, match="frame age"):
        camera.read_latest(max_age_ms=20)
    now[0] += 0.06
    assert not np.array_equal(camera.read_latest(max_age_ms=100), first)
    camera.disconnect()
    with pytest.raises(DeviceNotConnectedError):
        camera.read_latest()


def test_device_pause_resume_is_read_only_and_keeps_camera_observation_available(tmp_path):
    follower = BiPiperV3Follower(
        BiPiperV3FollowerConfig(
            backend="mock",
            left_port="mock_f1",
            right_port="mock_f2",
            allow_motion=True,
            calibration_dir=tmp_path,
            cameras={"front": PiperMockCameraConfig()},
        )
    )
    follower.connect()
    try:
        observation = follower.get_observation()
        action = {key: observation[key] for key in follower.action_features}
        follower.send_action(action)
        before = [list(backend.calls) for backend in follower._group.backends.values()]
        follower.pause_motion()
        assert follower.is_motion_paused
        assert follower.get_observation()["front"].shape == (48, 64, 3)
        follower.resume_motion()
        assert not follower.is_motion_paused
        after = [list(backend.calls) for backend in follower._group.backends.values()]
        assert after == before
        follower.send_action(action)
    finally:
        follower.disconnect()
