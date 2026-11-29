"""Deterministic offline backend; never imports an SDK or opens a CAN socket.

This backend models commands and feedback, not dynamics, collisions or brakes.
It is suitable for API/recording smoke tests and injected-fault regression tests.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import replace

from .model import (
    FOLLOWER_IDS,
    LEADER_IDS,
    ArmCommand,
    ArmSample,
    DataUnavailable,
    Role,
)


class MockBackend:
    """A static leader and an ideal position-following follower by default.

    ``trajectory`` optionally supplies a leader target at the injected monotonic
    time. No trajectory is enabled by default: connecting a mock does not invent
    an automatic demonstration movement.

    Test hooks are deliberately public. Change ``sample`` using
    :func:`dataclasses.replace` to inject status/pose changes. Use
    ``frame_time_overrides`` or ``missing_ids`` to inject partial-frame faults.
    Set ``refresh_frames=False`` to freeze the complete sample. Each ``*_error``
    accepts an exception instance to be raised by that operation.
    """

    def __init__(
        self,
        port: str,
        role: Role,
        *,
        clock: Callable[[], float] = time.monotonic,
        trajectory: Callable[[float], ArmCommand] | None = None,
    ) -> None:
        if role not in ("leader", "follower"):
            raise ValueError("role must be 'leader' or 'follower'")
        self.port = port
        self.role = role
        self.clock = clock
        self.trajectory = trajectory
        self.opened = False
        self.calls: list[tuple] = []
        self.commands: list[ArmCommand] = []
        self.capture_count = 0

        self.refresh_frames = True
        self.frame_time_overrides: dict[int, float] = {}
        self.missing_ids: set[int] = set()
        self.mode_succeeds = True
        self.enable_succeeds = True
        self.follow_commands = True

        self.open_error: Exception | None = None
        self.capture_error: Exception | None = None
        self.mode_error: Exception | None = None
        self.enable_error: Exception | None = None
        self.write_error: Exception | None = None

        ids = LEADER_IDS if role == "leader" else FOLLOWER_IDS
        now = self.clock()
        self.sample = ArmSample(
            joints_deg=(0.0, 10.0, -10.0, 0.0, 0.0, 0.0),
            gripper_mm=20.0,
            frame_times=tuple((frame_id, now) for frame_id in ids),
            ctrl_mode=None if role == "leader" else 0x01,
            teach_status=None if role == "leader" else 0x00,
            enabled=() if role == "leader" else (False,) * 6,
            motor_errors=() if role == "leader" else (0,) * 6,
            gripper_enabled=False,
        )

    def open(self) -> None:
        self.calls.append(("open",))
        if self.open_error is not None:
            raise self.open_error
        self.opened = True

    def close(self) -> None:
        self.calls.append(("close",))
        self.opened = False

    def capture(self) -> ArmSample:
        self.capture_count += 1
        if not self.opened:
            raise DataUnavailable(f"Mock CAN port {self.port!r} is closed")
        if self.capture_error is not None:
            raise self.capture_error
        now = self.clock()
        if self.role == "leader" and self.trajectory is not None:
            target = self.trajectory(now)
            self.sample = replace(
                self.sample,
                joints_deg=target.joints_deg,
                gripper_mm=target.gripper_mm,
            )

        times = dict(self.sample.frame_times)
        if self.refresh_frames:
            ids = LEADER_IDS if self.role == "leader" else FOLLOWER_IDS
            times = {frame_id: now for frame_id in ids}
        times.update(self.frame_time_overrides)
        for frame_id in self.missing_ids:
            times.pop(frame_id, None)
        self.sample = replace(self.sample, frame_times=tuple(sorted(times.items())))
        return self.sample

    def set_mode(self, mode: int, speed_percent: int) -> None:
        self._require_follower()
        self.calls.append(("set_mode", mode, speed_percent))
        if self.mode_error is not None:
            raise self.mode_error
        if self.mode_succeeds:
            # STOP_RECORDING may remain after a successful CAN-mode transition.
            # Retaining it exercises the behavior observed on the user's device.
            self.sample = replace(self.sample, ctrl_mode=mode)

    def enable(self) -> None:
        self._require_follower()
        self.calls.append(("enable",))
        if self.enable_error is not None:
            raise self.enable_error
        if self.enable_succeeds:
            self.sample = replace(self.sample, enabled=(True,) * 6)

    def write(
        self,
        command: ArmCommand,
        speed_percent: int,
        effort_mnm: int,
    ) -> None:
        self._require_follower()
        self.calls.append(("write", command, speed_percent, effort_mnm))
        if self.write_error is not None:
            raise self.write_error
        self.commands.append(command)
        # A stuck mechanism can acknowledge enable without changing position.
        self.sample = replace(self.sample, gripper_enabled=True)
        if self.follow_commands:
            self.sample = replace(
                self.sample,
                joints_deg=command.joints_deg,
                gripper_mm=command.gripper_mm,
            )

    def _require_follower(self) -> None:
        if not self.opened:
            raise DataUnavailable(f"Mock CAN port {self.port!r} is closed")
        if self.role != "follower":
            raise RuntimeError("A leader backend must never receive motion writes")
