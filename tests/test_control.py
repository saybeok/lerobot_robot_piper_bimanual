"""Controller regression tests using injected time and zero hardware I/O.

These checks verify software refusal/latching and lifecycle behavior. They do
not validate robot dynamics, physical stopping distance or collision safety.
"""

import math
import threading
import time
from dataclasses import replace

import pytest

from lerobot_robot_piper_v3.control import FollowerGroup, LeaderGroup
from lerobot_robot_piper_v3.mock_backend import MockBackend
from lerobot_robot_piper_v3.model import AXES, ArmCommand, Limits, PiperError, SafetyFault


class FakeClock:
    def __init__(self, start=100.0):
        self.now = start

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def advance(self, seconds):
        self.now += seconds


def targets(backends):
    action = {}
    for side, backend in backends.items():
        prefix = f"{side}." if side else ""
        for axis, value in zip(AXES, backend.sample.values, strict=True):
            action[f"{prefix}{axis}.pos"] = value
    return action


def followers(*, limits=None, allow_motion=True, allow_mode_transition=False):
    clock = FakeClock()
    backends = {
        side: MockBackend(f"mock_follower_{side}", "follower", clock=clock) for side in ("left", "right")
    }
    group = FollowerGroup(
        backends,
        limits=limits or Limits(),
        allow_motion=allow_motion,
        allow_mode_transition=allow_mode_transition,
        clock=clock,
        sleep=clock.sleep,
        watchdog=False,
    )
    return group, backends, clock


def leaders():
    clock = FakeClock()
    backends = {side: MockBackend(f"mock_leader_{side}", "leader", clock=clock) for side in ("left", "right")}
    group = LeaderGroup(backends, clock=clock, sleep=clock.sleep)
    return group, backends, clock


def mutation_calls(backends):
    return [
        (side, call)
        for side, backend in backends.items()
        for call in backend.calls
        if call[0] not in ("open", "close")
    ]


def test_connect_observation_disconnect_never_mutates_robot():
    group, backends, _ = followers(allow_motion=False)
    group.connect()
    observation = group.get_observation()
    assert len(observation) == 14
    assert observation == targets(backends)
    group.disconnect()
    assert not mutation_calls(backends)
    assert not group.is_connected
    assert all(not backend.opened for backend in backends.values())


def test_leader_is_read_only_and_uses_14_distinct_features():
    group, backends, _ = leaders()
    group.connect()
    backends["right"].sample = replace(backends["right"].sample, joints_deg=(1.0, 12.0, -8.0, 3.0, 2.0, -1.0))
    action = group.get_action()
    assert len(action) == 14
    assert action["left.joint_1.pos"] == 0.0
    assert action["right.joint_1.pos"] == 1.0
    group.disconnect()
    assert not mutation_calls(backends)


def test_motion_requires_explicit_opt_in():
    group, backends, _ = followers(allow_motion=False)
    group.connect()
    with pytest.raises(PiperError):
        group.send_action(targets(backends))
    assert not mutation_calls(backends)
    group.disconnect()


def test_duplicate_ports_are_rejected_before_open():
    clock = FakeClock()
    backends = {
        "left": MockBackend("same_can", "follower", clock=clock),
        "right": MockBackend("same_can", "follower", clock=clock),
    }
    with pytest.raises((ValueError, PiperError)):
        group = FollowerGroup(backends, clock=clock, sleep=clock.sleep, watchdog=False)
        group.connect()
    assert all(not backend.opened for backend in backends.values())


def test_partial_connection_failure_closes_already_open_port():
    group, backends, _ = followers()
    backends["right"].open_error = ConnectionError("injected missing CAN port")
    with pytest.raises((ConnectionError, PiperError)):
        group.connect()
    assert not group.is_connected
    assert not backends["left"].opened
    assert not mutation_calls(backends)


