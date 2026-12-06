"""LeRobot devices for one or two PiPER arms, backed by the shared controller.

Configuration parsing, import and construction never open CAN ports. The public
joint unit is degrees, and the public gripper unit is millimetres of opening.
"""

from __future__ import annotations

import logging
import math
import numbers
from dataclasses import dataclass, field, fields
from typing import Any, Literal

from lerobot.cameras import CameraConfig
from lerobot.cameras.camera import Camera
from lerobot.robots.config import RobotConfig
from lerobot.robots.robot import Robot
from lerobot.teleoperators.config import TeleoperatorConfig
from lerobot.teleoperators.teleoperator import Teleoperator
from lerobot.utils.errors import DeviceAlreadyConnectedError, DeviceNotConnectedError

from .control import FollowerGroup, LeaderGroup, validate_limits
from .mock_camera import PiperMockCameraConfig  # noqa: F401 -- register the camera config for CLI parsing
from .model import AXES, Backend, Limits, Role

logger = logging.getLogger(__name__)
_DEFAULT_LIMITS = Limits()


@dataclass(kw_only=True)
class PiperOptions:
    """Physical limits shared by the LeRobot robot and teleoperator configs."""

    backend: str = "real"
    joint_min_deg: tuple[float, ...] = _DEFAULT_LIMITS.joint_min_deg
    joint_max_deg: tuple[float, ...] = _DEFAULT_LIMITS.joint_max_deg
    gripper_min_mm: float = _DEFAULT_LIMITS.gripper_min_mm
    gripper_max_mm: float = _DEFAULT_LIMITS.gripper_max_mm
    max_start_joint_error_deg: float = _DEFAULT_LIMITS.max_start_joint_error_deg
    max_start_gripper_error_mm: float = _DEFAULT_LIMITS.max_start_gripper_error_mm
    max_tracking_error_deg: float = _DEFAULT_LIMITS.max_tracking_error_deg
    max_tracking_error_mm: float = _DEFAULT_LIMITS.max_tracking_error_mm
    max_target_rate_deg_s: float = _DEFAULT_LIMITS.max_target_rate_deg_s
    max_target_rate_mm_s: float = _DEFAULT_LIMITS.max_target_rate_mm_s
    max_sample_age_s: float = _DEFAULT_LIMITS.max_sample_age_s
    max_joint_skew_s: float = _DEFAULT_LIMITS.max_joint_skew_s
    command_timeout_s: float = _DEFAULT_LIMITS.command_timeout_s
    connect_timeout_s: float = _DEFAULT_LIMITS.connect_timeout_s
    enable_timeout_s: float = _DEFAULT_LIMITS.enable_timeout_s
    speed_percent: int = _DEFAULT_LIMITS.speed_percent
    gripper_effort_mnm: int = _DEFAULT_LIMITS.gripper_effort_mnm

    def make_limits(self) -> Limits:
        """Convert the CLI fields to the controller's single source of limits."""
        return Limits(**{item.name: getattr(self, item.name) for item in fields(Limits)})

    def validate_options(self) -> None:
        if self.backend not in {"real", "mock"}:
            raise ValueError("backend must be 'real' or 'mock'")
        validate_limits(self.make_limits())


@dataclass(kw_only=True)
class PiperLeaderOptions(PiperOptions):
    leader_input_mode: Literal["continuous", "event_hold"] = "continuous"
    gripper_scale: float | dict[str, float] = 1.0
    gripper_offset_mm: float | dict[str, float] = 0.0

    def validate_leader(self) -> None:
        self.validate_options()
        if self.leader_input_mode not in {"continuous", "event_hold"}:
            raise ValueError("leader_input_mode must be 'continuous' or 'event_hold'")
        for name in ("gripper_scale", "gripper_offset_mm"):
            value = getattr(self, name)
            if isinstance(value, dict):
                if set(value) != set(_ports(self)):
                    raise ValueError(f"{name} must provide one value for every arm side")
                values = value.values()
            else:
                values = [value]
            for scalar in values:
                if isinstance(scalar, bool) or not isinstance(scalar, (float, int)):
                    raise ValueError(f"{name} must contain finite numbers")
                if not math.isfinite(scalar) or (name == "gripper_scale" and scalar == 0):
                    raise ValueError(f"{name} must be finite; scale must be nonzero")


