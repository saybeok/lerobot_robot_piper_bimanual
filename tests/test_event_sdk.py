"""Event input against the real pinned SDK on in-memory CAN, not robot hardware."""

from __future__ import annotations

import struct
import time

import pytest

from lerobot_robot_piper_v3.event_input import EventLeaderGroup
from lerobot_robot_piper_v3.model import LEADER_IDS, DataUnavailable, SafetyFault
from lerobot_robot_piper_v3.sdk_backend import SdkBackend

INITIAL = (-1.0, 2.0, -3.0, 4.0, -5.0, 6.0, 20.0)
UPDATED = (-2.0, 3.0, -4.0, 5.0, -6.0, 7.0, 21.0)


def _publish(peer, values, ids=LEADER_IDS):
    import can

    raw = [round(value * 1000) for value in values]
    frames = {
        0x155: struct.pack(">ii", *raw[:2]),
        0x156: struct.pack(">ii", *raw[2:4]),
        0x157: struct.pack(">ii", *raw[4:6]),
        0x159: struct.pack(">iHBB", raw[6], 1000, 1, 0),
    }
    for frame_id in ids:
        peer.send(can.Message(arbitration_id=frame_id, data=frames[frame_id], is_extended_id=False))


def _wait_for_wire(backend, predicate):
    deadline = time.monotonic() + 1.0
    while True:
        try:
            sample = backend.capture()
            if predicate(sample):
                return sample
        except DataUnavailable:
            pass
        assert time.monotonic() < deadline, "Virtual CAN frames were not received"
        time.sleep(0.001)


@pytest.fixture
def event_sdk(tmp_path, monkeypatch):
    """Keep SDK codecs, workers and FrameBuffer real; replace only CAN transport."""
    can = pytest.importorskip("can")
    piper_sdk = pytest.importorskip("piper_sdk")
    from can.interfaces.virtual import VirtualBus
    from piper_sdk.hardware_port import C_STD_CAN

    channel, port = "piper-event-sdk-test", "can_eventtest"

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
    monkeypatch.setattr("lerobot_robot_piper_v3.sdk_backend.inspect_can_interface", lambda _: 76544)
    peer = VirtualBus(channel=channel, receive_own_messages=False)
    backend = SdkBackend(port, "leader")
    group = EventLeaderGroup({"": backend})
    real_open = backend.open

    def open_then_publish():
        real_open()
        _publish(peer, INITIAL)

    monkeypatch.setattr(backend, "open", open_then_publish)
    try:
        group.connect()
        # ConnectPort(piper_init=False), reads and teardown must not send
        # enable/role/reset commands, or replay the incoming leader frames.
        assert peer.recv(timeout=0.01) is None
        yield group, backend, peer
    finally:
        try:
            group.disconnect()
            assert peer.recv(timeout=0.01) is None
        finally:
            peer.shutdown()
            piper_sdk.C_PiperInterface_V3._instances.pop((piper_sdk.C_PiperInterface_V3, port), None)


def test_actual_sdk_event_cache_preserves_age_and_commits_only_complete_bursts(event_sdk):
    group, backend, peer = event_sdk
    first_wire = backend.capture()
    first_action = group.get_action()
    assert tuple(first_action.values()) == INITIAL
    assert group.input_status[""]["snapshot_sequence"] == 1

    time.sleep(group.limits.max_sample_age_s + 0.03)
    assert group.get_action() == first_action
    held = group._capture_all()[""]
    assert held.frame_times == first_wire.frame_times == backend.capture().frame_times
    status = group.input_status[""]
    assert status["state"] == "quiet_or_offline"
    assert status["snapshot_sequence"] == 1
    assert min(status["frame_ages_s"].values()) > group.limits.max_sample_age_s
    assert group.fault is None

    _publish(peer, UPDATED, ids=(0x155,))
    partial = _wait_for_wire(backend, lambda sample: sample.joints_deg[:2] == UPDATED[:2])
    assert partial.joints_deg[2:] == INITIAL[2:6]
    assert group.get_action() == first_action
    assert group._capture_all()[""].frame_times == first_wire.frame_times
    assert group.input_status[""]["pending_frame_ids"] == ["0x155"]

    _publish(peer, UPDATED, ids=(0x156, 0x157, 0x159))
    full = _wait_for_wire(backend, lambda sample: sample.values == UPDATED)
    assert tuple(group.get_action().values()) == UPDATED
    assert group._capture_all()[""].frame_times == full.frame_times
    assert group.input_status[""]["snapshot_sequence"] == 2
    assert group.input_status[""]["pending_frame_ids"] == []
    assert tuple(group.get_action().values()) == UPDATED
    assert group.input_status[""]["snapshot_sequence"] == 2


def test_actual_sdk_observed_bus_error_is_not_hidden_by_committed_event(event_sdk):
    import can

    group, _, peer = event_sdk
    peer.send(can.Message(arbitration_id=0x155, data=bytes(8), is_extended_id=False, is_error_frame=True))
    deadline = time.monotonic() + 1.0
    while True:
        try:
            group.get_action()
        except SafetyFault:
            break
        assert time.monotonic() < deadline, "A received CAN error was hidden by the target cache"
        time.sleep(0.001)
    assert group.fault is not None
    with pytest.raises(SafetyFault):
        group.get_action()
