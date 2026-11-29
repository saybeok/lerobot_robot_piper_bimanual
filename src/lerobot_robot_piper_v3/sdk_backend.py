"""Version-pinned PiPER SDK writer and receive-only SocketCAN observer.

Robot commands are encoded by the official SDK. Independent raw-frame
observation avoids the SDK's aggregate joint timestamp and mutable-cache
pitfalls. Opening and closing this adapter do not command any robot motion.
"""

from __future__ import annotations

import importlib.metadata
import json
import logging
import math
import os
import platform
import re
import stat
import struct
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

from .model import (
    FOLLOWER_IDS,
    LEADER_IDS,
    ArmCommand,
    ArmSample,
    DataUnavailable,
    PiperError,
    Role,
    SafetyFault,
)

logger = logging.getLogger(__name__)
SDK_VERSION = "0.7.0a1"
TX_TIMEOUT_S = 0.05
MAX_RX_QUEUE_AGE_S = 0.1
MAX_WALL_CLOCK_STEP_S = 0.005
MAX_FUTURE_TIMESTAMP_S = 0.005
Frame = tuple[bytes, float]
JointTuple = tuple[float, float, float, float, float, float]


def decode_sample(role: Role, frames: Mapping[int, Frame]) -> ArmSample:
    """Decode an immutable snapshot. This does not certify its freshness.

    CAN integers are big endian. Joint values are millidegrees, width is
    micrometres. Mode and per-ID receive-time checks remain explicit.
    """
    if role not in ("leader", "follower"):
        raise ValueError(f"Unsupported role: {role}")
    required = LEADER_IDS if role == "leader" else FOLLOWER_IDS
    missing = [frame_id for frame_id in required if frame_id not in frames]
    if missing:
        ids = ", ".join(f"0x{frame_id:03X}" for frame_id in missing)
        raise DataUnavailable(f"Waiting for required {role} CAN frames: {ids}")
    for frame_id in required:
        data, received = frames[frame_id]
        if len(data) != 8 or not math.isfinite(received):
            raise SafetyFault(f"Invalid CAN payload or receive time for 0x{frame_id:03X}")

    pair_ids = (0x155, 0x156, 0x157) if role == "leader" else (0x2A5, 0x2A6, 0x2A7)
    joint_values = [
        raw / 1000.0 for frame_id in pair_ids for raw in struct.unpack(">ii", frames[frame_id][0])
    ]
    joints = cast(JointTuple, tuple(joint_values))
    frame_times = tuple((frame_id, frames[frame_id][1]) for frame_id in required)
    gripper_id = 0x159 if role == "leader" else 0x2A8
    gripper = frames[gripper_id][0]
    raw_width = struct.unpack(">i", gripper[:4])[0]

    if role == "leader":
        command_code = gripper[6]
        if command_code not in (0x00, 0x01, 0x02, 0x03):
            raise SafetyFault(
                f"Leader gripper code 0x{command_code:02X} is not width mode. "
                "This plugin supports width-mode grippers only."
            )
        # Keep a negative leader reading intact. A declared calibration maps
        # it to follower width; silently applying abs() would hide mistakes.
        return ArmSample(
            joints_deg=joints,
            gripper_mm=raw_width / 1000.0,
            frame_times=frame_times,
            gripper_enabled=bool(command_code & 1),
        )

    if gripper[7] != 0:
        raise SafetyFault(
            f"Follower gripper mode 0x{gripper[7]:02X} is not width mode. "
            "Do not interpret angle feedback as millimetres."
        )
    status = frames[0x2A1][0]
    motor_codes = tuple(frames[frame_id][0][5] for frame_id in range(0x261, 0x267))
    return ArmSample(
        joints_deg=joints,
        gripper_mm=raw_width / 1000.0,
        frame_times=frame_times,
        ctrl_mode=status[0],
        teach_status=status[3],
        arm_status=status[1],
        error_code=int.from_bytes(status[6:8], "big", signed=False),
        enabled=tuple(bool(code & 0x40) for code in motor_codes),
        motor_errors=tuple(code & 0xBF for code in motor_codes),
        gripper_enabled=bool(gripper[6] & 0x40),
        gripper_error=gripper[6] & 0x3F,
    )


