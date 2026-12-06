#!/usr/bin/env python3
"""Verify the delivered configs through unmodified LeRobot console commands.

All CAN endpoints and RGB images are synthetic. The dataset, video encoder,
reader, ACT optimizer, and checkpoint writer are the actual LeRobot components.
This development check is not a user-facing command wrapper.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _run(name: str, executable: str, arguments: list[str], output: Path) -> dict:
    command = [str(Path(sys.executable).parent / executable), *arguments]
    environment = os.environ.copy()
    environment.update(OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", HF_HUB_OFFLINE="1")
    started = time.monotonic()
    log = output / f"{name}.log"
    with log.open("w", encoding="utf-8") as stream:
        result = subprocess.run(
            command,
            cwd=REPOSITORY,
            stdout=stream,
            stderr=subprocess.STDOUT,
            env=environment,
            timeout=180,
            check=False,
        )
    _require(
        result.returncode == 0,
        f"{name} exited with {result.returncode}: {log}\n"
        + "\n".join(log.read_text(errors="replace").splitlines()[-40:]),
    )
    print(f"{executable} ({name}): passed", flush=True)
    return {"command": executable, "exit_code": 0, "seconds": round(time.monotonic() - started, 3)}


def _mock_config(name: str, output: Path) -> tuple[Path, dict]:
    config = json.loads((REPOSITORY / "configs" / name).read_text(encoding="utf-8"))
    for key in ("robot", "teleop"):
        if key not in config:
            continue
        config[key]["backend"] = "mock"
        # Distinct mock endpoints keep the real 2 + 2 role/side schema intact.
        config[key]["left_port"] = f"mock_{key}_left"
        config[key]["right_port"] = f"mock_{key}_right"
    if "robot" in config and "cameras" in config["robot"]:
        config["robot"]["cameras"] = {"front": {"type": "piper_mock", "width": 64, "height": 64, "fps": 10}}
    path = output / name
    return path, config


def _sent_commands(log: Path) -> int:
    """Require the native control loop to have actually reached its send section."""
    match = re.search(r"^\s+send\s+mean[^\n]*?([0-9]+) calls\s*$", log.read_text(), re.MULTILINE)
    _require(match is not None, f"No native command dispatches were reported in {log}")
    count = int(match.group(1))
    _require(count > 0, f"The native loop never dispatched a command: {log}")
    return count


def run(output: Path) -> dict:
    output = output.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=False)
    dataset_root = output / "dataset"
    train_root = output / "training"
    report: dict = {"hardware_opened": False, "data_source": "synthetic", "checks": {}}
    checks = report["checks"]

    teleop_path, teleop = _mock_config("teleop.json", output)
    teleop.update(fps=10, teleop_time_s=0.5)
    teleop_path.write_text(json.dumps(teleop, indent=2) + "\n", encoding="utf-8")
    checks["teleoperate"] = _run(
        "teleoperate",
        "lerobot-teleoperate",
        [f"--config_path={teleop_path}", "--robot.allow_motion=true"],
        output,
    )

    record_path, record = _mock_config("record.json", output)
    record["dataset"].update(
        root=str(dataset_root),
        repo_id="local/piper_native_workflow",
        fps=10,
        num_episodes=2,
        episode_time_s=0.5,
        reset_time_s=0.3,
        single_task="Synthetic bimanual native LeRobot workflow",
    )
    record_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    record_arguments = [f"--config_path={record_path}", "--robot.allow_motion=true"]
    checks["record_two_episodes"] = _run("record", "lerobot-record", record_arguments, output)
    checks["record_resume"] = _run(
        "record_resume",
        "lerobot-record",
        [*record_arguments, "--resume=true", "--dataset.num_episodes=1"],
        output,
    )

    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    dataset = LeRobotDataset(repo_id="local/piper_native_workflow", root=dataset_root, video_backend="pyav")
    _require(dataset.num_episodes == 3, "Native recording/resume did not preserve all three episodes")
    _require(len(dataset) >= 6, "Native recording produced too few frames to exercise both arms")
    first = dataset[0]
    _require(tuple(first["action"].shape) == (14,), "Action must contain both arms in one 14D frame")
    _require(tuple(first["observation.state"].shape) == (14,), "Observation must contain both arms")
    _require(tuple(first["observation.images.front"].shape) == (3, 64, 64), "RGB decoding failed")
    _require(bool(list(dataset_root.rglob("*.mp4"))), "Native recording did not create video")
    names = dataset.features["action"]["names"]
    _require(sum(name.startswith("left.") for name in names) == 7, "Left arm must have seven axes")
    _require(sum(name.startswith("right.") for name in names) == 7, "Right arm must have seven axes")
    checks["dataset_reload"] = {
        "episodes": dataset.num_episodes,
        "frames": len(dataset),
        "action_dimensions": 14,
        "camera_shape": [3, 64, 64],
        "video_backend": "pyav",
    }
    del dataset

    train_path, train = _mock_config("train_act.json", output)
    train["dataset"].update(repo_id="local/piper_native_workflow", root=str(dataset_root))
    train.update(output_dir=str(train_root), steps=1, batch_size=2, num_workers=0, save_freq=1, log_freq=1)
    # A small ACT configuration makes an actual CPU optimizer step practical in CI.
    train["policy"].update(
        pretrained_backbone_weights=None,
        dim_model=32,
        n_heads=4,
        dim_feedforward=64,
        n_encoder_layers=1,
        n_decoder_layers=1,
        use_vae=False,
        chunk_size=2,
        n_action_steps=1,
    )
    train_path.write_text(json.dumps(train, indent=2) + "\n", encoding="utf-8")
    checks["train"] = _run("train", "lerobot-train", [f"--config_path={train_path}"], output)
    checkpoint = train_root / "checkpoints" / "last" / "pretrained_model"
    _require((checkpoint / "model.safetensors").is_file(), "Native training did not save model weights")
    state = json.loads((checkpoint.parent / "training_state" / "training_step.json").read_text())
    _require(state["step"] == 1, "Native ACT training did not complete one optimizer step")
    checks["train"]["optimizer_steps"] = state["step"]

    replay_path, replay = _mock_config("replay.json", output)
    replay["dataset"].update(repo_id="local/piper_native_workflow", root=str(dataset_root), fps=10)
    replay_path.write_text(json.dumps(replay, indent=2) + "\n", encoding="utf-8")
    checks["replay"] = _run(
        "replay", "lerobot-replay", [f"--config_path={replay_path}", "--robot.allow_motion=true"], output
    )
    checks["replay"]["send_calls"] = _sent_commands(output / "replay.log")

    rollout_path, rollout = _mock_config("rollout.json", output)
    rollout["policy"]["path"] = str(checkpoint)
    rollout.update(fps=10, duration=0.5)
    rollout_path.write_text(json.dumps(rollout, indent=2) + "\n", encoding="utf-8")
    checks["rollout"] = _run(
        "rollout", "lerobot-rollout", [f"--config_path={rollout_path}", "--robot.allow_motion=true"], output
    )
    checks["rollout"]["send_calls"] = _sent_commands(output / "rollout.log")
    _require(
        "Skipping return-to-initial-position: disabled by config" in (output / "rollout.log").read_text(),
        "Native rollout must not start an automatic return motion on exit",
    )
    checks["rollout"]["return_to_initial_position"] = False
    report["status"] = "passed"
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="New temporary test output directory")
    arguments = parser.parse_args()
    print(json.dumps(run(arguments.output_dir), indent=2))


if __name__ == "__main__":
    main()