def test_missing_startup_feedback_times_out_and_closes_both_ports():
    group, backends, clock = followers(limits=replace(Limits(), connect_timeout_s=0.1))
    backends["right"].missing_ids.add(0x2A6)
    started = clock()
    with pytest.raises(PiperError):
        group.connect()
    assert clock() - started < 1.0
    assert all(not backend.opened for backend in backends.values())
    assert not mutation_calls(backends)


@pytest.mark.parametrize(
    "overrides",
    [
        {"max_sample_age_s": math.nan},
        {"max_target_rate_deg_s": math.inf},
        {"connect_timeout_s": -1.0},
        {"max_start_joint_error_deg": -1.0},
        {"speed_percent": 101},
        {"joint_min_deg": (0.0,)},
        {"gripper_min_mm": 100.0, "gripper_max_mm": 68.0},
    ],
)
def test_invalid_limits_are_rejected_before_open(overrides):
    with pytest.raises((ValueError, PiperError)):
        group, backends, _ = followers(limits=replace(Limits(), **overrides))
        group.connect()


@pytest.mark.parametrize("bad_value", [math.nan, math.inf, -math.inf, 1000.0])
def test_invalid_right_target_prevents_left_and_right_motion(bad_value):
    group, backends, _ = followers()
    group.connect()
    action = targets(backends)
    action["right.joint_1.pos"] = bad_value
    with pytest.raises((ValueError, SafetyFault)):
        group.send_action(action)
    assert not mutation_calls(backends)
    group.disconnect()


@pytest.mark.parametrize("change", ["missing", "extra"])
def test_action_schema_mismatch_never_sends(change):
    group, backends, _ = followers()
    group.connect()
    action = targets(backends)
    if change == "missing":
        action.pop("right.gripper.pos")
    else:
        action["unexpected.pos"] = 0.0
    with pytest.raises((ValueError, SafetyFault)):
        group.send_action(action)
    assert not mutation_calls(backends)
    group.disconnect()


def test_initial_pose_mismatch_does_not_enable_or_home_either_arm():
    group, backends, _ = followers()
    group.connect()
    action = targets(backends)
    action["right.joint_1.pos"] = 10.0
    with pytest.raises(SafetyFault):
        group.send_action(action)
    assert not mutation_calls(backends)
    group.disconnect()


def test_gripper_width_is_not_abs_normalized_into_a_command():
    group, backends, _ = followers()
    group.connect()
    action = targets(backends)
    action["right.gripper.pos"] = -10.0
    with pytest.raises(SafetyFault):
        group.send_action(action)
    assert not mutation_calls(backends)
    group.disconnect()


def test_send_returns_exactly_the_values_given_to_both_backends():
    group, backends, _ = followers()
    group.connect()
    action = targets(backends)
    sent = group.send_action(action)
    assert sent == action
    for side, backend in backends.items():
        actual = backend.commands[-1]
        expected = tuple(sent[f"{side}.{axis}.pos"] for axis in AXES)
        assert (*actual.joints_deg, actual.gripper_mm) == expected
    group.disconnect()


def test_normal_disconnect_does_not_issue_any_motion_or_torque_command():
    group, backends, _ = followers()
    group.connect()
    group.send_action(targets(backends))
    counts = {side: len(backend.calls) for side, backend in backends.items()}
    group.disconnect()
    for side, backend in backends.items():
        assert backend.calls[counts[side] :] == [("close",)]


def test_teach_mode_without_opt_in_refuses_to_change_modes():
    group, backends, _ = followers(allow_mode_transition=False)
    group.connect()
    backends["right"].sample = replace(backends["right"].sample, ctrl_mode=0x02, teach_status=0x02)
    with pytest.raises(SafetyFault):
        group.send_action(targets(backends))
    assert not mutation_calls(backends)
    group.disconnect()


def test_explicit_teach_exit_uses_standby_then_can_and_checks_feedback():
    group, backends, _ = followers(allow_mode_transition=True)
    group.connect()
    for backend in backends.values():
        backend.sample = replace(backend.sample, ctrl_mode=0x02, teach_status=0x02)
    group.send_action(targets(backends))
    for backend in backends.values():
        modes = [call[1] for call in backend.calls if call[0] == "set_mode"]
        assert modes[:2] == [0x00, 0x01]
        assert backend.sample.ctrl_mode == 0x01
        assert backend.sample.teach_status == 0x02
        assert backend.commands
    group.disconnect()


