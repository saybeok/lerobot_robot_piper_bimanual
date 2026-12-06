"""One controller for one arm or an ordered left/right pair.

Software guards stop *new commands*. They cannot guarantee a physical stop,
cancel an accepted trajectory, support an unpowered arm, or prevent collision.
"""

from __future__ import annotations

import logging
import math
import numbers
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import fields
from typing import Literal

from .model import (
    AXES,
    FOLLOWER_IDS,
    LEADER_IDS,
    ArmCommand,
    ArmSample,
    Backend,
    DataUnavailable,
    Limits,
    SafetyFault,
)

logger = logging.getLogger(__name__)
DEFAULT_LIMITS = Limits()


def feature_key(side: str, axis: str) -> str:
    return f"{side + '.' if side else ''}{axis}.pos"


def validate_limits(limits: Limits) -> None:
    if len(limits.joint_min_deg) != 6 or len(limits.joint_max_deg) != 6:
        raise ValueError("Exactly six joint limits are required.")
    for lower, upper in zip(limits.joint_min_deg, limits.joint_max_deg, strict=True):
        if not math.isfinite(lower) or not math.isfinite(upper) or lower >= upper:
            raise ValueError("Joint limits must be finite and increasing.")
    for field in fields(limits):
        value = getattr(limits, field.name)
        if isinstance(value, tuple):
            continue
        if isinstance(value, bool) or not isinstance(value, numbers.Real) or not math.isfinite(value):
            raise ValueError(f"Invalid limit: {field.name}")
        if field.name != "gripper_min_mm" and value <= 0:
            raise ValueError(f"{field.name} must be positive.")
    if not 0 <= limits.gripper_min_mm < limits.gripper_max_mm <= 100:
        raise ValueError("Expected 0 <= gripper_min_mm < gripper_max_mm <= 100.")
    if not isinstance(limits.speed_percent, int) or not 1 <= limits.speed_percent <= 100:
        raise ValueError("speed_percent must be an integer from 1 to 100.")
    if not isinstance(limits.gripper_effort_mnm, int) or not 1 <= limits.gripper_effort_mnm <= 1000:
        raise ValueError("This release limits gripper_effort_mnm to 1..1000.")