class FrameBuffer:
    """Thread-safe immutable bytes and monotonic receive times per CAN ID.

    Hardware use requires the SocketCAN kernel timestamp. Its queue age is
    subtracted from the local monotonic receive time so that draining an old
    OS backlog cannot make a disconnected arm appear fresh. The permissive
    default exists for pure frame-parser tests, never hardware operation.
    """

    def __init__(
        self,
        role: Role,
        clock: Callable[[], float] = time.monotonic,
        *,
        require_kernel_timestamps: bool = False,
        wall_clock: Callable[[], float] = time.time,
    ):
        if role not in ("leader", "follower"):
            raise ValueError(f"Unsupported role: {role}")
        self.role = role
        self.required = LEADER_IDS if role == "leader" else FOLLOWER_IDS
        self._clock = clock
        self._wall_clock = wall_clock
        self._require_kernel_timestamps = require_kernel_timestamps
        self._clock_offset: float | None = None
        self._lock = threading.Lock()
        self._frames: dict[int, Frame] = {}
        self._fault: str | None = None

    def fail(self, reason: str) -> None:
        with self._lock:
            if self._fault is None:
                self._fault = reason

    def raise_if_faulted(self) -> None:
        with self._lock:
            if self._fault is not None:
                raise SafetyFault(self._fault)

    def _receive_time(self, message: Any) -> float:
        if not self._require_kernel_timestamps:
            return self._clock()
        timestamp = getattr(message, "timestamp", None)
        if not isinstance(timestamp, (int, float)) or not math.isfinite(timestamp) or timestamp <= 0:
            raise SafetyFault("Missing or invalid SocketCAN kernel receive timestamp")
        before = self._clock()
        wall_now = self._wall_clock()
        after = self._clock()
        if not all(math.isfinite(value) for value in (before, wall_now, after)):
            raise SafetyFault("Non-finite host clock reading")
        if after < before or after - before > MAX_WALL_CLOCK_STEP_S:
            raise SafetyFault("Host clock sampling was interrupted or moved backwards")
        received = (before + after) / 2.0
        offset = wall_now - received
        with self._lock:
            previous_offset = self._clock_offset
            self._clock_offset = offset
        if previous_offset is not None and abs(offset - previous_offset) > MAX_WALL_CLOCK_STEP_S:
            raise SafetyFault("Host wall clock jumped relative to the monotonic clock")
        age = wall_now - timestamp
        if age < -MAX_FUTURE_TIMESTAMP_S:
            raise SafetyFault("CAN receive timestamp is in the future; clock relation is invalid")
        if age > MAX_RX_QUEUE_AGE_S:
            raise SafetyFault(f"CAN frame waited {age:.3f}s in the receive queue; refusing stale backlog")
        return received - max(age, 0.0)

    def ingest(self, message: Any) -> None:
        # Controller error reports remain faults even if the kernel labels
        # them locally generated; the RX-only gate applies to ordinary data.
        if message.is_error_frame:
            self.fail(f"SocketCAN error frame received (0x{message.arbitration_id:X})")
            return
        # SocketCAN marks locally looped-back outgoing frames is_rx=False.
        # Do not mistake a local control write for a live leader heartbeat.
        if not getattr(message, "is_rx", True):
            return
        if message.is_extended_id or message.arbitration_id not in self.required:
            return
        frame_id = int(message.arbitration_id)
        if message.is_remote_frame or getattr(message, "is_fd", False):
            self.fail(f"Unexpected remote/FD frame for 0x{frame_id:03X}")
            return
        if message.dlc != 8 or len(message.data) != 8:
            self.fail(f"Malformed CAN frame 0x{frame_id:03X}: expected 8 bytes")
            return
        data = bytes(message.data)
        try:
            received = self._receive_time(message)
        except SafetyFault as exc:
            self.fail(str(exc))
            return
        with self._lock:
            self._frames[frame_id] = (data, received)

    def capture(self) -> ArmSample:
        with self._lock:
            if self._fault is not None:
                raise SafetyFault(self._fault)
            frames = dict(self._frames)
        try:
            return decode_sample(self.role, frames)
        except SafetyFault as exc:
            self.fail(str(exc))
            raise