def test_failed_mode_transition_times_out_without_position_commands():
    limits = replace(Limits(), enable_timeout_s=0.1, connect_timeout_s=0.1)
    group, backends, clock = followers(limits=limits, allow_mode_transition=True)
    group.connect()
    backends["right"].sample = replace(backends["right"].sample, ctrl_mode=0x02, teach_status=0x02)
    backends["right"].mode_succeeds = False
    started = clock()
    with pytest.raises(SafetyFault):
        group.send_action(targets(backends))
    assert clock() - started < 1.0
    assert not any(backend.commands for backend in backends.values())
    group.disconnect()


def test_enable_timeout_does_not_continue_to_send_positions():
    group, backends, clock = followers(limits=replace(Limits(), enable_timeout_s=0.1))
    group.connect()
    backends["right"].enable_succeeds = False
    started = clock()
    with pytest.raises(SafetyFault):
        group.send_action(targets(backends))
    assert clock() - started < 1.0
    assert not any(backend.commands for backend in backends.values())
    group.disconnect()


@pytest.mark.parametrize("missing_id", [0x155, 0x156, 0x157, 0x159])
def test_leader_requires_each_individual_command_frame(missing_id):
    group, backends, _ = leaders()
    group.connect()
    backends["right"].missing_ids.add(missing_id)
    with pytest.raises(PiperError):
        group.get_action()
    group.disconnect()


def test_one_old_joint_frame_cannot_hide_behind_new_other_frames():
    group, backends, clock = leaders()
    group.connect()
    backends["right"].frame_time_overrides[0x156] = clock() - 1.0
    with pytest.raises(PiperError):
        group.get_action()
    group.disconnect()


def test_joint_snapshot_rejects_large_interframe_skew():
    group, backends, clock = leaders()
    group.connect()
    # All frames remain inside the 250 ms age limit, but the joint snapshot
    # combines two poses separated by more than the configured 50 ms skew.
    backends["right"].frame_time_overrides[0x156] = clock() - 0.1
    with pytest.raises(PiperError):
        group.get_action()
    group.disconnect()


@pytest.mark.parametrize("frame_time", [0.0, math.nan, math.inf, 99999.0])
def test_invalid_frame_times_never_qualify_as_fresh(frame_time):
    group, backends, _ = leaders()
    group.connect()
    backends["right"].frame_time_overrides[0x155] = frame_time
    with pytest.raises(PiperError):
        group.get_action()
    group.disconnect()


def test_runtime_follower_fault_latches_both_arms():
    group, backends, clock = followers()
    group.connect()
    action = targets(backends)
    group.send_action(action)
    counts = {side: len(backend.commands) for side, backend in backends.items()}
    backends["right"].sample = replace(backends["right"].sample, error_code=1)
    clock.advance(0.02)
    with pytest.raises(SafetyFault):
        group.send_action(action)
    backends["right"].sample = replace(backends["right"].sample, error_code=0)
    clock.advance(0.02)
    with pytest.raises(SafetyFault):
        group.send_action(action)
    assert counts == {side: len(backend.commands) for side, backend in backends.items()}
    group.disconnect()


def test_enable_loss_after_arming_is_a_common_fault():
    group, backends, clock = followers()
    group.connect()
    action = targets(backends)
    group.send_action(action)
    backends["right"].sample = replace(
        backends["right"].sample, enabled=(True, True, False, True, True, True)
    )
    clock.advance(0.02)
    with pytest.raises(SafetyFault):
        group.send_action(action)
    assert all(len(backend.commands) == 1 for backend in backends.values())
    group.disconnect()