class _Group:
    role = ""

    def __init__(
        self,
        backends: dict[str, Backend],
        limits: Limits = DEFAULT_LIMITS,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        watchdog: bool = True,
    ) -> None:
        if set(backends) not in ({""}, {"left", "right"}):
            raise ValueError("Use one unnamed arm or exactly left and right arms.")
        self.backends = {side: backends[side] for side in ("", "left", "right") if side in backends}
        if len({backend.port for backend in backends.values()}) != len(backends):
            raise ValueError("Each arm requires a different CAN port.")
        if any(backend.role != self.role for backend in backends.values()):
            raise ValueError(f"All backends in this group must be {self.role} backends.")
        validate_limits(limits)
        self.limits = limits
        self.clock = clock
        self.sleep = sleep
        self._use_watchdog = watchdog
        self._connected = False
        self._ever_connected = False
        self._fault: str | None = None
        self._fault_lock = threading.Lock()
        self._command_lock = threading.Lock()
        self._sample_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_rx: dict[tuple[str, int], float] = {}
        self._armed = False
        self._last_command_at: float | None = None

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def fault(self) -> str | None:
        return self._fault

    @property
    def features(self) -> dict[str, type]:
        return {feature_key(side, axis): float for side in self.backends for axis in AXES}

    def _latch(self, message: str) -> SafetyFault:
        with self._fault_lock:
            if self._fault is None:
                self._fault = message
                logger.error("PiPER command stream fault: %s", message)
        return SafetyFault(self._fault)

    def _require_connected(self) -> None:
        if self._fault:
            raise SafetyFault(self._fault)
        if not self._connected:
            raise SafetyFault("Controller is not connected.")

    def _validate_sample(self, side: str, sample: ArmSample, now: float) -> None:
        required = LEADER_IDS if self.role == "leader" else FOLLOWER_IDS
        stamps = dict(sample.frame_times)
        missing = set(required) - stamps.keys()
        if missing:
            raise DataUnavailable(
                f"{side or 'arm'}: missing frames {','.join(hex(i) for i in sorted(missing))}"
            )
        for frame_id in required:
            stamp = stamps[frame_id]
            if not math.isfinite(stamp) or stamp <= 0 or stamp > now + 0.001:
                raise SafetyFault(f"{side or 'arm'}: invalid receive time for {frame_id:#x}")
            if now - stamp > self.limits.max_sample_age_s:
                raise SafetyFault(f"{side or 'arm'}: stale frame {frame_id:#x} ({now - stamp:.3f} s)")
            if stamp < self._last_rx.get((side, frame_id), stamp):
                raise SafetyFault(f"{side or 'arm'}: receive time moved backwards for {frame_id:#x}")
            self._last_rx[side, frame_id] = stamp
        joint_ids = LEADER_IDS[:3] if self.role == "leader" else (0x2A5, 0x2A6, 0x2A7)
        if (
            max(stamps[i] for i in joint_ids) - min(stamps[i] for i in joint_ids)
            > self.limits.max_joint_skew_s
        ):
            raise SafetyFault(f"{side or 'arm'}: joint-pair receive skew exceeds limit.")
        if len(sample.joints_deg) != 6 or not all(math.isfinite(v) for v in sample.values):
            raise SafetyFault(f"{side or 'arm'}: invalid joint/gripper feedback.")
        if sample.gripper_mode != "width":
            raise SafetyFault(f"{side or 'arm'}: angle-mode gripper is unsupported; width-mode mm required.")
        if self.role == "follower":
            if sample.error_code or sample.arm_status or sample.gripper_error or any(sample.motor_errors):
                raise SafetyFault(f"{side or 'arm'}: arm or motor reports an error; inspect diagnostics.")
            if len(sample.enabled) != 6 or len(sample.motor_errors) != 6:
                raise SafetyFault(f"{side or 'arm'}: incomplete motor status.")

    def _capture_all(self) -> dict[str, ArmSample]:
        with self._sample_lock:
            return self._capture_all_locked()

    def _capture_all_locked(self) -> dict[str, ArmSample]:
        result = {side: backend.capture() for side, backend in self.backends.items()}
        now = self.clock()
        for side, sample in result.items():
            self._validate_sample(side, sample, now)
        if len(result) == 2:
            joint_ids = LEADER_IDS[:3] if self.role == "leader" else (0x2A5, 0x2A6, 0x2A7)
            stamps = [dict(sample.frame_times)[i] for sample in result.values() for i in joint_ids]
            if max(stamps) - min(stamps) > self.limits.max_joint_skew_s:
                raise SafetyFault("Left/right joint sample receive skew exceeds limit.")
        return result

    def connect(self) -> None:
        if self._connected:
            raise SafetyFault("Already connected.")
        if self._fault or self._ever_connected:
            raise SafetyFault("Create a fresh controller after disconnect or fault; no automatic rearm.")
        self._ever_connected = True
        attempted: list[Backend] = []
        try:
            for backend in self.backends.values():
                attempted.append(backend)
                backend.open()
            deadline = self.clock() + self.limits.connect_timeout_s
            while True:
                try:
                    self._capture_all()
                    break
                except DataUnavailable as exc:
                    if self.clock() >= deadline:
                        raise SafetyFault(f"Initial CAN feedback timeout: {exc}") from exc
                    self.sleep(0.01)
            self._connected = True
        except BaseException as exc:
            for backend in reversed(attempted):
                try:
                    backend.close()
                except Exception:
                    logger.exception("Error while closing partially opened backend.")
            self._latch(str(exc))
            raise

    def disconnect(self) -> None:
        self._stop.set()
        self._connected = False
        if not self._command_lock.acquire(timeout=1.0):
            raise self._latch(
                "In-flight command did not finish; hardware stop may be required. Connections retained."
            )
        try:
            self._close_backends()
        finally:
            self._command_lock.release()

    def _close_backends(self) -> None:
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=1.0)
        self._armed = False
        errors: list[str] = []
        for backend in reversed(tuple(self.backends.values())):
            try:
                backend.close()
            except Exception as exc:
                errors.append(f"{backend.port}: {exc}")
        if errors:
            raise SafetyFault("Connection cleanup errors: " + "; ".join(errors))

    def _values(self, samples: Mapping[str, ArmSample]) -> dict[str, float]:
        return {
            feature_key(side, axis): float(value)
            for side, sample in samples.items()
            for axis, value in zip(AXES, sample.values, strict=True)
        }

    def _validate_targets(self, action: Mapping[str, float]) -> dict[str, ArmCommand]:
        if set(action) != set(self.features):
            raise SafetyFault(f"Action must contain exactly these keys: {list(self.features)}")
        commands = {}
        for side in self.backends:
            values = []
            for i, axis in enumerate(AXES):
                key = feature_key(side, axis)
                value = action[key]
                if isinstance(value, bool) or not isinstance(value, numbers.Real) or not math.isfinite(value):
                    raise SafetyFault(f"{key}: expected a finite real number.")
                lower = self.limits.joint_min_deg[i] if i < 6 else self.limits.gripper_min_mm
                upper = self.limits.joint_max_deg[i] if i < 6 else self.limits.gripper_max_mm
                if not lower <= value <= upper:
                    raise SafetyFault(f"{key}={value} outside [{lower}, {upper}]; no clipping applied.")
                values.append(float(value))
            commands[side] = ArmCommand(tuple(values[:6]), values[6])
        return commands


