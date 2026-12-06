"""The short CLI preserves per-run consent, profile identity and argv boundaries."""

import json
import shlex
import subprocess
from pathlib import Path

import pytest

from lerobot_robot_piper_v3 import user_cli


@pytest.fixture
def profile_file(tmp_path):
    profile = user_cli.default_profile()
    profile["data_dir"] = str(tmp_path / "datasets")
    profile["output_dir"] = str(tmp_path / "models")
    path = tmp_path / "robot.json"
    path.write_text(json.dumps(profile))
    return path


def _args(command):
    return user_cli.make_parser().parse_args(command)


def test_configure_round_trip_is_installation_only(tmp_path, capsys):
    path = tmp_path / "config" / "robot.json"
    assert (
        user_cli.main(
            [
                "configure",
                "--profile",
                str(path),
                "--non-interactive",
                "--camera",
                "0",
                "--leader-ports",
                "left_input",
                "right_input",
                "--follower-ports",
                "left_output",
                "right_output",
                "--data-dir",
                str(tmp_path / "data"),
            ]
        )
        == 0
    )
    profile = user_cli.load_profile(path)
    assert profile["leader_ports"] == ["left_input", "right_input"]
    assert profile["follower_ports"] == ["left_output", "right_output"]
    assert profile["cameras"]["front"] == {
        "type": "opencv",
        "index_or_path": 0,
        "width": 640,
        "height": 480,
        "fps": 30,
    }
    assert profile["leader_input_mode"] == "event_hold"
    assert "allow_motion" not in profile
    assert "allow_mode_transition" not in profile
    assert not (tmp_path / "data").exists()
    assert "No CAN interface" in capsys.readouterr().out


def test_configure_dry_run_does_not_create_file(tmp_path, capsys):
    path = tmp_path / "not-created" / "robot.json"
    assert user_cli.main(["configure", "--profile", str(path), "--non-interactive", "--dry-run"]) == 0
    assert not path.parent.exists()
    assert json.loads(capsys.readouterr().out)["cameras"] == {}


def test_interactive_configure_keeps_input_mode_out_of_prompts(tmp_path, monkeypatch):
    prompts = []

    def enter(prompt):
        prompts.append(prompt)
        return ""

    monkeypatch.setattr("builtins.input", enter)
    path = tmp_path / "robot.json"
    assert user_cli.main(["configure", "--profile", str(path)]) == 0
    assert not any("leader_input_mode" in prompt for prompt in prompts)
    assert len(prompts) == 8  # Four ports, FPS, two local paths, camera.
    assert user_cli.load_profile(path)["leader_input_mode"] == "event_hold"
    assert user_cli.main(["configure", "--profile", str(path), "--leader-input-mode", "continuous"]) == 0
    assert user_cli.load_profile(path)["leader_input_mode"] == "continuous"


def test_dimensions_without_camera_option_update_existing_front(profile_file):
    args = ["configure", "--profile", str(profile_file), "--non-interactive", "--overwrite"]
    assert user_cli.main([*args, "--camera", "0"]) == 0
    assert user_cli.main([*args, "--width", "1280"]) == 0
    camera = user_cli.load_profile(profile_file)["cameras"]["front"]
    assert camera["index_or_path"] == 0
    assert camera["width"] == 1280
    assert camera["height"] == 480


@pytest.mark.parametrize("dimension", ["width", "height"])
def test_dimensions_without_front_camera_are_rejected(profile_file, dimension, capsys):
    before = profile_file.read_bytes()
    with pytest.raises(SystemExit, match="2"):
        user_cli.main(
            [
                "configure",
                "--profile",
                str(profile_file),
                "--non-interactive",
                "--overwrite",
                f"--{dimension}",
                "640",
            ]
        )
    assert profile_file.read_bytes() == before
    assert "needs a front camera" in capsys.readouterr().err