def test_runtime_teach_mode_does_not_trigger_automatic_recovery():
    group, backends, clock = followers(allow_mode_transition=True)
    group.connect()
    action = targets(backends)
    group.send_action(action)
    counts = {side: len(backend.calls) for side, backend in backends.items()}
    backends["right"].sample = replace(backends["right"].sample, ctrl_mode=0x02, teach_status=0x01)
    clock.advance(0.02)
    with pytest.raises(SafetyFault):
        group.send_action(action)
    for side, backend in backends.items():
        assert backend.calls[counts[side] :] == []
    group.disconnect()


def test_right_send_failure_stops_later_updates_to_left():
    group, backends, clock = followers()
    group.connect()
    action = targets(backends)
    group.send_action(action)
    backends["right"].write_error = OSError("injected CAN transmit failure")
    clock.advance(0.02)
    with pytest.raises(SafetyFault):
        group.send_action(action)
    count_after_fault = len(backends["left"].commands)
    backends["right"].write_error = None
    clock.advance(0.02)
    with pytest.raises(SafetyFault):
        group.send_action(action)
    assert len(backends["left"].commands) == count_after_fault
    group.disconnect()


@pytest.mark.parametrize("hz", [30, 60])
def test_target_rate_rejection_uses_elapsed_seconds(hz):
    group, backends, clock = followers()
    group.connect()
    action = targets(backends)
    group.send_action(action)
    clock.advance(1.0 / hz)
    action["right.joint_1.pos"] += group.limits.max_target_rate_deg_s / hz + 0.2
    with pytest.raises(SafetyFault):
        group.send_action(action)
    assert all(len(backend.commands) == 1 for backend in backends.values())
    group.disconnect()


def test_command_deadline_expires_even_while_feedback_is_fresh():
    group, backends, clock = followers()
    group.connect()
    action = targets(backends)
    group.send_action(action)
    clock.advance(1.0)
    # Mock capture refreshes every feedback frame. Only command time expired.
    with pytest.raises(SafetyFault):
        group.send_action(action)
    assert all(len(backend.commands) == 1 for backend in backends.values())
    group.disconnect()


def test_tracking_error_detects_a_follower_that_does_not_move():
    limits = replace(Limits(), max_target_rate_deg_s=1000.0, max_tracking_error_deg=3.0)
    group, backends, clock = followers(limits=limits)
    group.connect()
    backends["right"].follow_commands = False
    action = targets(backends)
    group.send_action(action)
    clock.advance(0.05)
    action["right.joint_1.pos"] = 2.0
    group.send_action(action)
    clock.advance(0.05)
    action["right.joint_1.pos"] = 4.0
    with pytest.raises(SafetyFault):
        group.send_action(action)
    assert len(backends["right"].commands) == 2
    group.disconnect()


def test_mock_has_no_hardware_side_effect_when_disconnected():
    backend = MockBackend("mock", "leader")
    backend.open()
    with pytest.raises(RuntimeError):
        backend.write(ArmCommand((0.0,) * 6, 0.0), 20, 500)
    backend.close()
    assert backend.calls == [("open",), ("close",)]


def test_background_watchdog_detects_a_hung_control_loop():
    backends = {side: MockBackend(f"mock_{side}", "follower") for side in ("left", "right")}
    group = FollowerGroup(
        backends,
        limits=replace(Limits(), command_timeout_s=0.08),
        allow_motion=True,
    )
    try:
        group.connect()
        group.send_action(targets(backends))
        deadline = time.monotonic() + 1.0
        # No further API calls: the monitor must detect this independently.
        while group.fault is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert group.fault is not None
        assert "timed out" in group.fault
        assert all(len(backend.commands) == 1 for backend in backends.values())
        with pytest.raises(SafetyFault):
            group.send_action(targets(backends))
    finally:
        group.disconnect()