class LeaderGroup(_Group):
    role = "leader"

    def __init__(
        self,
        backends: dict[str, Backend],
        limits: Limits = DEFAULT_LIMITS,
        *,
        gripper_scale: float | dict[str, float] = 1.0,
        gripper_offset_mm: float | dict[str, float] = 0.0,
        **kwargs,
    ) -> None:
        super().__init__(backends, limits, **kwargs)
        self._scale = self._per_side(gripper_scale)
        self._offset = self._per_side(gripper_offset_mm)
        if any(v == 0 for v in self._scale.values()):
            raise ValueError("Gripper scale must be non-zero.")

    def _per_side(self, value: float | dict[str, float]) -> dict[str, float]:
        values = value if isinstance(value, dict) else dict.fromkeys(self.backends, value)
        if set(values) != set(self.backends) or not all(math.isfinite(v) for v in values.values()):
            raise ValueError("Supply finite gripper calibration values for every side.")
        return dict(values)

    def get_action(self) -> dict[str, float]:
        self._require_connected()
        try:
            action = self._values(self._capture_all())
            for side in self.backends:
                key = feature_key(side, "gripper")
                action[key] = action[key] * self._scale[side] + self._offset[side]
            self._validate_targets(action)
            return action
        except Exception as exc:
            raise self._latch(str(exc)) from exc


