"""Read-only port diagnostics and a finite mock demonstration."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from dataclasses import asdict, replace
from importlib.metadata import version

from .control import FollowerGroup, LeaderGroup
from .mock_backend import MockBackend
from .model import DataUnavailable, Limits


def _positive(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or not 0.1 <= number <= 60:
        raise argparse.ArgumentTypeError("Use a finite value from 0.1 to 60.")
    return number


def check_main() -> int:
    parser = argparse.ArgumentParser(
        description="Read-only PiPER per-frame CAN diagnostics. No enable or movement."
    )
    parser.add_argument("--leader-ports", nargs="+", default=["can_leader1", "can_leader2"])
    parser.add_argument("--follower-ports", nargs="+", default=["can_follower1", "can_follower2"])
    parser.add_argument("--timeout", type=_positive, default=5.0)
    parser.add_argument(
        "--leader-input-mode",
        choices=("continuous", "event_hold"),
        default="continuous",
        help="Use event_hold for master arms that stop sending targets while stationary.",
    )
    parser.add_argument(
        "--observe-seconds",
        type=_positive,
        default=1.0,
        help="Observe each port for this long after its first complete sample (default: 1).",
    )
    parser.add_argument("--mock", action="store_true", help="Use simulated arms; never open hardware.")
    args = parser.parse_args()
    ports = args.leader_ports + args.follower_ports
    if len(ports) != len(set(ports)):
        parser.error("All leader and follower CAN ports must be distinct.")
    if args.mock:
        backend_type = MockBackend
    else:
        from .sdk_backend import SdkBackend

        backend_type = SdkBackend
    result = {
        "backend": "mock" if args.mock else "real",
        "motion_commands": False,
        "plugin_version": version("lerobot_robot_piper_v3"),
        "leader_input_mode": args.leader_input_mode,
        "ports": [],
    }
    sessions = []
    for role, selected in (("leader", args.leader_ports), ("follower", args.follower_ports)):
        for port in selected:
            backend = backend_type(port, role)
            group_type = LeaderGroup if role == "leader" else FollowerGroup
            if role == "leader" and args.leader_input_mode == "event_hold":
                from .event_input import EventLeaderGroup

                group_type = EventLeaderGroup
            group = group_type({"": backend}, limits=replace(Limits(), connect_timeout_s=args.timeout))
            sessions.append(
                {
                    "backend": backend,
                    "group": group,
                    "first_sample_at": None,
                    "entry": {"port": port, "role_stream": role},
                    "done": False,
                }
            )
    try:
        # Open every receive path before waiting for input. The operator may
        # then move the two leaders one at a time; neither needs to keep moving
        # while the other port is being inspected. No controller is armed here.
        for session in sessions:
            try:
                session["backend"].open()
            except Exception as exc:
                session["entry"].update(ok=False, error=str(exc))
                session["done"] = True
        deadline = time.monotonic() + args.timeout
        print(
            f"CAN receive paths opened; waiting up to {args.timeout:g}s for initial input.",
            file=sys.stderr,
            flush=True,
        )
        if args.leader_input_mode == "event_hold":
            print(
                "Move each supported leader slightly, one at a time, to publish its initial target. "
                "No follower motion is commanded. Quiet source liveness remains unknown.",
                file=sys.stderr,
                flush=True,
            )
        while any(not session["done"] for session in sessions):
            for session in sessions:
                if session["done"]:
                    continue
                group, entry = session["group"], session["entry"]
                now = time.monotonic()
                try:
                    # Reuse exactly the runtime's sample validation, without
                    # starting a motion session or claiming the source is live.
                    sample = group._capture_all()[""]
                except DataUnavailable as exc:
                    if now >= deadline:
                        entry.update(
                            ok=False, error=str(exc), input_state="waiting_for_first_complete_sample"
                        )
                        if entry["role_stream"] == "leader":
                            entry["note"] = (
                                "A stationary master may be silent. No complete input event was observed; "
                                "this does not by itself identify a hardware failure."
                            )
                        session["done"] = True
                    continue
                except Exception as exc:
                    entry.update(ok=False, error=str(exc))
                    session["done"] = True
                    continue
                if session["first_sample_at"] is None:
                    session["first_sample_at"] = now
                    print(f"{entry['port']}: first complete sample received.", file=sys.stderr, flush=True)
                entry.update(asdict(sample))
                entry["frame_age_ms"] = {
                    hex(i): round((time.monotonic() - t) * 1000, 2) for i, t in sample.frame_times
                }
                del entry["frame_times"]
                entry["ok"] = True
                if entry["role_stream"] == "leader" and args.leader_input_mode == "event_hold":
                    entry["input_status"] = group.input_status[""]
                    entry["note"] = (
                        "The stored value is the last accepted requested target. "
                        "Silence cannot distinguish a stationary leader from a disconnected source."
                    )
                if entry["role_stream"] == "leader" and not 0 <= sample.gripper_mm <= Limits().gripper_max_mm:
                    entry["note"] = (
                        "Raw gripper requires a measured software scale/offset before teleoperation."
                    )
                if entry["role_stream"] == "follower" and sample.ctrl_mode != 1:
                    entry["note"] = "Feedback is live; follower is not yet in CAN_CTRL."
                if now - session["first_sample_at"] >= args.observe_seconds:
                    session["done"] = True
            time.sleep(0.005)
    except KeyboardInterrupt:
        print("Read-only CAN check interrupted.", file=sys.stderr)
        return 130
    finally:
        for session in reversed(sessions):
            try:
                session["backend"].close()
            except Exception as exc:
                session["entry"].update(ok=False, cleanup_error=str(exc))
    result["ports"] = [session["entry"] for session in sessions]
    failed = any(not entry.get("ok", False) for entry in result["ports"])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if failed else 0


def mock_main() -> int:
    parser = argparse.ArgumentParser(
        description="Finite bimanual simulation. No SDK or CAN connection is opened."
    )
    parser.add_argument("--seconds", type=_positive, default=2.0)
    parser.add_argument("--fps", type=_positive, default=30.0)
    args = parser.parse_args()
    leaders = {side: MockBackend(f"mock_leader_{side}", "leader") for side in ("left", "right")}
    followers = {side: MockBackend(f"mock_follower_{side}", "follower") for side in ("left", "right")}
    teleop = LeaderGroup(leaders)
    robot = FollowerGroup(followers, allow_motion=True)
    count = 0
    try:
        robot.connect()
        teleop.connect()
        start = time.monotonic()
        while time.monotonic() - start < args.seconds:
            tick = time.monotonic()
            phase = 0.5 * math.sin(tick - start)
            for backend in leaders.values():
                backend.sample = replace(
                    backend.sample, joints_deg=(phase, 10.0, -10.0, 0.0, 0.0, 0.0), gripper_mm=20 + phase
                )
            action = teleop.get_action()
            robot.send_action(action)
            robot.get_observation()
            count += 1
            time.sleep(
                max(
                    0.0,
                    min(
                        1.0 / args.fps - (time.monotonic() - tick), args.seconds - (time.monotonic() - start)
                    ),
                )
            )
        print(
            json.dumps(
                {
                    "backend": "mock",
                    "hardware_opened": False,
                    "frames": count,
                    "action_dimensions": len(action),
                    "last_action": action,
                    "last_observation": robot.get_observation(),
                },
                indent=2,
            )
        )
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"Mock run failed: {exc}", file=sys.stderr)
        return 1
    finally:
        try:
            teleop.disconnect()
        finally:
            robot.disconnect()