def test_disconnect_during_left_write_prevents_a_later_right_write():
    group, backends, clock = followers()
    group.connect()
    action = targets(backends)
    group.send_action(action)
    clock.advance(0.02)
    left_accepted = threading.Event()
    release_left = threading.Event()
    errors = []
    original_write = backends["left"].write

    def blocked_write(command, speed_percent, effort_mnm):
        original_write(command, speed_percent, effort_mnm)
        left_accepted.set()
        if not release_left.wait(timeout=1.0):
            raise TimeoutError("test did not release the mock write")

    def run_send():
        try:
            group.send_action(action)
        except Exception as exc:
            errors.append(exc)

    def run_close():
        try:
            group.disconnect()
        except Exception as exc:
            errors.append(exc)

    backends["left"].write = blocked_write
    sender = threading.Thread(target=run_send)
    closer = threading.Thread(target=run_close)
    try:
        sender.start()
        assert left_accepted.wait(timeout=1.0)
        closer.start()
        deadline = time.monotonic() + 0.5
        while group.is_connected and time.monotonic() < deadline:
            time.sleep(0.001)
        assert not group.is_connected
        release_left.set()
        sender.join(timeout=1.0)
        closer.join(timeout=1.0)
        assert not sender.is_alive()
        assert not closer.is_alive()
        assert len(backends["left"].commands) == 2
        assert len(backends["right"].commands) == 1
        assert len(errors) == 1 and isinstance(errors[0], SafetyFault)
        assert all(not backend.opened for backend in backends.values())
    finally:
        release_left.set()
        if sender.is_alive():
            sender.join(timeout=1.0)
        if closer.is_alive():
            closer.join(timeout=1.0)
        group.disconnect()


def test_explicit_pause_allows_a_save_interval_without_any_robot_write():
    group, backends, clock = followers()
    group.connect()
    action = targets(backends)
    group.send_action(action)
    before = mutation_calls(backends)
    group.pause()
    assert group.is_paused
    clock.advance(10.0)
    assert group.get_observation() == action
    group.pause()
    assert group.fault is None
    assert mutation_calls(backends) == before
    group.resume()
    assert not group.is_paused
    assert mutation_calls(backends) == before
    group.send_action(action)
    # Resume does not rerun mode changes or enable commands on an armed robot.
    for backend in backends.values():
        assert sum(call[0] == "enable" for call in backend.calls) == 1
        assert sum(call[0] == "set_mode" for call in backend.calls) == 1
        assert len(backend.commands) == 2
    group.disconnect()


def test_a_paused_action_is_refused_without_turning_pause_into_a_fault():
    group, backends, _ = followers()
    group.connect()
    action = targets(backends)
    group.send_action(action)
    group.pause()
    before = mutation_calls(backends)
    with pytest.raises(SafetyFault, match="paused"):
        group.send_action(action)
    assert mutation_calls(backends) == before
    assert group.is_paused and group.fault is None
    group.resume()
    group.send_action(action)
    group.disconnect()


def test_pause_before_first_action_does_not_arm_or_reconfigure():
    group, backends, clock = followers()
    group.connect()
    group.pause()
    clock.advance(5.0)
    group.resume()
    assert not mutation_calls(backends)
    assert all(not any(backend.sample.enabled) for backend in backends.values())
    group.send_action(targets(backends))
    assert all(len(backend.commands) == 1 for backend in backends.values())
    group.disconnect()


def test_pausing_an_expired_active_stream_latches_instead_of_resetting_deadline():
    group, backends, clock = followers()
    group.connect()
    group.send_action(targets(backends))
    before = mutation_calls(backends)
    clock.advance(1.0)
    with pytest.raises(SafetyFault, match="timed out"):
        group.pause()
    assert not group.is_paused
    fault = group.fault
    with pytest.raises(SafetyFault):
        group.resume()
    assert group.fault == fault
    assert mutation_calls(backends) == before
    group.disconnect()


def test_repeated_resume_does_not_refresh_an_active_deadline():
    group, backends, clock = followers()
    group.connect()
    group.send_action(targets(backends))
    group.pause()
    clock.advance(10.0)
    group.resume()
    clock.advance(0.2)
    group.resume()
    clock.advance(0.06)
    with pytest.raises(SafetyFault, match="timed out"):
        group.resume()
    assert all(len(backend.commands) == 1 for backend in backends.values())
    group.disconnect()