def test_configure_cannot_silently_overwrite_existing_profile(profile_file, capsys):
    before = profile_file.read_bytes()
    with pytest.raises(SystemExit, match="2"):
        user_cli.main(["configure", "--profile", str(profile_file), "--non-interactive", "--camera", "0"])
    assert profile_file.read_bytes() == before
    assert "--overwrite" in capsys.readouterr().err
    assert (
        user_cli.main(
            [
                "configure",
                "--profile",
                str(profile_file),
                "--non-interactive",
                "--overwrite",
                "--camera",
                "0",
            ]
        )
        == 0
    )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.update(follower_ports=p["leader_ports"]),
        lambda p: p.update(leader_ports=["can/unsafe", "can_leader2"]),
        lambda p: p.update(fps=float("nan")),
        lambda p: p.update(fps=True),
        lambda p: p.update(fps=1),
        lambda p: p.update(leader_input_mode="silently_ignore_errors"),
        lambda p: p.update(allow_motion=True),
        lambda p: p.update(data_dir="relative/path"),
    ],
)
def test_invalid_profile_rejected_before_execution(mutate):
    profile = user_cli.default_profile()
    mutate(profile)
    with pytest.raises(ValueError):
        user_cli.validate_profile(profile)


def test_missing_profile_provides_configure_instruction(tmp_path, capsys):
    with pytest.raises(SystemExit, match="2"):
        user_cli.main(["check", "--profile", str(tmp_path / "missing.json"), "--dry-run"])
    assert "piper-v3 configure" in capsys.readouterr().err


@pytest.mark.parametrize("command", [["teleop"], ["record", "--name", "demo01", "--task", "move object"]])
def test_per_run_motion_consent_required(profile_file, command, capsys):
    with pytest.raises(SystemExit, match="2"):
        user_cli.main([*command, "--profile", str(profile_file), "--dry-run"])
    assert "--allow-motion" in capsys.readouterr().err


def test_profile_option_before_or_after_subcommand_is_equivalent(profile_file, capsys):
    user_cli.main(["--profile", str(profile_file), "check", "--dry-run"])
    first = capsys.readouterr().out
    user_cli.main(["check", "--profile", str(profile_file), "--dry-run"])
    assert capsys.readouterr().out == first


def test_short_teleop_forwards_bimanual_and_guarded_options():
    args = _args(["teleop", "--allow-motion", "--allow-mode-transition", "--mock", "--seconds", "0.25"])
    commands = user_cli.build_commands(user_cli.default_profile(), args)
    assert len(commands) == 1
    command = commands[0]
    assert command[0] == "lerobot-teleoperate"
    assert "--robot.type=bi_piper_v3_follower" in command
    assert "--teleop.type=bi_piper_v3_leader" in command
    assert "--robot.allow_motion=true" in command
    assert "--robot.allow_mode_transition=true" in command
    assert "--teleop.leader_input_mode=event_hold" in command
    assert "--robot.backend=mock" in command
    assert "--teleop.backend=mock" in command
    assert "--teleop_time_s=0.25" in command
    assert not any("limit" in arg or "timeout_s=0" in arg for arg in command)


def test_short_record_preserves_task_as_single_argument_and_uses_record_lifecycle(tmp_path):
    profile = user_cli.default_profile()
    profile["data_dir"] = str(tmp_path / "data with spaces")
    task = "양손으로 물체 옮기기; $(not-a-shell-command) 'quoted'"
    args = _args(
        ["record", "--name", "demo01", "--task", task, "--episodes", "3", "--resume", "--allow-motion"]
    )
    command = user_cli.build_commands(profile, args)[0]
    assert command[0] == "piper-v3-record"
    assert f"--dataset.single_task={task}" in command
    assert f"--dataset.root={tmp_path / 'data with spaces' / 'demo01'}" in command
    assert "--dataset.repo_id=local/demo01" in command
    assert "--dataset.num_episodes=3" in command
    assert "--resume=true" in command
    assert "--robot.allow_mode_transition=false" in command
    assert shlex.split(shlex.join(command)) == command


def test_mock_record_never_selects_live_camera():
    profile = user_cli.default_profile()
    profile["cameras"] = {
        "front": {
            "type": "opencv",
            "index_or_path": "/dev/video0",
            "width": 64,
            "height": 64,
            "fps": 30,
        }
    }
    args = _args(["record", "--name", "test", "--task", "mock", "--mock", "--allow-motion"])
    command = user_cli.build_commands(profile, args)[0]
    camera_arg = next(arg for arg in command if arg.startswith("--robot.cameras="))
    assert json.loads(camera_arg.split("=", 1)[1]) == {
        "front": {"type": "piper_mock", "width": 64, "height": 64, "fps": 30},
    }
    assert "/dev/video0" not in " ".join(command)