@dataclass(kw_only=True)
class PiperFollowerOptions(PiperOptions):
    allow_motion: bool = False
    allow_mode_transition: bool = False
    # Standard lerobot-record has intentional gaps during episode storage.
    # Opt in to expiring target leases and rechecking the next new action;
    # the default continues to latch any expired active command stream.
    command_timeout_action: Literal["fault", "pause"] = "fault"
    cameras: dict[str, CameraConfig] = field(default_factory=dict)
    camera_max_age_ms: int = 250

    def validate_follower(self) -> None:
        self.validate_options()
        if self.command_timeout_action not in {"fault", "pause"}:
            raise ValueError("command_timeout_action must be 'fault' or 'pause'")
        if (
            isinstance(self.camera_max_age_ms, bool)
            or not isinstance(self.camera_max_age_ms, int)
            or self.camera_max_age_ms <= 0
        ):
            raise ValueError("camera_max_age_ms must be a positive integer")
        for name, config in self.cameras.items():
            if not isinstance(name, str) or not name or name.endswith(".pos"):
                raise ValueError("Camera names must be nonempty and must not end with '.pos'")
            for attr in ("width", "height", "fps"):
                value = getattr(config, attr, None)
                if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                    raise ValueError(f"Camera {name!r} must specify a positive integer {attr}")
            color_mode = getattr(config, "color_mode", "rgb")
            if getattr(color_mode, "value", color_mode) != "rgb":
                raise ValueError(f"Camera {name!r} must use RGB color mode")


def _validate_ports(*ports: str) -> None:
    for port in ports:
        if not isinstance(port, str) or not port or port.strip() != port:
            raise ValueError("CAN ports must be nonempty names without surrounding whitespace")
    if len(set(ports)) != len(ports):
        raise ValueError("Each arm must use a distinct CAN interface")


@TeleoperatorConfig.register_subclass("piper_v3_leader")
@dataclass(kw_only=True)
class PiperV3LeaderConfig(TeleoperatorConfig, PiperLeaderOptions):
    """One manually operated PiPER in its preconfigured master role."""

    port: str

    def __post_init__(self) -> None:
        self.validate_leader()
        _validate_ports(self.port)


@TeleoperatorConfig.register_subclass("bi_piper_v3_leader")
@dataclass(kw_only=True)
class BiPiperV3LeaderConfig(TeleoperatorConfig, PiperLeaderOptions):
    """Two independent leaders with a single fourteen-channel action."""

    left_port: str
    right_port: str

    def __post_init__(self) -> None:
        self.validate_leader()
        _validate_ports(self.left_port, self.right_port)


@RobotConfig.register_subclass("piper_v3_follower")
@dataclass(kw_only=True)
class PiperV3FollowerConfig(RobotConfig, PiperFollowerOptions):
    """One follower; motion requires an explicit allow_motion setting."""

    port: str

    def __post_init__(self) -> None:
        RobotConfig.__post_init__(self)
        self.validate_follower()
        _validate_ports(self.port)


@RobotConfig.register_subclass("bi_piper_v3_follower")
@dataclass(kw_only=True)
class BiPiperV3FollowerConfig(RobotConfig, PiperFollowerOptions):
    """Two followers controlled together, with optional shared cameras."""

    left_port: str
    right_port: str

    def __post_init__(self) -> None:
        RobotConfig.__post_init__(self)
        self.validate_follower()
        _validate_ports(self.left_port, self.right_port)


def _ports(config: Any) -> dict[str, str]:
    if hasattr(config, "port"):
        return {"": config.port}
    return {"left": config.left_port, "right": config.right_port}


def _new_backend(port: str, role: Role, backend: str) -> Backend:
    # The manufacturer SDK is deliberately imported only for a real device.
    if backend == "mock":
        from .mock_backend import MockBackend

        return MockBackend(port, role)
    from .sdk_backend import SdkBackend

    return SdkBackend(port, role)


def _backends(config: Any, role: Role) -> dict[str, Backend]:
    return {side: _new_backend(port, role, config.backend) for side, port in _ports(config).items()}


