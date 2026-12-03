"""Event-driven master input with independent source and follower time domains."""

from dataclasses import replace

import pytest

from lerobot_robot_piper_v3.control import FollowerGroup
from lerobot_robot_piper_v3.event_input import EventLeaderGroup
from lerobot_robot_piper_v3.mock_backend import MockBackend
from lerobot_robot_piper_v3.model import LEADER_IDS, Limits, SafetyFault


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds

    sleep = advance


def event_leaders(*, limits=None):
    clock = Clock()
    backends = {side: MockBackend(f"leader_{side}", "leader", clock=clock) for side in ("left", "right")}
    for backend in backends.values():
        backend.refresh_frames = False
    group = EventLeaderGroup(
        backends, limits=limits or Limits(), clock=clock, sleep=clock.sleep, watchdog=False
    )
    return group, backends, clock


def put(backend, clock, *, ids=LEADER_IDS, joint1=None, gripper=None, timestamp=None):
    stamps = dict(backend.sample.frame_times)
    stamps.update(dict.fromkeys(ids, clock() if timestamp is None else timestamp))
    joints = backend.sample.joints_deg
    if joint1 is not None:
        joints = (joint1, *joints[1:])
    backend.sample = replace(
        backend.sample,
        joints_deg=joints,
        gripper_mm=backend.sample.gripper_mm if gripper is None else gripper,
        frame_times=tuple(stamps.items()),
    )


def connected_followers(clock):
    backends = {side: MockBackend(f"follower_{side}", "follower", clock=clock) for side in ("left", "right")}
    group = FollowerGroup(backends, clock=clock, sleep=clock.sleep, watchdog=False, allow_motion=True)
    group.connect()
    return group, backends


def test_silent_source_holds_last_requested_target_without_refreshing_timestamps():
    group, backends, clock = event_leaders()
    group.connect()
    initial_action = group.get_action()
    original_times = {side: backend.sample.frame_times for side, backend in backends.items()}
    clock.advance(12.0)
    assert group.get_action() == initial_action
    assert len(initial_action) == 14
    for side, sample in group._capture_all().items():
        assert sample.frame_times == original_times[side]
        status = group.input_status[side]
        assert status["state"] == "quiet_or_offline"
        assert status["snapshot_sequence"] == 1
        assert status["last_event_age_s"] == pytest.approx(12.0)
        assert status["last_snapshot_age_s"] == pytest.approx(12.0)
        assert status["frame_ages_s"] == {hex(frame_id): 12.0 for frame_id in LEADER_IDS}
    group.disconnect()
    assert all([call[0] for call in backend.calls] == ["open", "close"] for backend in backends.values())
    with pytest.raises(SafetyFault, match="not connected"):
        group.get_action()


def test_one_leader_updates_while_other_stays_silent_without_cross_arm_skew_failure():
    group, backends, clock = event_leaders()
    group.connect()
    clock.advance(2.0)
    put(backends["left"], clock, joint1=1.0)
    action = group.get_action()
    assert action["left.joint_1.pos"] == 1.0
    assert action["right.joint_1.pos"] == 0.0
    assert group.input_status["left"]["snapshot_sequence"] == 2
    assert group.input_status["right"]["snapshot_sequence"] == 1
    assert group.input_status["right"]["state"] == "quiet_or_offline"
    assert group.get_action() == action
    assert group.input_status["left"]["snapshot_sequence"] == 2
    group.disconnect()


def test_startup_collects_independent_events_sequentially_with_bounded_wait():
    group, backends, clock = event_leaders(limits=replace(Limits(), connect_timeout_s=1.0))
    backends["right"].missing_ids.update(LEADER_IDS)

    def wait(seconds):
        clock.advance(seconds)
        if clock() >= 100.6:
            backends["right"].missing_ids.clear()
            put(backends["right"], clock)

    group.sleep = wait
    group.connect()
    assert 0.6 <= clock() - 100.0 < 1.0
    assert len(group.get_action()) == 14
    assert group.input_status["left"]["state"] == "quiet_or_offline"
    assert group.input_status["right"]["snapshot_sequence"] == 1
    group.disconnect()


def test_missing_initial_frame_never_substitutes_zero_and_times_out():
    group, backends, clock = event_leaders(limits=replace(Limits(), connect_timeout_s=0.06))
    backends["right"].missing_ids.add(0x159)
    with pytest.raises(SafetyFault, match="Initial CAN feedback timeout"):
        group.connect()
    assert 0.06 <= clock() - 100.0 < 0.1
    assert group.input_status["right"]["state"] == "waiting"
    assert group.input_status["right"]["snapshot_sequence"] == 0
    assert all(not backend.opened for backend in backends.values())