@pytest.mark.parametrize("name", ["../escape", "/absolute", "two words", "x;touch-file", ".hidden", "a" * 65])
def test_dataset_names_cannot_escape_profile_directory(name):
    args = _args(["record", "--name", name, "--task", "test", "--allow-motion"])
    with pytest.raises(ValueError, match="Dataset name"):
        user_cli.build_commands(user_cli.default_profile(), args)


def test_dataset_symlink_cannot_escape_profile_directory(tmp_path):
    data, elsewhere = tmp_path / "data", tmp_path / "elsewhere"
    data.mkdir()
    elsewhere.mkdir()
    (data / "demo01").symlink_to(elsewhere, target_is_directory=True)
    profile = user_cli.default_profile()
    profile["data_dir"] = str(data)
    with pytest.raises(ValueError, match="escapes"):
        user_cli.build_commands(
            profile, _args(["record", "--name", "demo01", "--task", "test", "--allow-motion"])
        )


def test_training_commands_share_dataset_identity_and_prepare_policy(tmp_path):
    profile = user_cli.default_profile()
    profile.update(data_dir=str(tmp_path / "data"), output_dir=str(tmp_path / "models"))
    train, prepare = user_cli.build_commands(
        profile, _args(["train", "--name", "demo01", "--device", "cpu", "--steps", "2"])
    )
    assert train[0] == "lerobot-train"
    assert "--policy.device=cpu" in train
    assert "--steps=2" in train
    assert "--num_workers=4" in train
    assert "--policy.push_to_hub=false" in train
    assert prepare[0] == "piper-v3-prepare-policy"
    assert f"--policy_path={tmp_path / 'models/demo01_act/checkpoints/last/pretrained_model'}" in prepare
    assert "--dataset.repo_id=local/demo01" in train and "--dataset.repo_id=local/demo01" in prepare


def test_training_supports_single_process_data_loading():
    args = _args(["train", "--name", "demo01", "--num-workers", "0"])
    train, _ = user_cli.build_commands(user_cli.default_profile(), args)
    assert "--num_workers=0" in train


def test_negative_training_workers_are_rejected():
    with pytest.raises(SystemExit):
        _args(["train", "--name", "demo01", "--num-workers", "-1"])


def test_train_does_not_prepare_policy_after_failed_training(monkeypatch, tmp_path):
    interpreter = tmp_path / "python"
    monkeypatch.setattr(user_cli.sys, "executable", str(interpreter))
    for name in ("lerobot-train", "piper-v3-prepare-policy"):
        (tmp_path / name).touch()
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 7)

    monkeypatch.setattr(user_cli.subprocess, "run", run)
    result = user_cli._run_commands([["lerobot-train", "--steps=2"], ["piper-v3-prepare-policy"]])
    assert result == 7
    assert len(calls) == 1
    assert calls[0][1] == {"check": False}


def test_single_command_exec_preserves_underlying_signal_handler(monkeypatch, tmp_path):
    monkeypatch.setattr(user_cli.sys, "executable", str(tmp_path / "python"))
    executable = tmp_path / "piper-v3-record"
    executable.touch()
    calls = []
    monkeypatch.setattr(user_cli.os, "execv", lambda path, argv: calls.append((path, argv)))
    assert user_cli._run_commands([["piper-v3-record", "--resume=true"]]) == 0
    assert calls == [(str(executable), [str(executable), "--resume=true"])]