class FollowerGroup(_Group):
    role = "follower"

    def __init__(
        self,
        backends: dict[str, Backend],
        limits: Limits = DEFAULT_LIMITS,
        *,
        allow_motion: bool = False,
        allow_mode_transition: bool = False,
        command_timeout_action: Literal["fault", "pause"] = "fault",
        **kwargs,
    ) -> None:
        super().__init__(backends, limits, **kwargs)
        if command_timeout_action not in {"fault", "pause"}:
            raise ValueError("command_timeout_action must be 'fault' or 'pause'")
        self.allow_motion = allow_motion
        self.allow_mode_transition = allow_mode_transition
        self.command_timeout_action = command_timeout_action
        self._last_commands: dict[str, ArmCommand] | None = None
        self._lifecycle_lock = threading.RLock()
        self._paused = False
        self._deadline_paused = False
        self._write_in_progress = False
        self._needs_alignment = False

    @property
    def is_paused(self) -> bool:
        """Whether an explicit pause or expired target lease prevents writes."""
        with self._lifecycle_lock:
            return self._paused

    def pause(self) -> None:
        """Suspend target updates for an intentional episode/save interval.

        An in-flight paired write may finish before this method returns. No
        motor, mode, role, calibration or position command is issued here.
        The last accepted target may still execute: this is not a robot stop.

        Only the command-update deadline is suspended. Connected feedback and
        the mode/enable state of an already armed robot remain monitored. A
        missed ACTIVE deadline under the default fault policy, or any existing
        fault, cannot be cleared by pausing.
        Repeated calls while paused are harmless and do not change hardware.
        """
        self._require_connected()
        if not self._command_lock.acquire(timeout=1.0):
            raise self._latch("Timed out waiting for an in-flight command before pause.")
        try:
            with self._lifecycle_lock:
                self._require_connected()
                samples = self._capture_all()
                self._require_connected()
                if self._armed:
                    # Check BEFORE setting _paused so an expired ACTIVE stream
                    # cannot use pause/resume as an implicit fault reset.
                    self._check_running(samples)
                self._paused = True
                # An explicit application pause always needs explicit resume,
                # even if this call follows an automatically expired lease.
                self._deadline_paused = False
                self._needs_alignment = True
        except Exception as exc:
            raise self._latch(str(exc)) from exc
        finally:
            self._command_lock.release()

    def resume(self) -> None:
        """End an explicit pause without sending any robot command.

        The next action must pass fresh feedback and startup alignment checks
        for both arms. An already armed robot is not enabled or reconfigured
        again. Its next action must arrive within command_timeout_s. Calling
        resume on an ACTIVE stream does not renew that deadline or clear a
        fault. A controller which has never sent an action retains its usual
        explicit first-action arming path.
        """
        self._require_connected()
        if not self._command_lock.acquire(timeout=1.0):
            raise self._latch("Timed out waiting for an in-flight command before resume.")
        try:
            with self._lifecycle_lock:
                self._require_connected()
                samples = self._capture_all()
                self._require_connected()
                if self._armed:
                    self._check_running(samples)
                if not self._paused:
                    return
                self._paused = False
                self._deadline_paused = False
                self._needs_alignment = True
                self._last_commands = None
                self._last_command_at = self.clock() if self._armed else None
        except Exception as exc:
            raise self._latch(str(exc)) from exc
        finally:
            self._command_lock.release()

    def get_observation(self) -> dict[str, float]:
        self._require_connected()
        try:
            with self._lifecycle_lock:
                self._require_connected()
                samples = self._capture_all()
                self._require_connected()
                if self._armed:
                    self._check_running(samples)
                return self._values(samples)
        except Exception as exc:
            raise self._latch(str(exc)) from exc

    def _check_command_deadline(self) -> None:
        if (
            not self._paused
            and self._last_command_at is not None
            and self.clock() - self._last_command_at > self.limits.command_timeout_s
        ):
            if self.command_timeout_action == "pause" and not self._write_in_progress:
                # Native LeRobot saves/encodes episodes between synchronous
                # Robot calls, without a device-level pause callback. With the
                # explicit pause policy, a target lease expires here. Nothing
                # is retransmitted; feedback/mode/enable checks keep running.
                # A NEW send_action may start a new lease only after the same
                # fresh feedback and pose checks as an explicit resume.
                self._paused = True
                self._deadline_paused = True
                self._needs_alignment = True
                logger.info(
                    "PiPER target lease expired; writes paused. "
                    "The next action must pass fresh feedback and startup alignment checks."
                )
                return
            raise SafetyFault(
                "Command stream timed out; recreate the controller and realign before rearming."
            )

    def _check_running(self, samples: Mapping[str, ArmSample]) -> None:
        with self._lifecycle_lock:
            self._check_command_deadline()
            for side, sample in samples.items():
                if sample.ctrl_mode != 1 or not all(sample.enabled) or not sample.gripper_enabled:
                    raise SafetyFault(f"{side or 'arm'}: CAN mode or an enable bit was lost.")

    def _guard_pose(
        self, commands: Mapping[str, ArmCommand], samples: Mapping[str, ArmSample], *, startup: bool
    ) -> None:
        max_joint = self.limits.max_start_joint_error_deg if startup else self.limits.max_tracking_error_deg
        max_grip = self.limits.max_start_gripper_error_mm if startup else self.limits.max_tracking_error_mm
        for side, command in commands.items():
            sample = samples[side]
            if (
                max(abs(a - b) for a, b in zip(command.joints_deg, sample.joints_deg, strict=True))
                > max_joint
            ):
                raise SafetyFault(
                    f"{side or 'arm'}: {'startup alignment' if startup else 'tracking error'} exceeds {max_joint} deg."
                )
            if abs(command.gripper_mm - sample.gripper_mm) > max_grip:
                raise SafetyFault(f"{side or 'arm'}: gripper alignment/tracking error exceeds {max_grip} mm.")

    def _wait_for(
        self, predicate: Callable[[dict[str, ArmSample]], bool], label: str
    ) -> dict[str, ArmSample]:
        deadline = self.clock() + self.limits.enable_timeout_s
        while True:
            self._require_connected()
            samples = self._capture_all()
            if predicate(samples):
                return samples
            if self.clock() >= deadline:
                raise SafetyFault(f"Timed out waiting for {label}.")
            self.sleep(0.01)

    def _prepare(self, commands: dict[str, ArmCommand], samples: dict[str, ArmSample]) -> None:
        need_mode = {side: sample for side, sample in samples.items() if sample.ctrl_mode != 1}
        if need_mode and not self.allow_mode_transition:
            raise SafetyFault(
                "Follower is not in CAN_CTRL. Mode changes require explicit allow_mode_transition."
            )
        for side, sample in need_mode.items():
            if sample.ctrl_mode not in (0, 2) or sample.teach_status not in (0, 2):
                raise SafetyFault(
                    f"{side}: refuse mode change during teaching recording/playback or unsupported mode."
                )
        for mode in (0, 1):
            previous = {side: dict(samples[side].frame_times)[0x2A1] for side in need_mode}
            for side in need_mode:
                self._require_connected()
                self.backends[side].set_mode(mode, self.limits.speed_percent)
            if need_mode:
                samples = self._wait_for(
                    lambda snaps, mode=mode, previous=previous: all(
                        snaps[s].ctrl_mode == mode and dict(snaps[s].frame_times)[0x2A1] > previous[s]
                        for s in need_mode
                    ),
                    f"fresh mode {mode} acknowledgement",
                )
        # Establish the selected MOVE J position/velocity mode on every follower.
        previous = {side: dict(sample.frame_times)[0x2A1] for side, sample in samples.items()}
        for backend in self.backends.values():
            self._require_connected()
            backend.set_mode(1, self.limits.speed_percent)
        samples = self._wait_for(
            lambda snaps: all(
                s.ctrl_mode == 1 and dict(s.frame_times)[0x2A1] > previous[side] for side, s in snaps.items()
            ),
            "fresh CAN mode acknowledgement",
        )
        self._guard_pose(commands, samples, startup=True)
        before_enable = {side: dict(s.frame_times) for side, s in samples.items()}
        for backend in self.backends.values():
            self._require_connected()
            backend.enable()
        samples = self._wait_for(
            lambda snaps: all(
                all(s.enabled)
                and all(dict(s.frame_times)[i] > before_enable[side][i] for i in range(0x261, 0x267))
                for side, s in snaps.items()
            ),
            "six fresh enabled motor reports on every arm",
        )
        self._guard_pose(commands, samples, startup=True)
        if any(s.ctrl_mode != 1 for s in samples.values()):
            raise SafetyFault("Control mode changed while arming.")

    def _guard_rate(self, commands: Mapping[str, ArmCommand]) -> None:
        if self._last_commands is None or self._last_command_at is None:
            return
        dt = self.clock() - self._last_command_at
        if dt <= 0 or dt > self.limits.command_timeout_s:
            raise SafetyFault("Non-positive or expired command interval.")
        for side, command in commands.items():
            previous = self._last_commands[side]
            joint_delta = max(
                abs(a - b) for a, b in zip(command.joints_deg, previous.joints_deg, strict=True)
            )
            if joint_delta > self.limits.max_target_rate_deg_s * dt + 0.001:
                raise SafetyFault(
                    f"{side or 'arm'}: target changes too quickly (deg/s guard); no clipping applied."
                )
            if abs(command.gripper_mm - previous.gripper_mm) > self.limits.max_target_rate_mm_s * dt + 0.001:
                raise SafetyFault(
                    f"{side or 'arm'}: target changes too quickly (mm/s guard); no clipping applied."
                )

    def send_action(self, action: Mapping[str, float]) -> dict[str, float]:
        self._require_connected()
        if not self._command_lock.acquire(blocking=False):
            raise self._latch("Concurrent send_action calls are unsupported.")
        try:
            self._require_connected()
            with self._lifecycle_lock:
                try:
                    self._check_command_deadline()
                except Exception as exc:
                    raise self._latch(str(exc)) from exc
                if self._paused:
                    if not self._deadline_paused:
                        # Explicit pause is never implicitly resumed by a goal.
                        raise SafetyFault("Controller is paused; call resume() before sending an action.")
                    try:
                        samples = self._capture_all()
                        self._require_connected()
                        self._check_running(samples)
                    except Exception as exc:
                        raise self._latch(str(exc)) from exc
                    self._paused = False
                    self._deadline_paused = False
                    self._needs_alignment = True
                    self._last_commands = None
                    self._last_command_at = self.clock()
                # Never convert a slow/incomplete paired write into an idle
                # interval. Its timeout remains a latched fault in both modes.
                self._write_in_progress = True
            return self._send_action_locked(action)
        finally:
            with self._lifecycle_lock:
                self._write_in_progress = False
            self._command_lock.release()

    def _send_action_locked(self, action: Mapping[str, float]) -> dict[str, float]:
        """Execute with _command_lock held; lifecycle transitions cannot interleave."""
        try:
            if not self.allow_motion:
                raise SafetyFault("Motion is disabled. Explicitly set allow_motion=true after inspection.")
            commands = self._validate_targets(action)
            samples = self._capture_all()
            self._guard_pose(commands, samples, startup=not self._armed or self._needs_alignment)
            starting = not self._armed
            if starting:
                self._prepare(commands, samples)
            else:
                self._check_running(samples)
                self._guard_rate(commands)
            before_gripper = (
                {side: dict(backend.capture().frame_times)[0x2A8] for side, backend in self.backends.items()}
                if starting
                else {}
            )
            for side, backend in self.backends.items():
                with self._lifecycle_lock:
                    self._require_connected()
                    if not starting:
                        self._check_command_deadline()
                backend.write(commands[side], self.limits.speed_percent, self.limits.gripper_effort_mnm)
            if starting:
                samples = self._wait_for(
                    lambda snaps: all(
                        s.gripper_enabled and dict(s.frame_times)[0x2A8] > before_gripper[side]
                        for side, s in snaps.items()
                    ),
                    "fresh enabled gripper reports",
                )
                if any(s.ctrl_mode != 1 or not all(s.enabled) for s in samples.values()):
                    raise SafetyFault("Control mode/enable changed during first command.")
            with self._lifecycle_lock:
                self._require_connected()
                if not starting:
                    # A slow write must not silently renew an already expired
                    # command stream even if the monitor was not scheduled.
                    self._check_command_deadline()
                self._last_commands = commands
                self._last_command_at = self.clock()
                self._armed = True
                self._needs_alignment = False
                if self._use_watchdog and self._thread is None:
                    self._thread = threading.Thread(
                        target=self._watch, name="piper-command-watchdog", daemon=True
                    )
                    self._thread.start()
            # Never clip within Robot.send_action: lerobot-record v0.7.0 stores
            # the input action, not this return value. CAN quantization is 0.001.
            return {key: float(action[key]) for key in self.features}
        except Exception as exc:
            raise self._latch(str(exc)) from exc

    def _watch(self) -> None:
        while not self._stop.wait(min(0.02, self.limits.command_timeout_s / 4)):
            # Serializing sample/check with pause/resume prevents a monitor
            # iteration begun before pause from latching a stale deadline after
            # the intentional pause has taken effect.
            with self._lifecycle_lock:
                if self._stop.is_set() or not self._armed or self._fault or not self._connected:
                    continue
                try:
                    samples = self._capture_all()
                    if self._stop.is_set() or not self._connected:
                        continue
                    self._check_running(samples)
                except Exception as exc:
                    if not self._stop.is_set() and self._connected:
                        self._latch(str(exc))
