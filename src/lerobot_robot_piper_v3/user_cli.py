"""Short, profile-based commands for the existing PiPER/LeRobot entry points.

Profiles describe the installation only. They cannot grant motion permission,
change control limits, or change robot roles. All motion still passes through
the existing controller, recording lifecycle and per-run consent options.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

_PORT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,14}\Z")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
_FIELDS = {
    "schema_version",
    "leader_ports",
    "follower_ports",
    "cameras",
    "fps",
    "leader_input_mode",
    "data_dir",
    "output_dir",
}


def default_profile_path() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "piper-v3" / "robot.json"


def default_profile() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "leader_ports": ["can_leader1", "can_leader2"],
        "follower_ports": ["can_follower1", "can_follower2"],
        "cameras": {},
        "fps": 30,
        "leader_input_mode": "event_hold",
        "data_dir": str(Path.home() / "piper_data"),
        "output_dir": str(Path.home() / "piper_outputs"),
    }


def _integer(value: Any, name: str, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name}: use an integer from {low} to {high}.")
    return value


def validate_profile(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or set(raw) != _FIELDS:
        raise ValueError(
            "Invalid profile fields. Run 'piper-v3 configure' to create an installation profile."
        )
    if type(raw["schema_version"]) is not int or raw["schema_version"] != 1:
        raise ValueError("Unsupported profile schema_version.")
    result = dict(raw)
    ports = []
    for key in ("leader_ports", "follower_ports"):
        values = result[key]
        if not isinstance(values, list) or len(values) != 2:
            raise ValueError(f"{key} must contain left and right CAN interface names.")
        if any(not isinstance(v, str) or _PORT.fullmatch(v) is None for v in values):
            raise ValueError(f"{key}: use Linux interface names of at most 15 characters.")
        result[key] = list(values)
        ports.extend(values)
    if len(set(ports)) != 4:
        raise ValueError("All four leader/follower CAN ports must be distinct.")
    _integer(result["fps"], "fps", 5, 120)
    if result["leader_input_mode"] not in ("continuous", "event_hold"):
        raise ValueError("leader_input_mode must be continuous or event_hold.")
    for key in ("data_dir", "output_dir"):
        if not isinstance(result[key], str) or not result[key].strip() or "\x00" in result[key]:
            raise ValueError(f"{key} must be a nonempty filesystem path.")
        path = Path(result[key]).expanduser()
        if not path.is_absolute():
            raise ValueError(f"{key} must be an absolute path (or start with ~/).")
        result[key] = str(path.resolve())
    cameras = result["cameras"]
    if not isinstance(cameras, dict):
        raise ValueError("cameras must be an object; use {} for no camera.")
    result["cameras"] = {}
    for name, camera in cameras.items():
        if not isinstance(name, str) or _NAME.fullmatch(name) is None:
            raise ValueError("Camera names must use letters, digits, underscores or hyphens.")
        if not isinstance(camera, dict) or set(camera) != {"type", "index_or_path", "width", "height", "fps"}:
            raise ValueError(f"Camera {name}: expected type, index_or_path, width, height and fps.")
        if camera["type"] != "opencv":
            raise ValueError(f"Camera {name}: the simple profile supports OpenCV RGB cameras.")
        index = camera["index_or_path"]
        if type(index) is int:
            _integer(index, "camera index", 0, 255)
        elif not isinstance(index, str) or not index.startswith("/dev/") or "\x00" in index:
            raise ValueError(f"Camera {name}: use a camera number or /dev/ device path.")
        for size in ("width", "height"):
            _integer(camera[size], f"Camera {name} {size}", 2, 8192)
            if camera[size] % 2:
                raise ValueError(f"Camera {name} {size} must be even for video encoding.")
        _integer(camera["fps"], f"Camera {name} fps", 5, 120)
        result["cameras"][name] = dict(camera)
    return result


def load_profile(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ValueError(f"Profile not found: {path}\nRun 'piper-v3 configure' first.")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Cannot read profile {path}: {exc}") from exc
    return validate_profile(raw)


def _save_profile(path: Path, profile: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".robot-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(profile, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _prompt(label: str, default: Any) -> str:
    return input(f"{label} [{default}]: ").strip() or str(default)


def configure(args: argparse.Namespace, path: Path) -> int:
    profile = load_profile(path) if path.exists() else default_profile()
    if path.exists() and args.non_interactive and not args.overwrite:
        raise ValueError(f"Profile already exists: {path}. Use --overwrite to replace its settings.")
    for key, option in (("leader_ports", args.leader_ports), ("follower_ports", args.follower_ports)):
        if option is not None:
            profile[key] = option
        elif not args.non_interactive:
            label = "Leader" if key == "leader_ports" else "Follower"
            profile[key] = [
                _prompt(f"{label} {side} CAN", port)
                for side, port in zip(("left", "right"), profile[key], strict=True)
            ]
    if args.leader_input_mode is not None:
        profile["leader_input_mode"] = args.leader_input_mode
    for key in ("fps", "data_dir", "output_dir"):
        given = getattr(args, key)
        if given is not None:
            profile[key] = given
        elif not args.non_interactive:
            profile[key] = _prompt(key, profile[key])
            if key == "fps":
                profile[key] = int(profile[key])
    selected = args.camera
    if selected is None and not args.non_interactive:
        current = profile["cameras"].get("front", {}).get("index_or_path", "none")
        selected = _prompt("Front camera number or /dev/ path; none = no camera", current)
    if selected is not None:
        if selected.lower() == "none":
            profile["cameras"] = {}
        else:
            index = int(selected) if selected.isdecimal() else selected
            previous = profile["cameras"].get("front", {})
            profile["cameras"]["front"] = {
                "type": "opencv",
                "index_or_path": index,
                "width": previous.get("width", 640),
                "height": previous.get("height", 480),
                "fps": profile["fps"],
            }
    for key in ("width", "height"):
        value = getattr(args, key)
        if value is not None:
            if "front" not in profile["cameras"]:
                raise ValueError(f"--{key} needs a front camera. Select one with --camera NUMBER_OR_PATH.")
            profile["cameras"]["front"][key] = value
    profile = validate_profile(profile)
    if args.dry_run:
        print(json.dumps(profile, ensure_ascii=False, indent=2))
        return 0
    _save_profile(path, profile)
    print(f"Saved installation profile: {path}")
    print("No CAN interface, robot role, calibration or motor state was changed.")
    print("Next: piper-v3 check")
    return 0


def _dataset_path(profile: dict[str, Any], name: str) -> Path:
    if _NAME.fullmatch(name) is None:
        raise ValueError(
            "Dataset name: use 1–64 letters, digits, underscores or hyphens; start with a letter/digit."
        )
    base = Path(profile["data_dir"])
    target = (base / name).resolve()
    if target.parent != base:
        raise ValueError("Dataset path escapes data_dir (including a symlink).")
    return target


def _motion_args(profile: dict[str, Any], args: argparse.Namespace, *, cameras: bool) -> list[str]:
    if not args.allow_motion:
        raise ValueError(
            "Motion requires --allow-motion after checking the arms' starting poses and stop method."
        )
    result = [
        "--robot.type=bi_piper_v3_follower",
        f"--robot.left_port={profile['follower_ports'][0]}",
        f"--robot.right_port={profile['follower_ports'][1]}",
        "--robot.allow_motion=true",
        f"--robot.allow_mode_transition={str(args.allow_mode_transition).lower()}",
        "--teleop.type=bi_piper_v3_leader",
        f"--teleop.left_port={profile['leader_ports'][0]}",
        f"--teleop.right_port={profile['leader_ports'][1]}",
        f"--teleop.leader_input_mode={profile['leader_input_mode']}",
        "--teleop.connect_timeout_s=60",
    ]
    if args.mock:
        result.extend(["--robot.backend=mock", "--teleop.backend=mock"])
    if cameras and profile["cameras"]:
        selected = profile["cameras"]
        if args.mock:
            selected = {
                name: {
                    "type": "piper_mock",
                    **{k: v for k, v in camera.items() if k in ("width", "height", "fps")},
                }
                for name, camera in selected.items()
            }
        result.append("--robot.cameras=" + json.dumps(selected, separators=(",", ":")))
    return result


def build_commands(profile: dict[str, Any], args: argparse.Namespace) -> list[list[str]]:
    """Build argv only; no file mutation or hardware access occurs here."""
    profile = validate_profile(profile)
    if args.command == "check":
        command = [
            "piper-v3-check",
            "--leader-ports",
            *profile["leader_ports"],
            "--follower-ports",
            *profile["follower_ports"],
            "--leader-input-mode",
            profile["leader_input_mode"],
            "--timeout",
            str(args.timeout),
        ]
        if args.mock:
            command.append("--mock")
        return [command]
    if args.command == "teleop":
        command = [
            "lerobot-teleoperate",
            *_motion_args(profile, args, cameras=False),
            f"--fps={profile['fps']}",
        ]
        if args.seconds is not None:
            command.append(f"--teleop_time_s={args.seconds}")
        return [command]
    root = _dataset_path(profile, args.name)
    repo_id = f"local/{args.name}"
    if args.command == "record":
        if not args.task.strip():
            raise ValueError("--task must describe the demonstration.")
        return [
            [
                "piper-v3-record",
                *_motion_args(profile, args, cameras=True),
                f"--dataset.repo_id={repo_id}",
                f"--dataset.root={root}",
                f"--dataset.single_task={args.task}",
                f"--dataset.num_episodes={args.episodes}",
                f"--dataset.episode_time_s={args.episode_seconds}",
                f"--dataset.reset_time_s={args.reset_seconds}",
                "--dataset.video=true",
                f"--fps={profile['fps']}",
                f"--resume={str(args.resume).lower()}",
            ]
        ]
    output_base = Path(profile["output_dir"])
    output = (
        Path(args.output).expanduser().resolve()
        if args.output
        else (output_base / f"{args.name}_act").resolve()
    )
    if args.output is None and output.parent != output_base:
        raise ValueError("Training output path escapes output_dir (including a symlink).")
    return [
        [
            "lerobot-train",
            f"--dataset.repo_id={repo_id}",
            f"--dataset.root={root}",
            "--dataset.video_backend=pyav",
            "--policy.type=act",
            f"--policy.device={args.device}",
            "--policy.push_to_hub=false",
            f"--batch_size={args.batch_size}",
            f"--num_workers={args.num_workers}",
            f"--steps={args.steps}",
            "--env_eval_freq=0",
            "--trackio.enable=false",
            f"--output_dir={output}",
        ],
        [
            "piper-v3-prepare-policy",
            f"--policy_path={output / 'checkpoints/last/pretrained_model'}",
            f"--dataset.root={root}",
            f"--dataset.repo_id={repo_id}",
        ],
    ]


def _positive(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("Use a finite positive number.")
    return number


def _nonnegative(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("Use a finite nonnegative number.")
    return number


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Use a positive integer.")
    return number


def _nonnegative_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("Use a nonnegative integer.")
    return number


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--profile", type=Path, default=argparse.SUPPRESS, help="Installation profile JSON path."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Print settings/commands without executing.",
    )


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="PiPER bimanual setup and daily use with one saved installation profile."
    )
    parser.set_defaults(profile=None, dry_run=False)
    _common(parser)
    sub = parser.add_subparsers(dest="command", required=True)
    setup = sub.add_parser(
        "configure", help="Save ports, camera and local data paths once; does not move hardware."
    )
    _common(setup)
    setup.add_argument("--leader-ports", nargs=2, metavar=("LEFT", "RIGHT"))
    setup.add_argument("--follower-ports", nargs=2, metavar=("LEFT", "RIGHT"))
    setup.add_argument("--camera", help="Front camera number, /dev/ path, or none.")
    setup.add_argument("--width", type=int, help="Front camera width (default: existing setting or 640).")
    setup.add_argument("--height", type=int, help="Front camera height (default: existing setting or 480).")
    setup.add_argument("--fps", type=int)
    setup.add_argument("--leader-input-mode", choices=("continuous", "event_hold"))
    setup.add_argument("--data-dir")
    setup.add_argument("--output-dir")
    setup.add_argument("--non-interactive", action="store_true")
    setup.add_argument(
        "--overwrite", action="store_true", help="Replace an existing profile in non-interactive mode."
    )
    check = sub.add_parser(
        "check", help="Read feedback from all four arms without sending movement commands."
    )
    _common(check)
    check.add_argument("--mock", action="store_true")
    check.add_argument("--timeout", type=_positive, default=30.0)
    check.add_argument(
        "--verbose", action="store_true", help="Show the underlying full JSON diagnostic report."
    )
    teleop = sub.add_parser("teleop", help="Teleoperate both pairs using the standard LeRobot command.")
    record = sub.add_parser("record", help="Record both pairs and the saved cameras in one local dataset.")
    for motion in (teleop, record):
        _common(motion)
        motion.add_argument(
            "--allow-motion", action="store_true", help="Explicitly permit this run to enable/move followers."
        )
        motion.add_argument(
            "--allow-mode-transition",
            action="store_true",
            help="Permit the existing guarded STANDBY → CAN_CTRL transition.",
        )
        motion.add_argument("--mock", action="store_true", help="Simulate arms/cameras; never open hardware.")
    teleop.add_argument("--seconds", type=_positive, help="End the teleoperation run after this duration.")
    record.add_argument("--name", required=True, help="New dataset name under the profile data_dir.")
    record.add_argument("--task", required=True)
    record.add_argument("--episodes", type=_positive_int, default=10)
    record.add_argument("--episode-seconds", type=_positive, default=20.0)
    record.add_argument("--reset-seconds", type=_nonnegative, default=10.0)
    record.add_argument(
        "--resume",
        action="store_true",
        help="Add episodes to this existing dataset after compatibility checks.",
    )
    train = sub.add_parser("train", help="Train ACT with LeRobot and prepare the resulting policy contract.")
    _common(train)
    train.add_argument("--name", required=True)
    train.add_argument("--device", choices=("cpu", "cuda"), default="cuda")
    train.add_argument("--steps", type=_positive_int, default=100000)
    train.add_argument("--batch-size", type=_positive_int, default=8)
    train.add_argument(
        "--num-workers",
        type=_nonnegative_int,
        default=4,
        help="DataLoader workers; use 0 for single-process loading.",
    )
    train.add_argument("--output", help="New training output directory (default: output_dir/NAME_act).")
    return parser


def _resolve_command(command: list[str]) -> list[str]:
    executable = Path(sys.executable).parent / command[0]
    if not executable.is_file():
        raise ValueError(
            f"Missing {command[0]} in this Python environment. Install the project with .[cli,training]."
        )
    return [str(executable), *command[1:]]


def _run_check(command: list[str], *, verbose: bool) -> int:
    # Keep the receiver-ready and first-input messages on inherited stderr;
    # only shorten the final JSON report. The read-only checker is unchanged.
    result = subprocess.run(_resolve_command(command), stdout=subprocess.PIPE, text=True, check=False)
    if verbose:
        print(result.stdout, end="")
    else:
        try:
            report = json.loads(result.stdout)
            ports = report["ports"]
            if not isinstance(ports, list) or len(ports) != 4:
                raise ValueError("Expected four port results")
        except (ValueError, KeyError, TypeError):
            print(result.stdout, end="")
            print(
                "The check did not return a complete report. Run with --verbose for details.", file=sys.stderr
            )
            return result.returncode if result.returncode > 0 else 1
        for entry in ports:
            if entry.get("ok"):
                if entry["role_stream"] == "leader":
                    state = entry.get("input_status", {}).get("state")
                    note = (
                        "input received; now quiet (connection liveness unknown)"
                        if state == "quiet_or_offline"
                        else "input received"
                    )
                else:
                    note = "feedback received"
                    if entry.get("ctrl_mode") != 1:
                        note += "; check CAN_CTRL before motion"
                print(f"OK    {entry['port']}: {note}")
            else:
                print(
                    f"FAIL  {entry['port']}: {entry.get('error', entry.get('cleanup_error', 'check failed'))}"
                )
        if result.returncode:
            print(
                "Check power/port mapping; move each supported leader slightly after the receiver-ready message."
            )
        print("No motor enable or motion command was sent.")
    return result.returncode if result.returncode >= 0 else 128 - result.returncode


def _run_commands(commands: list[list[str]]) -> int:
    resolved = [_resolve_command(command) for command in commands]
    if len(resolved) == 1:
        # Replacing this process preserves the underlying command's own signal
        # handling, including save-before-exit behaviour during recording.
        os.execv(resolved[0][0], resolved[0])
        return 0
    for command in resolved:
        result = subprocess.run(command, check=False)
        if result.returncode:
            return result.returncode if result.returncode > 0 else 128 - result.returncode
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = make_parser()
    args = parser.parse_args(argv)
    path = (args.profile or default_profile_path()).expanduser().resolve()
    try:
        if args.command == "configure":
            return configure(args, path)
        profile = load_profile(path)
        if args.command == "check" and not 0.1 <= args.timeout <= 60:
            raise ValueError("--timeout must be between 0.1 and 60 seconds.")
        commands = build_commands(profile, args)
        if args.dry_run:
            for command in commands:
                print(shlex.join(command))
            return 0
        if args.command == "record":
            root = _dataset_path(profile, args.name)
            if root.exists() and not args.resume:
                raise ValueError(f"Dataset already exists: {root}. Choose a new --name or use --resume.")
            if args.resume and not (root / "meta/info.json").is_file():
                raise ValueError(f"No existing dataset to resume: {root}.")
        elif args.command == "train":
            root = _dataset_path(profile, args.name)
            if not (root / "meta/info.json").is_file():
                raise ValueError(f"Dataset not found: {root}. Record this --name first.")
            output = Path(
                next(arg.split("=", 1)[1] for arg in commands[0] if arg.startswith("--output_dir="))
            )
            if output.exists():
                raise ValueError(
                    f"Training output already exists: {output}. Select a new --output directory."
                )
        print(f"Profile: {path}", flush=True)
        if args.command in ("record", "train"):
            print(f"Dataset: {_dataset_path(profile, args.name)}", flush=True)
        if args.command == "check":
            return _run_check(commands[0], verbose=args.verbose)
        return _run_commands(commands)
    except (OSError, ValueError, EOFError) as exc:
        parser.exit(2, f"Error: {exc}\n")
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