def test_check_summary_preserves_quiet_liveness_and_read_only_result(monkeypatch, capsys):
    report = {
        "ports": [
            {
                "port": "can_leader1",
                "role_stream": "leader",
                "ok": True,
                "input_status": {"state": "quiet_or_offline"},
            },
            {"port": "can_leader2", "role_stream": "leader", "ok": True},
            {"port": "can_follower1", "role_stream": "follower", "ok": True, "ctrl_mode": 1},
            {"port": "can_follower2", "role_stream": "follower", "ok": True, "ctrl_mode": 0},
        ]
    }
    monkeypatch.setattr(user_cli, "_resolve_command", lambda command: command)
    calls = []

    def run(command, **kwargs):
        calls.append(kwargs)
        return subprocess.CompletedProcess(command, 0, json.dumps(report))

    monkeypatch.setattr(user_cli.subprocess, "run", run)
    assert user_cli._run_check(["piper-v3-check"], verbose=False) == 0
    output = capsys.readouterr().out
    assert output.count("OK    ") == 4
    assert "liveness unknown" in output
    assert "check CAN_CTRL" in output
    assert "No motor enable or motion command" in output
    assert "stderr" not in calls[0]  # Receiver-ready prompts remain visible.


def test_failed_check_still_fails_after_summary(monkeypatch, capsys):
    report = {
        "ports": [
            {"port": port, "role_stream": "leader", "ok": False, "error": "no input"}
            for port in ("can_leader1", "can_leader2", "can_follower1", "can_follower2")
        ]
    }
    monkeypatch.setattr(user_cli, "_resolve_command", lambda command: command)
    monkeypatch.setattr(
        user_cli.subprocess,
        "run",
        lambda command, **_: subprocess.CompletedProcess(command, 1, json.dumps(report)),
    )
    assert user_cli._run_check(["piper-v3-check"], verbose=False) == 1
    assert capsys.readouterr().out.count("FAIL  ") == 4


def test_verbose_check_retains_exact_json(monkeypatch, capsys):
    raw = '{"ports": [], "diagnostic": "raw"}\n'
    monkeypatch.setattr(user_cli, "_resolve_command", lambda command: command)
    monkeypatch.setattr(
        user_cli.subprocess, "run", lambda command, **_: subprocess.CompletedProcess(command, 1, raw)
    )
    assert user_cli._run_check(["piper-v3-check"], verbose=True) == 1
    assert capsys.readouterr().out == raw


def test_dry_run_never_starts_process(profile_file, monkeypatch, capsys):
    def unexpected_run(_):
        raise AssertionError("dry-run must not start a subprocess")

    monkeypatch.setattr(user_cli, "_run_commands", unexpected_run)
    assert (
        user_cli.main(
            [
                "record",
                "--profile",
                str(profile_file),
                "--name",
                "dry",
                "--task",
                "test",
                "--allow-motion",
                "--dry-run",
            ]
        )
        == 0
    )
    assert shlex.split(capsys.readouterr().out)[0] == "piper-v3-record"


def test_existing_recording_is_not_overwritten(profile_file, monkeypatch, capsys):
    profile = user_cli.load_profile(profile_file)
    existing = user_cli._dataset_path(profile, "demo01")
    existing.mkdir(parents=True)
    (existing / "keep.txt").write_text("preserve")
    monkeypatch.setattr(user_cli, "_run_commands", lambda _: pytest.fail("must not run"))
    with pytest.raises(SystemExit, match="2"):
        user_cli.main(
            ["record", "--profile", str(profile_file), "--name", "demo01", "--task", "test", "--allow-motion"]
        )
    assert (existing / "keep.txt").read_text() == "preserve"
    assert "--resume" in capsys.readouterr().err


def test_training_output_requires_new_directory(profile_file, monkeypatch, capsys):
    profile = user_cli.load_profile(profile_file)
    metadata = user_cli._dataset_path(profile, "demo01") / "meta"
    metadata.mkdir(parents=True)
    (metadata / "info.json").write_text("{}")
    output = Path(profile["output_dir"]) / "demo01_act"
    output.mkdir(parents=True)
    monkeypatch.setattr(user_cli, "_run_commands", lambda _: pytest.fail("must not run"))
    with pytest.raises(SystemExit, match="2"):
        user_cli.main(["train", "--profile", str(profile_file), "--name", "demo01"])
    assert "new --output" in capsys.readouterr().err


@pytest.mark.parametrize("bad", ["nan", "inf", "0", "-1"])
def test_finite_positive_duration_required(bad):
    with pytest.raises(SystemExit):
        _args(["teleop", "--seconds", bad])
