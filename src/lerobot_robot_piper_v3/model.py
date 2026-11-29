"""Small immutable contracts shared by the controller, SDK adapter and tests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

Role = Literal["leader", "follower"]
AXES = ("joint_1", "joint_2", "joint_3", "joint_4", "joint_5", "joint_6", "gripper")
LEADER_IDS = (0x155, 0x156, 0x157, 0x159)
FOLLOWER_IDS = (0x2A1, 0x2A5, 0x2A6, 0x2A7, 0x2A8, 0x261, 0x262, 0x263, 0x264, 0x265, 0x266)


class PiperError(RuntimeError):
    """Base class for explicit, actionable controller failures."""


class DataUnavailable(PiperError):
    """One or more required frames have not arrived yet."""


class SafetyFault(PiperError):
    """Fault latched until this controller is disconnected and recreated."""


@dataclass(frozen=True)
class ArmSample:
    """Physical units: six degrees values and one gripper opening in mm.

    frame_times are per-ID kernel arrival times mapped to the local monotonic
    clock, corrected for socket queue delay (synthetic times in mocks). They
    are not robot time or a hardware synchronized clock.
    """

    joints_deg: tuple[float, float, float, float, float, float]
    gripper_mm: float
    frame_times: tuple[tuple[int, float], ...]
    ctrl_mode: int | None = None
    teach_status: int | None = None
    arm_status: int = 0
    error_code: int = 0
    enabled: tuple[bool, ...] = ()
    motor_errors: tuple[int, ...] = ()
    gripper_enabled: bool = False
    gripper_error: int = 0
    gripper_mode: str = "width"

    @property
    def values(self) -> tuple[float, ...]:
        return (*self.joints_deg, self.gripper_mm)


@dataclass(frozen=True)
class ArmCommand:
    joints_deg: tuple[float, float, float, float, float, float]
    gripper_mm: float


class Backend(Protocol):
    """All motion writes go through the official SDK implementation.

    open/close/capture must not enable, disable, reset, park, change roles,
    calibrate, rename CAN ports or start teaching/playback.
    """

    port: str
    role: Role

    def open(self) -> None: ...
    def close(self) -> None: ...
    def capture(self) -> ArmSample: ...
    def set_mode(self, mode: int, speed_percent: int) -> None: ...
    def enable(self) -> None: ...
    def write(self, command: ArmCommand, speed_percent: int, effort_mnm: int) -> None: ...


@dataclass(frozen=True)
class Limits:
    """Conservative software envelope; not a certified collision/velocity limit."""

    joint_min_deg: tuple[float, ...] = (-150.0, 0.0, -170.0, -100.0, -65.0, -120.0)
    joint_max_deg: tuple[float, ...] = (150.0, 180.0, 0.0, 100.0, 65.0, 120.0)
    gripper_min_mm: float = 0.0
    gripper_max_mm: float = 68.0
    max_start_joint_error_deg: float = 5.0
    max_start_gripper_error_mm: float = 5.0
    max_tracking_error_deg: float = 15.0
    max_tracking_error_mm: float = 15.0
    max_target_rate_deg_s: float = 30.0
    max_target_rate_mm_s: float = 40.0
    max_sample_age_s: float = 0.25
    max_joint_skew_s: float = 0.05
    command_timeout_s: float = 0.25
    connect_timeout_s: float = 5.0
    enable_timeout_s: float = 5.0
    speed_percent: int = 20
    gripper_effort_mnm: int = 500