def _motor_features(config: Any) -> dict[str, type]:
    return {
        f"{side}.{axis}.pos" if side else f"{axis}.pos": float for side in _ports(config) for axis in AXES
    }


def _native_scalar(value: Any) -> Any:
    """Adapt native LeRobot replay scalars, retaining strict core validation.

    LeRobotDataset returns Torch tensors; native replay indexes each action
    channel into a zero-dimensional tensor. Only such a scalar is unpacked.
    Vectors/arrays stay invalid, and the controller still rejects booleans,
    complex values, NaN/Inf and out-of-range goals before either arm is written.
    """
    if isinstance(value, numbers.Real):
        return value
    from torch import Tensor

    if isinstance(value, Tensor) and value.ndim == 0:
        try:
            return value.detach().item()
        except (RuntimeError, TypeError, ValueError):
            # Unsupported tensor layouts/devices are rejected and latched by
            # the same numeric validation as every other invalid target.
            return value
    return value


def _make_cameras(config: PiperFollowerOptions) -> dict[str, Any]:
    if not config.cameras:
        return {}
    from lerobot.cameras.utils import make_cameras_from_configs

    cameras = make_cameras_from_configs(config.cameras)
    for name, camera in cameras.items():
        implementation = getattr(type(camera), "read_latest", None)
        if implementation is None or implementation is Camera.read_latest:
            raise NotImplementedError(
                f"Camera {name!r} needs a nonblocking read_latest(max_age_ms) implementation"
            )
    return cameras


class _FactoryCalibration:
    @property
    def is_calibrated(self) -> bool:
        """Assume manufacturer calibration; this plugin never redefines zero."""
        return True

    def calibrate(self) -> None:
        """Leave manufacturer joint and gripper calibration unchanged."""

    def configure(self) -> None:
        """All runtime setup is explicit in the shared controller."""


class _LeaderDevice(_FactoryCalibration):
    def __init__(self, config: Any):
        super().__init__(config)
        self.config = config
        group_type = LeaderGroup
        if config.leader_input_mode == "event_hold":
            from .event_input import EventLeaderGroup

            group_type = EventLeaderGroup
        self._group = group_type(
            _backends(config, "leader"),
            limits=config.make_limits(),
            gripper_scale=config.gripper_scale,
            gripper_offset_mm=config.gripper_offset_mm,
        )

    @property
    def action_features(self) -> dict[str, type]:
        return _motor_features(self.config)

    @property
    def feedback_features(self) -> dict[str, type]:
        return {}

    @property
    def input_status(self) -> dict[str, Any]:
        """Report input semantics separately from the seven/fourteen targets.

        A quiet event input has unknown link liveness. Cached targets retain
        their original receive times and do not become fresh measurements.
        """
        if self.config.leader_input_mode == "event_hold":
            return self._group.input_status
        return {"input_mode": "continuous", "idle_liveness": "periodic_frames"}

    @property
    def is_connected(self) -> bool:
        return hasattr(self, "_group") and self._group.is_connected

    def connect(self, calibrate: bool = True) -> None:
        if self.is_connected:
            raise DeviceAlreadyConnectedError()
        try:
            self._group.connect()
        except BaseException:
            try:
                self.disconnect()
            except Exception as exc:
                logger.warning("Cleanup after leader connection failure: %s", exc)
            raise

    def get_action(self) -> dict[str, Any]:
        if not self.is_connected:
            raise DeviceNotConnectedError()
        return self._group.get_action()

    def send_feedback(self, feedback: dict[str, Any]) -> None:
        if feedback:
            raise NotImplementedError("This PiPER teleoperator does not provide force feedback")

    def disconnect(self) -> None:
        if hasattr(self, "_group"):
            try:
                self._group.disconnect()
            except Exception:
                # LeRobot closes the leader before the follower in one finally
                # block. An exception here must not skip follower cleanup.
                logger.exception("Leader cleanup failed; inspect connection resources")


