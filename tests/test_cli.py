"""Exercise read-only checks with independent, quiet, and unavailable inputs."""

import json
import sys
from dataclasses import replace

from lerobot_robot_piper_v3 import cli
from lerobot_robot_piper_v3.mock_backend import MockBackend
from lerobot_robot_piper_v3.model import DataUnavailable


def test_event_check_observes_quiet_targets_without_motion(monkeypatch, capsys):
    instances = []

    class OnceBackend(MockBackend):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            instances.append(self)

        def capture(self):
            sample = super().capture()
            if self.role == "leader":
                self.refresh_frames = False
            return sample

    monkeypatch.setattr(cli, "MockBackend", OnceBackend)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "piper-v3-check",
            "--mock",
            "--leader-input-mode",
            "event_hold",
            "--timeout",
            "0.2",
            "--observe-seconds",
            "0.3",
        ],
    )
    assert cli.check_main() == 0
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert result["motion_commands"] is False
    assert len(result["ports"]) == 4
    for entry in result["ports"]:
        assert entry["ok"] is True
        if entry["role_stream"] == "leader":
            assert entry["input_status"]["state"] == "quiet_or_offline"
            assert min(entry["frame_age_ms"].values()) >= 250
    assert "first complete sample" in captured.err
    assert all(backend.calls == [("open",), ("close",)] for backend in instances)
    assert all(not backend.opened for backend in instances)


def test_initial_silent_leaders_do_not_hide_follower_results(monkeypatch, capsys):
    instances = []

    class SilentBackend(MockBackend):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            instances.append(self)

        def capture(self):
            if self.role == "leader":
                raise DataUnavailable("No master event received")
            return super().capture()

    monkeypatch.setattr(cli, "MockBackend", SilentBackend)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "piper-v3-check",
            "--mock",
            "--leader-input-mode",
            "event_hold",
            "--timeout",
            "0.1",
            "--observe-seconds",
            "0.1",
        ],
    )
    assert cli.check_main() == 1
    result = json.loads(capsys.readouterr().out)
    leaders = [entry for entry in result["ports"] if entry["role_stream"] == "leader"]
    followers = [entry for entry in result["ports"] if entry["role_stream"] == "follower"]
    assert all(entry["ok"] is False for entry in leaders)
    assert all(entry["input_state"] == "waiting_for_first_complete_sample" for entry in leaders)
    assert all(entry["ok"] is True for entry in followers)
    assert all(backend.calls == [("open",), ("close",)] for backend in instances)


def test_event_check_does_not_ignore_follower_feedback_failure(monkeypatch, capsys):
    class BadFollower(MockBackend):
        def capture(self):
            sample = super().capture()
            if self.port == "can_follower2":
                return replace(sample, error_code=1)
            return sample

    monkeypatch.setattr(cli, "MockBackend", BadFollower)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "piper-v3-check",
            "--mock",
            "--leader-input-mode",
            "event_hold",
            "--timeout",
            "0.1",
            "--observe-seconds",
            "0.1",
        ],
    )
    assert cli.check_main() == 1
    result = json.loads(capsys.readouterr().out)
    bad = next(entry for entry in result["ports"] if entry["port"] == "can_follower2")
    assert bad["ok"] is False
    assert "reports an error" in bad["error"]


def test_keyboard_interrupt_closes_every_open_receive_path(monkeypatch, capsys):
    instances = []

    class InterruptedBackend(MockBackend):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            instances.append(self)

        def capture(self):
            raise KeyboardInterrupt

    monkeypatch.setattr(cli, "MockBackend", InterruptedBackend)
    monkeypatch.setattr(sys, "argv", ["piper-v3-check", "--mock"])
    assert cli.check_main() == 130
    assert "interrupted" in capsys.readouterr().err
    assert len(instances) == 4
    assert all(backend.calls == [("open",), ("close",)] for backend in instances)


def test_cleanup_failure_affects_diagnostic_exit_status(monkeypatch, capsys):
    class BadCloseBackend(MockBackend):
        def close(self):
            super().close()
            if self.port == "can_leader1":
                raise RuntimeError("injected close failure")

    monkeypatch.setattr(cli, "MockBackend", BadCloseBackend)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "piper-v3-check",
            "--mock",
            "--timeout",
            "0.1",
            "--observe-seconds",
            "0.1",
        ],
    )
    assert cli.check_main() == 1
    result = json.loads(capsys.readouterr().out)
    bad = result["ports"][0]
    assert bad["ok"] is False
    assert "injected close failure" in bad["cleanup_error"]
