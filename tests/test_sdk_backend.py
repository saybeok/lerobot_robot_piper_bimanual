"""Wire-level and transport-contract checks without real robot hardware."""

from __future__ import annotations

import json
import struct
import time
from enum import IntEnum
from types import SimpleNamespace

import pytest

from lerobot_robot_piper_v3.model import (
    FOLLOWER_IDS,
    LEADER_IDS,
    ArmCommand,
    DataUnavailable,
    PiperError,
    SafetyFault,
)
from lerobot_robot_piper_v3.sdk_backend import (
    CheckedSdkTransport,
    FrameBuffer,
    PortLock,
    SdkBackend,
    decode_sample,
    inspect_can_interface,
)


def leader_frames():
    return {
        0x155: (struct.pack(">ii", -1000, 2000), 10.0),
        0x156: (struct.pack(">ii", -3000, 4000), 10.01),
        0x157: (struct.pack(">ii", -5000, 6000), 10.02),
        0x159: (struct.pack(">iHBB", -1500, 1000, 1, 0), 10.03),
    }


def follower_frames():
    frames = {frame_id: (bytes(8), 10.0) for frame_id in FOLLOWER_IDS}
    frames[0x2A1] = (bytes([1, 0, 1, 2, 0, 0, 0x01, 0x02]), 10.01)
    for joint_id, leader_id in zip((0x2A5, 0x2A6, 0x2A7), (0x155, 0x156, 0x157), strict=True):
        frames[joint_id] = leader_frames()[leader_id]
    frames[0x2A8] = (struct.pack(">ihBB", 12345, -2, 0xC0, 0), 10.03)
    for frame_id in range(0x261, 0x267):
        frames[frame_id] = (bytes([0, 230, 0, 25, 25, 0x40, 0, 0]), 10.04)
    return frames


def message(frame_id, data, **kwargs):
    fields = dict(
        arbitration_id=frame_id,
        data=bytearray(data),
        dlc=len(data),
        is_rx=True,
        is_extended_id=False,
        is_remote_frame=False,
        is_error_frame=False,
        is_fd=False,
    )
    fields.update(kwargs)
    return SimpleNamespace(**fields)


def test_leader_units_and_negative_width_are_preserved():
    sample = decode_sample("leader", leader_frames())
    assert sample.joints_deg == (-1, 2, -3, 4, -5, 6)
    assert sample.gripper_mm == -1.5
    assert sample.frame_times == tuple((i, leader_frames()[i][1]) for i in LEADER_IDS)
    assert sample.ctrl_mode is None


def test_follower_error_masks_preserve_enable_and_ignore_homing_bit():
    frames = follower_frames()
    frames[0x261] = (bytes([0, 0, 0, 0, 0, 0xC1, 0, 0]), 10.05)
    sample = decode_sample("follower", frames)
    assert sample.ctrl_mode == 1
    assert sample.teach_status == 2
    assert sample.error_code == 0x0102
    assert all(sample.enabled)
    assert sample.motor_errors == (0x81, 0, 0, 0, 0, 0)
    assert sample.gripper_mm == 12.345
    assert sample.gripper_enabled
    assert sample.gripper_error == 0


@pytest.mark.parametrize("role,missing_id", [("leader", 0x156), ("follower", 0x265)])
def test_missing_individual_pair_or_motor_is_not_an_available_sample(role, missing_id):
    frames = leader_frames() if role == "leader" else follower_frames()
    del frames[missing_id]
    with pytest.raises(DataUnavailable, match=f"0x{missing_id:03X}"):
        decode_sample(role, frames)


@pytest.mark.parametrize("role,frame_id", [("leader", 0x159), ("follower", 0x2A8)])
def test_angle_mode_is_rejected_instead_of_converted_to_width(role, frame_id):
    frames = leader_frames() if role == "leader" else follower_frames()
    data = bytearray(frames[frame_id][0])
    data[6 if role == "leader" else 7] = 5 if role == "leader" else 1
    frames[frame_id] = (bytes(data), 10.0)
    with pytest.raises(SafetyFault, match="width mode"):
        decode_sample(role, frames)


def test_frame_buffer_freezes_bytes_and_keeps_each_receive_time():
    ticks = iter((20.0, 20.1, 20.2, 20.3, 21.0))
    buffer = FrameBuffer("leader", clock=lambda: next(ticks))
    for frame_id, (data, _) in leader_frames().items():
        msg = message(frame_id, data)
        buffer.ingest(msg)
        msg.data[:] = bytes(8)
    first = buffer.capture()
    assert first.joints_deg == (-1, 2, -3, 4, -5, 6)
    buffer.ingest(message(0x155, struct.pack(">ii", 7000, 8000)))
    second = buffer.capture()
    assert dict(second.frame_times)[0x155] == 21.0
    assert dict(second.frame_times)[0x156] == 20.1
    assert second.joints_deg[:2] == (7, 8)
    assert first.joints_deg[:2] == (-1, 2)


