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
from .model import Limits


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
        "ports": [],
    }
    failed = False
    for role, selected in (("leader", args.leader_ports), ("follower", args.follower_ports)):
        for port in selected:
            backend = backend_type(port, role)
            group_type = LeaderGroup if role == "leader" else FollowerGroup
            group = group_type({"": backend}, limits=replace(Limits(), connect_timeout_s=args.timeout))
            entry = {"port": port, "role_stream": role}
            try:
                group.connect()
                sample = backend.capture()
                entry.update(asdict(sample))
                entry["frame_age_ms"] = {
                    hex(i): round((time.monotonic() - t) * 1000, 2) for i, t in sample.frame_times
                }
                del entry["frame_times"]
                entry["ok"] = True
                if role == "leader" and not 0 <= sample.gripper_mm <= Limits().gripper_max_mm:
                    entry["note"] = (
                        "Raw gripper requires a measured software scale/offset before teleoperation."
                    )
                if role == "follower" and sample.ctrl_mode != 1:
                    entry["note"] = "Feedback is live; follower is not yet in CAN_CTRL."
            except Exception as exc:
                failed = True
                entry.update(ok=False, error=str(exc))
            finally:
                try:
                    group.disconnect()
                except Exception as exc:
                    failed = True
                    entry["cleanup_error"] = str(exc)
            result["ports"].append(entry)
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
