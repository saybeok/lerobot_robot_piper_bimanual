"""Exercise the complete LeRobot workflow with synthetic devices and local files."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path


def _command(name: str) -> list[str]:
    executable = Path(sys.executable).parent / name
    if not executable.is_file():
        raise RuntimeError(f"Missing {name}; install this project with .[cli,training,dev].")
    return [str(executable)]


def _run(name: str, command: list[str], root: Path, *, timeout: int = 180) -> dict:
    log = root / f"{name}.log"
    environment = os.environ.copy()
    environment.update(OMP_NUM_THREADS="2", MKL_NUM_THREADS="2", HF_HUB_OFFLINE="1", HF_DATASETS_OFFLINE="1")
    started = time.monotonic()
    with log.open("w") as stream:
        result = subprocess.run(
            command, stdout=stream, stderr=subprocess.STDOUT, env=environment, timeout=timeout, check=False
        )
    if result.returncode:
        tail = "\n".join(log.read_text(errors="replace").splitlines()[-35:])
        raise RuntimeError(f"{name} failed (exit {result.returncode}). See {log}\n{tail}")
    print(f"{name}: passed", flush=True)
    return {"exit_code": 0, "seconds": round(time.monotonic() - started, 3), "log": log.name}


def _last_json(path: Path) -> dict:
    content = path.read_text(errors="replace")
    decoder = json.JSONDecoder()
    objects = []
    for index, character in enumerate(content):
        if character != "{":
            continue
        try:
            value, end = decoder.raw_decode(content[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and not content[index + end :].strip():
            objects.append(value)
    if not objects:
        raise RuntimeError(f"No final JSON report in {path}")
    return objects[0]


def _require(condition: bool, message: str) -> None:
    # A verification command must also check results under python -O or an
    # inherited PYTHONOPTIMIZE setting, so these are not Python assertions.
    if not condition:
        raise RuntimeError(f"Workflow validation failed: {message}")


def _validate_training_checkpoint(checkpoint: Path, expected_step: int) -> dict:
    _require((checkpoint / "model.safetensors").is_file(), "The trainer did not write model weights")
    state_path = checkpoint.parent / "training_state" / "training_step.json"
    _require(state_path.is_file(), "The trainer did not write training_step.json")
    state = json.loads(state_path.read_text(encoding="utf-8"))
    _require(
        type(state.get("step")) is int and state["step"] == expected_step,
        f"Expected training step {expected_step}, got {state.get('step')!r}",
    )
    _require(state.get("grad_accum_steps") == 1, "Smoke training must use one micro-batch per optimizer step")
    return state


def _validate_execution_report(result: dict, name: str) -> None:
    _require(result.get("steps") == 3, f"{name} must dispatch exactly 3 steps: {result}")
    _require(result.get("action_dimensions") == 14, f"{name} must dispatch all 14 action channels: {result}")
    _require(result.get("hardware_opened") is False, f"{name} must use mock hardware: {result}")


def run_workflow(output_dir: Path) -> dict:
    """Run real dataset/trainer/processor code; all device endpoints are mock."""
    root = output_dir.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=False)
    dataset = root / "dataset"
    training = root / "training"
    robot = [
        "--robot.type=bi_piper_v3_follower",
        "--robot.backend=mock",
        "--robot.left_port=mock_follower1",
        "--robot.right_port=mock_follower2",
        "--robot.allow_motion=true",
    ]
    cameras = '--robot.cameras={"front":{"type":"piper_mock","width":64,"height":64,"fps":10}}'
    data = ["--dataset.repo_id=local/piper_workflow", f"--dataset.root={dataset}"]
    record = [
        *_command("piper-v3-record"),
        *robot,
        cameras,
        "--teleop.type=bi_piper_v3_leader",
        "--teleop.backend=mock",
        "--teleop.leader_input_mode=event_hold",
        "--teleop.left_port=mock_leader1",
        "--teleop.right_port=mock_leader2",
        *data,
        "--dataset.single_task=Synthetic software workflow verification",
        "--dataset.episode_time_s=1",
        "--dataset.reset_time_s=0",
        "--dataset.video=true",
        "--fps=10",
    ]
    report = {
        "hardware_opened": False,
        "data_source": "synthetic",
        "leader_input_mode": "event_hold",
        "checks": {},
    }
    checks = report["checks"]
    checks["record"] = _run("record", [*record, "--dataset.num_episodes=2"], root)
    checks["resume"] = _run("resume", [*record, "--dataset.num_episodes=1", "--resume=true"], root)

    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    restored = LeRobotDataset(repo_id="local/piper_workflow", root=dataset, video_backend="pyav")
    _require(restored.num_episodes == 3, f"Expected 3 episodes, got {restored.num_episodes}")
    _require(len(restored) == 30, f"Expected 30 frames, got {len(restored)}")
    contract = json.loads((dataset / "meta" / "piper_v3_contract.json").read_text(encoding="utf-8"))
    _require(
        contract.get("piper_v3_leader_input_semantics") == "event_target_hold",
        "Recording must preserve event-target input semantics",
    )
    sample = restored[0]
    _require(tuple(sample["action"].shape) == (14,), "Recorded action shape must be (14,)")
    _require(tuple(sample["observation.state"].shape) == (14,), "Recorded state shape must be (14,)")
    _require(
        tuple(sample["observation.images.front"].shape) == (3, 64, 64),
        "Decoded RGB frame shape must be (3, 64, 64)",
    )
    contract = json.loads((dataset / "meta/piper_v3_contract.json").read_text())
    _require(
        contract.get("piper_v3_units") == {"joint_position": "degree", "gripper_position": "mm"},
        "The recorded dataset must declare degree/mm units",
    )
    _require(
        contract.get("piper_v3_schema_version") == 1, "The PiPER dataset contract must use schema version 1"
    )
    _require(
        contract.get("piper_v3_action_semantics") == "absolute_targets", "Actions must be absolute targets"
    )
    _require(bool(list(dataset.rglob("*.mp4"))), "RGB video recording did not produce any MP4 files")
    checks["dataset_reload"] = {
        "episodes": restored.num_episodes,
        "frames": len(restored),
        "action_dimensions": 14,
        "camera_shape": [3, 64, 64],
        "video_decoder": "pyav",
    }
    del restored

    checks["train"] = _run(
        "train",
        [
            *_command("lerobot-train"),
            *data,
            "--dataset.video_backend=pyav",
            "--policy.type=act",
            "--policy.device=cpu",
            "--policy.push_to_hub=false",
            "--policy.pretrained_backbone_weights=null",
            "--policy.dim_model=32",
            "--policy.n_heads=4",
            "--policy.dim_feedforward=64",
            "--policy.n_encoder_layers=1",
            "--policy.n_decoder_layers=1",
            "--policy.use_vae=false",
            "--policy.chunk_size=2",
            "--policy.n_action_steps=1",
            "--batch_size=2",
            "--num_workers=0",
            "--steps=3",
            "--save_freq=3",
            "--log_freq=1",
            "--env_eval_freq=0",
            "--trackio.enable=false",
            f"--output_dir={training}",
        ],
        root,
    )
    checkpoint = training / "checkpoints" / "last" / "pretrained_model"
    first_state = _validate_training_checkpoint(checkpoint, expected_step=3)
    checks["train"]["optimizer_steps"] = first_state["step"]
    checks["train"]["checkpoint"] = str(checkpoint.resolve().relative_to(root))

    checks["train_resume"] = _run(
        "train_resume",
        [
            *_command("lerobot-train"),
            f"--config_path={checkpoint / 'train_config.json'}",
            "--resume=true",
            "--steps=4",
        ],
        root,
    )
    resumed_state = _validate_training_checkpoint(checkpoint, expected_step=4)
    checks["train_resume"].update(
        resumed_from_step=first_state["step"],
        optimizer_steps=resumed_state["step"],
        checkpoint=str(checkpoint.resolve().relative_to(root)),
    )

    from .execution import write_policy_contract

    policy_contract = write_policy_contract(checkpoint, dataset, "local/piper_workflow")
    policy_contract_path = Path(policy_contract["contract_path"])
    _require(policy_contract_path.is_file(), "Policy preparation did not save its checkpoint contract")
    checks["policy_contract"] = {
        "contract_file": str(policy_contract_path.resolve().relative_to(root)),
        "dataset_repo_id": "local/piper_workflow",
        "optimizer_steps": resumed_state["step"],
    }
    print("policy_contract: passed", flush=True)

    common = [*robot, *data, "--fps=10", "--max_steps=3", "--max_duration_s=10"]
    checks["replay"] = _run("replay", [*_command("piper-v3-replay"), *common, "--dataset.episode=0"], root)
    checks["rollout"] = _run(
        "rollout",
        [
            *_command("piper-v3-rollout"),
            *common,
            cameras,
            f"--policy_path={checkpoint}",
            "--device=cpu",
            "--task=Synthetic software workflow verification",
        ],
        root,
    )
    for name in ("replay", "rollout"):
        result = _last_json(root / f"{name}.log")
        _validate_execution_report(result, name)
        checks[name]["result"] = result
    report["status"] = "passed"
    (root / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="New local output directory")
    args = parser.parse_args()
    print(json.dumps(run_workflow(args.output_dir), indent=2))


if __name__ == "__main__":
    main()