def test_loopback_frames_cannot_fake_live_leader_data():
    buffer = FrameBuffer("leader")
    for frame_id, (data, _) in leader_frames().items():
        buffer.ingest(message(frame_id, data, is_rx=False))
    with pytest.raises(DataUnavailable):
        buffer.capture()


def test_kernel_queue_age_is_preserved_in_monotonic_frame_times():
    buffer = FrameBuffer(
        "leader",
        clock=lambda: 50.0,
        require_kernel_timestamps=True,
        wall_clock=lambda: 1_000.0,
    )
    for frame_id, (data, _) in leader_frames().items():
        buffer.ingest(message(frame_id, data, timestamp=999.96))
    sample = buffer.capture()
    assert all(received == pytest.approx(49.96) for _, received in sample.frame_times)


@pytest.mark.parametrize("timestamp", [0, None, float("nan"), 999.8, 1_000.02])
def test_invalid_or_old_kernel_timestamps_fault(timestamp):
    buffer = FrameBuffer(
        "leader",
        clock=lambda: 50.0,
        require_kernel_timestamps=True,
        wall_clock=lambda: 1_000.0,
    )
    buffer.ingest(message(0x155, bytes(8), timestamp=timestamp))
    with pytest.raises(SafetyFault):
        buffer.capture()


@pytest.mark.parametrize("step", [-1.0, 1.0])
def test_wall_clock_step_faults_even_when_new_frame_timestamp_matches_wall(step):
    now = {"mono": 50.0, "wall": 1_000.0}
    buffer = FrameBuffer(
        "leader",
        clock=lambda: now["mono"],
        require_kernel_timestamps=True,
        wall_clock=lambda: now["wall"],
    )
    buffer.ingest(message(0x155, bytes(8), timestamp=now["wall"]))
    now["mono"] += 0.01
    now["wall"] += 0.01 + step
    buffer.ingest(message(0x156, bytes(8), timestamp=now["wall"]))
    with pytest.raises(SafetyFault, match="wall clock jumped"):
        buffer.capture()


@pytest.mark.parametrize(
    "flags",
    [
        {"is_error_frame": True},
        {"is_error_frame": True, "is_rx": False},
        {"dlc": 7},
        {"is_fd": True},
    ],
)
def test_invalid_wire_conditions_latch_even_after_good_frames(flags):
    buffer = FrameBuffer("leader")
    buffer.ingest(message(0x155, bytes(8), **flags))
    for frame_id, (data, _) in leader_frames().items():
        buffer.ingest(message(frame_id, data))
    with pytest.raises(SafetyFault):
        buffer.capture()


class Status(IntEnum):
    SEND_MESSAGE_SUCCESS = 1
    SEND_MESSAGE_FAILED = 2


class FakeTx:
    CAN_STATUS = Status

    def __init__(self):
        self.calls = []
        self.failure = False
        self.send_bus = SimpleNamespace(send=self.send)

    def send(self, data, timeout=None):
        self.calls.append(timeout)
        if self.failure:
            raise OSError("injected full TX queue")

    def SendCanMessage(self, frame_id, data):
        try:
            self.send_bus.send(data)
            return Status.SEND_MESSAGE_SUCCESS
        except OSError:
            return Status.SEND_MESSAGE_FAILED


def test_transport_turns_logged_error_result_into_exception_and_bounds_timeout():
    tx = FakeTx()
    shim = CheckedSdkTransport(SimpleNamespace(GetCanBus=lambda: tx), timeout=0.03)
    original_message = tx.SendCanMessage
    shim.install()
    assert tx.SendCanMessage(0x159, bytes(8)) == Status.SEND_MESSAGE_SUCCESS
    assert tx.calls == [0.03]
    tx.failure = True
    with pytest.raises(SafetyFault, match="transmit failed"):
        tx.SendCanMessage(0x159, bytes(8))
    shim.restore()
    assert tx.SendCanMessage == original_message
    assert tx.SendCanMessage(0x159, bytes(8)) == Status.SEND_MESSAGE_FAILED