@pytest.mark.parametrize("stamp", [0.0, -1.0, float("nan"), float("inf"), 101.0, True])
def test_invalid_initial_timestamps_are_rejected(stamp):
    group, backends, _ = event_leaders()
    backends["left"].sample = replace(
        backends["left"].sample, frame_times=tuple((frame_id, stamp) for frame_id in LEADER_IDS)
    )
    with pytest.raises(SafetyFault, match="invalid receive time"):
        group.connect()
    assert all(not backend.opened for backend in backends.values())


def test_initial_old_or_incoherent_snapshot_cannot_become_a_committed_target():
    group, backends, clock = event_leaders(limits=replace(Limits(), connect_timeout_s=0.05))
    put(backends["left"], clock, timestamp=99.0)
    put(backends["right"], clock, ids=(0x159,), timestamp=99.94)
    with pytest.raises(SafetyFault, match="Initial CAN feedback timeout"):
        group.connect()
    assert all(status["snapshot_sequence"] == 0 for status in group.input_status.values())


def test_partial_burst_holds_previous_pose_until_all_four_frames_advance():
    group, backends, clock = event_leaders()
    group.connect()
    before = group.get_action()
    clock.advance(1.0)
    put(backends["left"], clock, ids=(0x155,), joint1=0.2)
    assert group.get_action() == before
    status = group.input_status["left"]
    assert status["pending_frame_ids"] == ["0x155"]
    assert status["last_snapshot_age_s"] == pytest.approx(1.0)
    clock.advance(0.02)
    put(backends["left"], clock, ids=(0x156, 0x157, 0x159), gripper=20.3)
    action = group.get_action()
    assert action["left.joint_1.pos"] == 0.2
    assert action["left.gripper.pos"] == 20.3
    assert group.input_status["left"]["snapshot_sequence"] == 2
    assert group.input_status["left"]["pending_frame_ids"] == []
    assert group.input_status["left"]["frame_ages_s"]["0x155"] == pytest.approx(0.02)
    group.disconnect()


def test_repeating_one_new_frame_cannot_extend_partial_deadline():
    group, backends, clock = event_leaders()
    group.connect()
    clock.advance(1.0)
    put(backends["left"], clock, ids=(0x155,), joint1=0.1)
    group.get_action()
    clock.advance(0.03)
    put(backends["left"], clock, ids=(0x155,), joint1=0.2)
    group.get_action()
    clock.advance(0.03)
    put(backends["left"], clock, ids=(0x155,), joint1=0.3)
    with pytest.raises(SafetyFault, match="incomplete leader event"):
        group.get_action()
    assert group.input_status["left"]["snapshot_sequence"] == 1
    group.disconnect()


def test_late_full_burst_cannot_hide_previously_observed_partial_timeout():
    group, backends, clock = event_leaders()
    group.connect()
    clock.advance(1.0)
    put(backends["left"], clock, ids=(0x155,), joint1=0.1)
    group.get_action()
    clock.advance(0.06)
    put(backends["left"], clock, joint1=0.2)
    with pytest.raises(SafetyFault, match="partial-update deadline"):
        group.get_action()
    group.disconnect()


def test_gripper_is_included_in_new_burst_coherence_check():
    group, backends, clock = event_leaders()
    group.connect()
    clock.advance(1.0)
    put(backends["left"], clock, joint1=0.1)
    put(backends["left"], clock, ids=(0x159,), timestamp=clock() - 0.06)
    with pytest.raises(SafetyFault, match="burst receive skew"):
        group.get_action()
    group.disconnect()


def test_newly_observed_old_packet_is_not_relabelled_as_fresh():
    group, backends, clock = event_leaders()
    group.connect()
    clock.advance(1.0)
    put(backends["left"], clock, timestamp=100.5)
    with pytest.raises(SafetyFault, match="refusing queued targets"):
        group.get_action()
    group.disconnect()


def test_timestamp_regression_is_checked_against_uncommitted_frames_too():
    group, backends, clock = event_leaders()
    group.connect()
    clock.advance(1.0)
    put(backends["left"], clock, ids=(0x155,), joint1=0.1)
    group.get_action()
    clock.advance(0.01)
    put(backends["left"], clock, ids=(0x155,), timestamp=101.0 - 0.005)
    with pytest.raises(SafetyFault, match="moved backwards"):
        group.get_action()
    group.disconnect()


@pytest.mark.parametrize("field", ["joint", "gripper"])
def test_payload_change_without_new_timestamp_is_rejected(field):
    group, backends, _ = event_leaders()
    group.connect()
    if field == "joint":
        backends["left"].sample = replace(
            backends["left"].sample, joints_deg=(1.0, 10.0, -10.0, 0.0, 0.0, 0.0)
        )
    else:
        backends["left"].sample = replace(backends["left"].sample, gripper_mm=20.1)
    with pytest.raises(SafetyFault, match="payload changed without a new timestamp"):
        group.get_action()
    group.disconnect()