class _FollowerDevice(_FactoryCalibration):
    def __init__(self, config: Any):
        super().__init__(config)
        self.config = config
        self.cameras = _make_cameras(config)
        self._camera_attempts: list[str] = []
        self._group = FollowerGroup(
            _backends(config, "follower"),
            limits=config.make_limits(),
            allow_motion=config.allow_motion,
            allow_mode_transition=config.allow_mode_transition,
            command_timeout_action=config.command_timeout_action,
        )

    @property
    def action_features(self) -> dict[str, type]:
        return _motor_features(self.config)

    @property
    def observation_features(self) -> dict[str, Any]:
        return {
            **self.action_features,
            **{name: (cfg.height, cfg.width, 3) for name, cfg in self.config.cameras.items()},
        }

    @property
    def is_connected(self) -> bool:
        return (
            hasattr(self, "_group")
            and self._group.is_connected
            and all(camera.is_connected for camera in self.cameras.values())
        )

    def get_cameras(self) -> dict[str, Any]:
        return self.cameras

    def connect(self, calibrate: bool = True) -> None:
        if self.is_connected:
            raise DeviceAlreadyConnectedError()
        try:
            self._group.connect()
            for name, camera in self.cameras.items():
                self._camera_attempts.append(name)
                camera.connect()
        except BaseException:
            self._close_resources(suppress_errors=True)
            raise

    def get_observation(self) -> dict[str, Any]:
        if not self.is_connected:
            if self._group.is_connected or self._camera_attempts:
                self._close_resources(suppress_errors=True)
            raise DeviceNotConnectedError()
        try:
            observation = self._group.get_observation()
            for name, camera in self.cameras.items():
                frame = camera.read_latest(max_age_ms=self.config.camera_max_age_ms)
                if tuple(frame.shape) != self.observation_features[name] or str(frame.dtype) != "uint8":
                    raise ValueError(f"Camera {name!r} must return its configured RGB uint8 shape")
                observation[name] = frame
            return observation
        except BaseException:
            self._close_resources(suppress_errors=True)
            raise

    def send_action(self, action: dict[str, Any]) -> dict[str, Any]:
        if not self.is_connected:
            if self._group.is_connected or self._camera_attempts:
                self._close_resources(suppress_errors=True)
            raise DeviceNotConnectedError()
        return self._group.send_action({key: _native_scalar(value) for key, value in action.items()})

    @property
    def is_motion_paused(self) -> bool:
        """Whether application commands are paused while feedback is monitored."""
        return self._group.is_paused

    def pause_motion(self) -> None:
        """Pause new targets for saving/resetting; do not alter torque or mode.

        This is a software lifecycle operation, not an emergency stop. A target
        already accepted by the robot can still be in progress.
        """
        if not self.is_connected:
            raise DeviceNotConnectedError()
        self._group.pause()

    def resume_motion(self) -> None:
        """Resume only a healthy session; the next target must match both arms."""
        if not self.is_connected:
            raise DeviceNotConnectedError()
        self._group.resume()

    def _close_resources(self, *, suppress_errors: bool) -> None:
        errors: list[Exception] = []
        if hasattr(self, "_group"):
            try:
                self._group.disconnect()
            except Exception as exc:
                errors.append(exc)
        # Include partially opened cameras even if their is_connected is false.
        for name in reversed(getattr(self, "_camera_attempts", [])):
            try:
                self.cameras[name].disconnect()
            except Exception as exc:
                errors.append(exc)
        if hasattr(self, "_camera_attempts"):
            self._camera_attempts.clear()
        if errors:
            if suppress_errors:
                for exc in errors:
                    logger.error("Device cleanup failed; inspect connection resources: %s", exc)
            else:
                raise ExceptionGroup("PiPER disconnect encountered cleanup errors", errors)

    def disconnect(self) -> None:
        # Upstream lifecycle cleanup is sequential; report failures without
        # preventing another device's disconnect from running.
        self._close_resources(suppress_errors=True)


class PiperV3Leader(_LeaderDevice, Teleoperator):
    config_class = PiperV3LeaderConfig
    name = "piper_v3_leader"


class BiPiperV3Leader(_LeaderDevice, Teleoperator):
    config_class = BiPiperV3LeaderConfig
    name = "bi_piper_v3_leader"


class PiperV3Follower(_FollowerDevice, Robot):
    config_class = PiperV3FollowerConfig
    name = "piper_v3_follower"


class BiPiperV3Follower(_FollowerDevice, Robot):
    config_class = BiPiperV3FollowerConfig
    name = "bi_piper_v3_follower"