def inspect_can_interface(port: str) -> int:
    """Read interface state and bitrate; never rename or reconfigure it."""
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,15}", port):
        raise PiperError("CAN port must be a valid explicit Linux interface name")
    try:
        completed = subprocess.run(
            ["ip", "-json", "-details", "link", "show", "dev", port],
            check=True,
            text=True,
            capture_output=True,
            timeout=2.0,
        )
        entries = json.loads(completed.stdout)
        if len(entries) != 1:
            raise ValueError("expected exactly one interface")
        link = entries[0]
        info = link["linkinfo"]
        data = info["info_data"]
        bitrate = data.get("bittiming", {}).get("bitrate", data.get("bitrate"))
        state = data.get("state")
        if info["info_kind"] != "can":
            raise PiperError(f"{port} is not a physical SocketCAN interface")
        if "UP" not in link.get("flags", []):
            raise PiperError(f"{port} is DOWN; configure SocketCAN before opening the plugin")
        if bitrate != 1_000_000:
            raise PiperError(f"{port} bitrate is {bitrate}; expected 1000000 bps")
        if state != "ERROR-ACTIVE":
            raise PiperError(f"{port} CAN state is {state}; expected ERROR-ACTIVE")
        return int(link["ifindex"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
        raise PiperError(f"Cannot inspect CAN interface {port}: {exc}") from exc


class PortLock:
    """Advisory, per-user, per-interface lock for cooperating plugin processes.

    This does not stop other SDK clients or processes which ignore the lock.
    The file is intentionally not unlinked while the lock is released.
    """

    def __init__(self, ifindex: int, port: str):
        self.ifindex = ifindex
        self.port = port
        self.fd: int | None = None

    def acquire(self) -> None:
        import fcntl

        root = Path(tempfile.gettempdir()) / f"piper-v3-locks-{os.getuid()}"
        root.mkdir(mode=0o700, parents=False, exist_ok=True)
        info = root.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PiperError(f"Unsafe permissions on local lock directory: {root}")
        path = root / f"can-ifindex-{self.ifindex}.lock"
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            os.ftruncate(fd, 0)
            os.write(fd, f"pid={os.getpid()} port={self.port}\n".encode("ascii"))
        except BlockingIOError as exc:
            os.close(fd)
            raise PiperError(f"{self.port} is already held by another PiPER V3 controller") from exc
        except BaseException:
            os.close(fd)
            raise
        self.fd = fd

    def release(self) -> None:
        if self.fd is not None:
            import fcntl

            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd = None


class CheckedSdkTransport:
    """0.7.0a1 compatibility shim: bounded TX and observable failures.

    The official public command methods only log transport error return codes.
    We preserve their encoding and install instance-scoped transport wrappers
    using GetCanBus(). They are restored on close. This is a version-specific
    shim, not a stable upstream extension API or hardware delivery receipt.
    """

    def __init__(self, sdk: Any, timeout: float = TX_TIMEOUT_S):
        self.transport = sdk.GetCanBus()
        self.timeout = timeout
        self.bus = self.transport.send_bus
        if self.bus is None:
            raise PiperError("SDK failed to open its CAN transmit socket")
        self._original_send = self.bus.send
        self._original_message = self.transport.SendCanMessage
        self._installed = False

    def install(self) -> None:
        original_send = self._original_send
        original_message = self._original_message

        def bounded_send(message: Any, timeout: float | None = None) -> Any:
            bounded = self.timeout if timeout is None else min(timeout, self.timeout)
            return original_send(message, timeout=bounded)

        def checked_message(*args: Any, **kwargs: Any) -> Any:
            result = original_message(*args, **kwargs)
            if result != self.transport.CAN_STATUS.SEND_MESSAGE_SUCCESS:
                raise SafetyFault(f"PiPER SDK CAN transmit failed: {result}")
            return result

        self.bus.send = bounded_send
        self.transport.SendCanMessage = checked_message
        self._installed = True

    def restore(self) -> None:
        if self._installed:
            self.bus.send = self._original_send
            self.transport.SendCanMessage = self._original_message
            self._installed = False


class SdkBackend:
    """Official SDK command adapter for one explicitly named independent bus."""

    def __init__(self, port: str, role: Role):
        if role not in ("leader", "follower"):
            raise ValueError(f"Unsupported role: {role}")
        self.port = port
        self.role = role
        self._sdk: Any = None
        self._observer: Any = None
        self._buffer = FrameBuffer(role, require_kernel_timestamps=True)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock: PortLock | None = None
        self._transport: CheckedSdkTransport | None = None
        self._write_lock = threading.Lock()
        self._opened = False

    def open(self) -> None:
        if self._opened:
            raise PiperError(f"{self.port} is already open")
        if platform.system() != "Linux":
            raise PiperError("Hardware operation requires Linux SocketCAN")
        try:
            version = importlib.metadata.version("piper-sdk")
        except importlib.metadata.PackageNotFoundError as exc:
            raise PiperError(f"Install piper_sdk=={SDK_VERSION} in this environment") from exc
        if version != SDK_VERSION:
            raise PiperError(f"SDK {version} is not validated by this adapter; require {SDK_VERSION}")

        # Lazy imports allow mock-only use without the hardware dependencies.
        import can
        from piper_sdk import C_PiperInterface_V3

        ifindex = inspect_can_interface(self.port)
        self._lock = PortLock(ifindex, self.port)
        self._lock.acquire()
        self._buffer = FrameBuffer(self.role, require_kernel_timestamps=True)
        self._stop.clear()
        try:
            self._observer = can.Bus(
                interface="socketcan",
                channel=self.port,
                receive_own_messages=False,
                local_loopback=False,
                can_filters=[
                    {"can_id": i, "can_mask": 0x7FF, "extended": False} for i in self._buffer.required
                ],
            )
            # Begin draining the kernel socket before SDK initialization.
            # Slow construction must not accumulate a misleading backlog.
            self._thread = threading.Thread(
                target=self._receive,
                name=f"piper-v3-monitor-{self.port}",
                daemon=True,
            )
            self._thread.start()
            self._sdk = C_PiperInterface_V3(
                can_name=self.port,
                judge_flag=True,
                can_auto_init=True,
                start_sdk_joint_limit=False,
                start_sdk_gripper_limit=False,
            )
            self._sdk.ConnectPort(piper_init=False)
            if not self._sdk.get_connect_status():
                raise PiperError(f"SDK did not connect to {self.port}")
            self._transport = CheckedSdkTransport(self._sdk)
            self._transport.install()
            self._opened = True
        except BaseException:
            self.close()
            raise

    def _receive(self) -> None:
        import can

        while not self._stop.is_set():
            try:
                if self._observer.state != can.BusState.ACTIVE:
                    self._buffer.fail(f"{self.port}: SocketCAN is not ACTIVE")
                    return
                message = self._observer.recv(timeout=0.05)
                if message is not None:
                    self._buffer.ingest(message)
            except Exception as exc:
                if not self._stop.is_set():
                    self._buffer.fail(f"{self.port}: CAN receive failed: {exc}")
                return

    def capture(self) -> ArmSample:
        if not self._opened:
            raise DataUnavailable(f"{self.port} is not connected")
        return self._buffer.capture()

    def _command(self, operation: Callable[[], Any]) -> None:
        if not self._opened or self._sdk is None:
            raise PiperError(f"{self.port} is not connected")
        if self.role != "follower":
            raise SafetyFault("This adapter never sends robot control commands to a leader")
        self._buffer.raise_if_faulted()
        if not self._write_lock.acquire(timeout=0.1):
            raise SafetyFault(f"{self.port}: concurrent command timeout")
        try:
            self._buffer.raise_if_faulted()
            operation()
        except Exception as exc:
            self._buffer.fail(f"{self.port}: command failed: {exc}")
            raise SafetyFault(f"{self.port}: command failed: {exc}") from exc
        finally:
            self._write_lock.release()

    def set_mode(self, mode: int, speed_percent: int) -> None:
        if mode not in (0x00, 0x01):
            raise ValueError("Only explicit STANDBY or CAN_CTRL is supported")
        if type(speed_percent) is not int or not 0 <= speed_percent <= 100:
            raise ValueError("speed_percent must be an integer from 0 to 100")
        self._command(lambda: self._sdk.ModeCtrl(mode, 0x01, speed_percent, 0x00))

    def enable(self) -> None:
        # The returned bool reflects cached status before the enable write.
        # The controller must wait for fresh per-motor feedback afterwards.
        self._command(lambda: self._sdk.EnablePiper())

    def write(self, command: ArmCommand, speed_percent: int, effort_mnm: int) -> None:
        if len(command.joints_deg) != 6 or not all(math.isfinite(v) for v in command.joints_deg):
            raise SafetyFault("A joint command must contain six finite degree values")
        if not math.isfinite(command.gripper_mm) or command.gripper_mm < 0:
            raise SafetyFault("A follower gripper command must be a finite nonnegative width")
        if type(speed_percent) is not int or not 1 <= speed_percent <= 100:
            raise ValueError("speed_percent must be an integer from 1 to 100")
        if type(effort_mnm) is not int or not 0 <= effort_mnm <= 5000:
            raise ValueError("effort_mnm must be an integer from 0 to 5000")
        joints = tuple(round(v * 1000.0) for v in command.joints_deg)
        width = round(command.gripper_mm * 1000.0)
        if any(not -(2**31) <= v < 2**31 for v in (*joints, width)):
            raise SafetyFault("A command exceeds the CAN signed 32-bit field range")

        def send() -> None:
            self._sdk.ModeCtrl(0x01, 0x01, speed_percent, 0x00)
            self._sdk.JointCtrl(*joints)
            # No clear-error or zero-setting flags are copied from the leader.
            self._sdk.GripperCtrl_V3(width, effort_mnm, 0x01, 0x00)

        self._command(send)

    def close(self) -> None:
        """Close sockets only; no motor disable, role edits, reset, or parking.

        This is not a robot stop. The controller owns its explicit shutdown
        policy, and hardware stopping/support remains the operator's task.
        """
        self._opened = False
        self._stop.set()
        try:
            if self._observer is not None:
                self._observer.shutdown()
        except Exception as exc:
            logger.warning("Closing CAN observer %s: %s", self.port, exc)
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=0.2)
        self._thread = None
        self._observer = None
        try:
            if self._transport is not None:
                self._transport.restore()
            if self._sdk is not None:
                # 0.7.0a1 DisconnectPort does not stop its monitor/FPS worker.
                # Explicitly end those local threads; these are not CAN writes.
                for name in ("_read_can_stop_event", "_can_monitor_stop_event"):
                    event = getattr(self._sdk, name, None)
                    if event is not None:
                        event.set()
                self._sdk.DisconnectPort(thread_timeout=0.2)
                for name in ("_can_deal_th", "_can_monitor_th"):
                    thread = getattr(self._sdk, name, None)
                    if thread is not None and thread is not threading.current_thread():
                        thread.join(timeout=1.2)
                fps = getattr(self._sdk, "_fps_counter", None)
                if fps is not None:
                    with fps.lock:
                        fps.running = False
                        fps.stop_event.set()
                    if fps.thread is not None and fps.thread is not threading.current_thread():
                        fps.thread.join(timeout=0.2)
        except Exception as exc:
            logger.warning("Closing PiPER SDK %s: %s", self.port, exc)
        finally:
            self._transport = None
            self._sdk = None
            if self._lock is not None:
                self._lock.release()
            self._lock = None