def test_duplicate_ids_are_rejected_without_dict_collapsing(monkeypatch):
    group, backends, _ = event_leaders()
    sample = backends["left"].sample
    duplicate = replace(sample, frame_times=(*sample.frame_times, sample.frame_times[0]))
    monkeypatch.setattr(backends["left"], "capture", lambda: duplicate)
    with pytest.raises(SafetyFault, match="duplicate event receive timestamps"):
        group.connect()


@pytest.mark.parametrize("changes", [{"gripper_mm": float("nan")}, {"gripper_mode": "angle"}])
def test_invalid_decoded_values_do_not_enter_event_cache(changes):
    group, backends, _ = event_leaders()
    backends["left"].sample = replace(backends["left"].sample, **changes)
    with pytest.raises(SafetyFault):
        group.connect()
    assert group.input_status["left"]["snapshot_sequence"] == 0


def test_read_error_during_quiet_faults_and_still_polls_other_backend():
    group, backends, clock = event_leaders()
    group.connect()
    clock.advance(2.0)
    counts = {side: backend.capture_count for side, backend in backends.items()}
    backends["left"].capture_error = ConnectionError("unplugged USB receive socket")
    with pytest.raises(SafetyFault, match="unplugged USB"):
        group.get_action()
    assert all(backend.capture_count == counts[side] + 1 for side, backend in backends.items())
    backends["left"].capture_error = None
    with pytest.raises(SafetyFault, match="unplugged USB"):
        group.get_action()
    group.disconnect()


def test_continual_ticks_hold_quiet_targets_and_reject_large_reappearance_jump():
    leaders, backends, clock = event_leaders()
    leaders.connect()
    followers, follower_backends = connected_followers(clock)
    followers.send_action(leaders.get_action())
    for _ in range(90):
        clock.advance(1 / 30)
        sent = followers.send_action(leaders.get_action())
        assert sent["left.joint_1.pos"] == sent["right.joint_1.pos"] == 0.0
    before = {side: len(backend.commands) for side, backend in follower_backends.items()}
    clock.advance(1 / 30)
    put(backends["left"], clock, joint1=3.0)
    with pytest.raises(SafetyFault, match="target changes too quickly"):
        followers.send_action(leaders.get_action())
    assert {side: len(backend.commands) for side, backend in follower_backends.items()} == before
    assert followers.fault is not None
    followers.disconnect()
    leaders.disconnect()


@pytest.mark.parametrize(
    ("frozen_sides", "accepted_ticks", "message"),
    [(("left",), 1, "receive skew"), (("left", "right"), 7, "stale frame")],
)
def test_quiet_leader_does_not_relax_follower_receive_freshness(frozen_sides, accepted_ticks, message):
    leaders, _, clock = event_leaders()
    leaders.connect()
    followers, backends = connected_followers(clock)
    followers.send_action(leaders.get_action())
    for side in frozen_sides:
        backends[side].refresh_frames = False
    for _ in range(accepted_ticks):
        clock.advance(1 / 30)
        followers.send_action(leaders.get_action())
    clock.advance(1 / 30)
    with pytest.raises(SafetyFault, match=message):
        followers.send_action(leaders.get_action())
    followers.disconnect()
    leaders.disconnect()


def test_quiet_leader_does_not_relax_follower_command_deadline():
    leaders, _, clock = event_leaders()
    leaders.connect()
    followers, _ = connected_followers(clock)
    followers.send_action(leaders.get_action())
    clock.advance(0.3)
    assert len(leaders.get_action()) == 14
    with pytest.raises(SafetyFault, match="Command stream timed out"):
        followers.get_observation()
    followers.disconnect()
    leaders.disconnect()


def test_explicit_pause_resume_still_rechecks_current_follower_alignment():
    leaders, _, clock = event_leaders()
    leaders.connect()
    followers, backends = connected_followers(clock)
    followers.send_action(leaders.get_action())
    followers.pause()
    clock.advance(2.0)
    backends["left"].sample = replace(backends["left"].sample, joints_deg=(8.0, 10.0, -10.0, 0.0, 0.0, 0.0))
    before = {side: len(backend.commands) for side, backend in backends.items()}
    followers.resume()
    with pytest.raises(SafetyFault, match="startup alignment"):
        followers.send_action(leaders.get_action())
    assert {side: len(backend.commands) for side, backend in backends.items()} == before
    followers.disconnect()
    leaders.disconnect()
