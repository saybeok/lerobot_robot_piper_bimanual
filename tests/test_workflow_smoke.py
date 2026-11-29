"""False-positive prevention for the user-facing software workflow check."""

import json
import subprocess
import sys

import pytest

from lerobot_robot_piper_v3.workflow_smoke import (
    _validate_execution_report,
    _validate_training_checkpoint,
)


@pytest.mark.parametrize(
    ("updates", "message"),
    [
        ({"steps": 2}, "exactly 3 steps"),
        ({"action_dimensions": 7}, "all 14 action channels"),
        ({"hardware_opened": True}, "mock hardware"),
    ],
)
def test_incomplete_or_real_execution_cannot_pass(updates, message):
    result = {"steps": 3, "action_dimensions": 14, "hardware_opened": False, **updates}
    with pytest.raises(RuntimeError, match=message):
        _validate_execution_report(result, "rollout")


def test_execution_validation_remains_active_under_python_optimization():
    result = subprocess.run(
        [
            sys.executable,
            "-O",
            "-c",
            "from lerobot_robot_piper_v3.workflow_smoke import _validate_execution_report; "
            "_validate_execution_report({'steps': 2, 'action_dimensions': 14, "
            "'hardware_opened': False}, 'replay')",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode != 0
    assert "must dispatch exactly 3 steps" in result.stderr


def test_training_resume_cannot_reuse_old_checkpoint(tmp_path):
    checkpoint = tmp_path / "checkpoints" / "000003" / "pretrained_model"
    checkpoint.mkdir(parents=True)
    # The workflow validator checks file presence and saved step, not loading
    # these bytes as a policy. Real weight/processor loading is tested by rollout.
    (checkpoint / "model.safetensors").write_bytes(b"synthetic test fixture")
    state_dir = checkpoint.parent / "training_state"
    state_dir.mkdir()
    state_path = state_dir / "training_step.json"
    state_path.write_text(json.dumps({"step": 3, "grad_accum_steps": 1}))

    with pytest.raises(RuntimeError, match="Expected training step 4, got 3"):
        _validate_training_checkpoint(checkpoint, expected_step=4)

    state_path.write_text(json.dumps({"step": 4, "grad_accum_steps": 1}))
    state = _validate_training_checkpoint(checkpoint, expected_step=4)
    assert state["step"] == 4


def test_training_resume_requires_saved_weights_and_step(tmp_path):
    checkpoint = tmp_path / "pretrained_model"
    checkpoint.mkdir()
    with pytest.raises(RuntimeError, match="did not write model weights"):
        _validate_training_checkpoint(checkpoint, expected_step=4)
    (checkpoint / "model.safetensors").write_bytes(b"synthetic test fixture")
    with pytest.raises(RuntimeError, match="did not write training_step.json"):
        _validate_training_checkpoint(checkpoint, expected_step=4)