def test_existing_fault_cannot_be_cleared_by_pause_or_resume():
    group, backends, clock = followers()
    group.connect()
    action = targets(backends)
    group.send_action(action)
    backends["right"].sample = replace(backends["right"].sample, error_code=1)
    clock.advance(0.01)
    with pytest.raises(SafetyFault):
        group.send_action(action)
    fault = group.fault
    backends["right"].sample = replace(backends["right"].sample, error_code=0)
    for transition in (group.pause, group.resume):
        with pytest.raises(SafetyFault):
            transition()
        assert group.fault == fault
    assert all(len(backend.commands) == 1 for backend in backends.values())
    group.disconnect()


def test_first_resumed_action_rechecks_both_startup_alignments():
    group, backends, clock = followers()
    group.connect()
    action = targets(backends)
    group.send_action(action)
    group.pause()
    clock.advance(3.0)
    group.resume()
    before = mutation_calls(backends)
    # Inside the normal 15-degree tracking tolerance, outside the stricter
    # 5-degree startup tolerance that must be reinstated after a pause.
    action["right.joint_1.pos"] = 6.0
    with pytest.raises(SafetyFault, match="startup alignment"):
        group.send_action(action)
    assert mutation_calls(backends) == before
    group.disconnect()


def test_resume_refuses_stale_feedback_without_any_write():
    group, backends, clock = followers()
    group.connect()
    group.send_action(targets(backends))
    group.pause()
    clock.advance(3.0)
    before = mutation_calls(backends)
    backends["right"].frame_time_overrides[0x2A6] = clock() - 1.0
    with pytest.raises(SafetyFault, match="stale"):
        group.resume()
    assert group.is_paused
    assert mutation_calls(backends) == before
    group.disconnect()


@pytest.mark.parametrize("change", ["mode", "motor", "gripper"])
def test_pause_does_not_authorize_automatic_mode_or_enable_recovery(change):
    group, backends, clock = followers(allow_mode_transition=True)
    group.connect()
    group.send_action(targets(backends))
    group.pause()
    clock.advance(2.0)
    before = mutation_calls(backends)
    replacements = {
        "mode": {"ctrl_mode": 0x02, "teach_status": 0x02},
        "motor": {"enabled": (True, False, True, True, True, True)},
        "gripper": {"gripper_enabled": False},
    }
    backends["right"].sample = replace(backends["right"].sample, **replacements[change])
    with pytest.raises(SafetyFault, match="lost"):
        group.resume()
    assert group.fault is not None
    assert mutation_calls(backends) == before
    group.disconnect()


def test_resume_requires_a_new_action_within_the_normal_deadline():
    group, backends, clock = followers()
    group.connect()
    group.send_action(targets(backends))
    group.pause()
    clock.advance(10.0)
    group.resume()
    clock.advance(1.0)
    with pytest.raises(SafetyFault, match="timed out"):
        group.get_observation()
    assert all(len(backend.commands) == 1 for backend in backends.values())
    group.disconnect()


def test_watchdog_skips_paused_command_deadline_but_still_detects_robot_faults():
    backends = {side: MockBackend(f"mock_{side}", "follower") for side in ("left", "right")}
    group = FollowerGroup(
        backends,
        limits=replace(Limits(), command_timeout_s=0.06),
        allow_motion=True,
    )
    try:
        group.connect()
        group.send_action(targets(backends))
        group.pause()
        time.sleep(0.15)
        assert group.is_paused and group.fault is None
        backends["right"].sample = replace(backends["right"].sample, enabled=(False,) * 6)
        deadline = time.monotonic() + 1.0
        while group.fault is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert group.fault is not None
        assert "lost" in group.fault
        assert all(len(backend.commands) == 1 for backend in backends.values())
    finally:
        group.disconnect()