def test_advisory_lock_rejects_same_interface_even_with_different_name(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    first = PortLock(321, "can_follower1")
    second = PortLock(321, "can_renamed")
    first.acquire()
    try:
        with pytest.raises(PiperError, match="already held"):
            second.acquire()
    finally:
        first.release()
    second.acquire()
    second.release()


def test_can_inspection_is_read_only_and_rejects_wrong_bitrate(monkeypatch):
    calls = []
    link = {
        "ifindex": 21,
        "flags": ["UP"],
        "linkinfo": {
            "info_kind": "can",
            "info_data": {"state": "ERROR-ACTIVE", "bittiming": {"bitrate": 1_000_000}},
        },
    }

    def run(argv, **kwargs):
        calls.append(argv)
        return SimpleNamespace(stdout=json.dumps([link]))

    monkeypatch.setattr("subprocess.run", run)
    assert inspect_can_interface("can_follower1") == 21
    assert calls == [["ip", "-json", "-details", "link", "show", "dev", "can_follower1"]]
    link["linkinfo"]["info_data"]["bittiming"]["bitrate"] = 500_000
    with pytest.raises(PiperError, match="1000000"):
        inspect_can_interface("can_follower1")


def test_backend_refuses_leader_writes_and_preserves_safe_gripper_flags():
    log = []
    sdk = SimpleNamespace(
        ModeCtrl=lambda *args: log.append(("mode", args)),
        JointCtrl=lambda *args: log.append(("joints", args)),
        GripperCtrl_V3=lambda *args: log.append(("gripper", args)),
    )
    command = ArmCommand((1, 2, -3, 4, -5, 6), 12.5)
    leader = SdkBackend("can_leader1", "leader")
    leader._sdk, leader._opened = sdk, True
    with pytest.raises(SafetyFault, match="never sends"):
        leader.write(command, 20, 500)
    assert log == []
    follower = SdkBackend("can_follower1", "follower")
    follower._sdk, follower._opened = sdk, True
    follower.write(command, 20, 500)
    assert log == [
        ("mode", (1, 1, 20, 0)),
        ("joints", (1000, 2000, -3000, 4000, -5000, 6000)),
        ("gripper", (12500, 500, 1, 0)),
    ]


def test_backend_does_not_retry_motion_after_latched_transport_error():
    backend = SdkBackend("can_follower1", "follower")
    backend._opened = True
    backend._sdk = SimpleNamespace(EnablePiper=lambda: pytest.fail("must not write"))
    backend._buffer.fail("injected bus fault")
    with pytest.raises(SafetyFault, match="injected bus fault"):
        backend.enable()


def test_official_sdk_codec_and_lifecycle_on_virtual_can(tmp_path, monkeypatch):
    """Real pinned SDK, in-memory CAN only; no physical interface is opened."""
    can = pytest.importorskip("can")
    piper_sdk = pytest.importorskip("piper_sdk")
    from can.interfaces.virtual import VirtualBus
    from piper_sdk.hardware_port import C_STD_CAN

    channel = "piper-v3-sdk-test"

    def virtual_bus(*args, **kwargs):
        return VirtualBus(
            channel=channel,
            receive_own_messages=False,
            can_filters=kwargs.get("can_filters"),
        )

    monkeypatch.setattr(can, "Bus", virtual_bus)
    monkeypatch.setattr(can.interface, "Bus", virtual_bus)
    monkeypatch.setattr(C_STD_CAN, "JudgeCanInfo", lambda self: self.CAN_STATUS.JUDGE_PASS)
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr("lerobot_robot_piper_v3.sdk_backend.inspect_can_interface", lambda _: 76543)
    peer = VirtualBus(channel=channel, receive_own_messages=False)
    backend = SdkBackend("can_v3test", "follower")
    try:
        backend.open()
        for frame_id, (data, _) in follower_frames().items():
            peer.send(can.Message(arbitration_id=frame_id, data=data, is_extended_id=False))
        deadline = time.monotonic() + 1.0
        while True:
            try:
                sample = backend.capture()
                break
            except DataUnavailable:
                assert time.monotonic() < deadline, "Virtual follower did not deliver complete frames"
                time.sleep(0.01)
        assert sample.joints_deg == (-1, 2, -3, 4, -5, 6)
        assert all(sample.enabled)
        backend.write(ArmCommand((1, 2, -3, 4, -5, 6), 12.5), 20, 500)
        written = {}
        for _ in range(5):
            frame = peer.recv(timeout=0.5)
            assert frame is not None
            written[frame.arbitration_id] = bytes(frame.data)
        assert set(written) == {0x151, 0x155, 0x156, 0x157, 0x159}
        assert written[0x151][:4] == bytes([1, 1, 20, 0])
        assert struct.unpack(">ii", written[0x155]) == (1000, 2000)
        assert written[0x159] == struct.pack(">iHBB", 12500, 500, 1, 0)
        backend.close()
        assert peer.recv(timeout=0.05) is None
        with pytest.raises(DataUnavailable):
            backend.capture()
    finally:
        backend.close()
        peer.shutdown()
        # The SDK caches singleton instances. This test's virtual-only instance
        # must not leak into another test with the same synthetic CAN name.
        piper_sdk.C_PiperInterface_V3._instances.pop((piper_sdk.C_PiperInterface_V3, "can_v3test"), None)