def test_pause_waits_for_the_complete_inflight_pair_then_blocks_updates():
    group, backends, clock = followers()
    group.connect()
    action = targets(backends)
    group.send_action(action)
    clock.advance(0.02)
    left_accepted = threading.Event()
    release_left = threading.Event()
    pause_requested = threading.Event()
    errors = []
    original_write = backends["left"].write

    def blocked_write(command, speed_percent, effort_mnm):
        original_write(command, speed_percent, effort_mnm)
        left_accepted.set()
        if not release_left.wait(timeout=1.0):
            raise TimeoutError("test did not release the mock write")

    def run_send():
        try:
            group.send_action(action)
        except Exception as exc:
            errors.append(exc)

    def run_pause():
        pause_requested.set()
        try:
            group.pause()
        except Exception as exc:
            errors.append(exc)

    backends["left"].write = blocked_write
    sender = threading.Thread(target=run_send)
    pauser = threading.Thread(target=run_pause)
    try:
        sender.start()
        assert left_accepted.wait(timeout=1.0)
        pauser.start()
        assert pause_requested.wait(timeout=1.0)
        assert not group.is_paused
        release_left.set()
        sender.join(timeout=1.0)
        pauser.join(timeout=1.0)
        assert not sender.is_alive() and not pauser.is_alive()
        assert errors == []
        assert group.is_paused and group.fault is None
        assert all(len(backend.commands) == 2 for backend in backends.values())
        with pytest.raises(SafetyFault, match="paused"):
            group.send_action(action)
        assert all(len(backend.commands) == 2 for backend in backends.values())
    finally:
        release_left.set()
        if sender.is_alive():
            sender.join(timeout=1.0)
        if pauser.is_alive():
            pauser.join(timeout=1.0)
        group.disconnect()


def test_disconnect_during_resume_prevents_any_rearming_or_target_write():
    group, backends, _ = followers()
    group.connect()
    group.send_action(targets(backends))
    group.pause()
    before = mutation_calls(backends)
    capture_started = threading.Event()
    release_capture = threading.Event()
    errors = []
    original_capture = backends["left"].capture

    def blocked_capture():
        sample = original_capture()
        capture_started.set()
        if not release_capture.wait(timeout=1.0):
            raise TimeoutError("test did not release mock capture")
        return sample

    def run_resume():
        try:
            group.resume()
        except Exception as exc:
            errors.append(exc)

    def run_close():
        try:
            group.disconnect()
        except Exception as exc:
            errors.append(exc)

    backends["left"].capture = blocked_capture
    resumer = threading.Thread(target=run_resume)
    closer = threading.Thread(target=run_close)
    try:
        resumer.start()
        assert capture_started.wait(timeout=1.0)
        closer.start()
        deadline = time.monotonic() + 0.5
        while group.is_connected and time.monotonic() < deadline:
            time.sleep(0.001)
        assert not group.is_connected
        release_capture.set()
        resumer.join(timeout=1.0)
        closer.join(timeout=1.0)
        assert not resumer.is_alive() and not closer.is_alive()
        assert len(errors) == 1 and isinstance(errors[0], SafetyFault)
        assert mutation_calls(backends) == before
        assert all(not backend.opened for backend in backends.values())
    finally:
        release_capture.set()
        if resumer.is_alive():
            resumer.join(timeout=1.0)
        if closer.is_alive():
            closer.join(timeout=1.0)
        group.disconnect()


def test_slow_active_write_cannot_refresh_an_expired_stream():
    group, backends, clock = followers()
    group.connect()
    action = targets(backends)
    group.send_action(action)
    clock.advance(0.02)
    original_write = backends["left"].write

    def slow_write(command, speed_percent, effort_mnm):
        original_write(command, speed_percent, effort_mnm)
        clock.advance(1.0)

    backends["left"].write = slow_write
    with pytest.raises(SafetyFault, match="timed out"):
        group.send_action(action)
    assert len(backends["left"].commands) == 2
    assert len(backends["right"].commands) == 1
    with pytest.raises(SafetyFault):
        group.pause()
    group.disconnect()
