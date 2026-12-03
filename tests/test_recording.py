"""Real LeRobot dataset persistence with mock arms and generated RGB images."""

import json
import threading
import time
from dataclasses import replace

import pytest

pytest.importorskip("lerobot")
pytest.importorskip("av")

import numpy as np
from lerobot.datasets.lerobot_dataset import LeRobotDataset

from lerobot_robot_piper_v3 import recording
from lerobot_robot_piper_v3.devices import BiPiperV3FollowerConfig, BiPiperV3LeaderConfig
from lerobot_robot_piper_v3.mock_camera import PiperMockCameraConfig
from lerobot_robot_piper_v3.model import SafetyFault
from lerobot_robot_piper_v3.recording import (
    CONTRACT_FILE,
    DATASET_UNITS,
    RecordConfig,
    RecordDatasetConfig,
    record,
)


def config_for(tmp_path, *, cameras=False, episodes=1):
    return RecordConfig(
        robot=BiPiperV3FollowerConfig(
            backend="mock",
            left_port="mock_f1",
            right_port="mock_f2",
            allow_motion=True,
            calibration_dir=tmp_path / "calibration",
            cameras={"front": PiperMockCameraConfig(width=64, height=64, fps=20)} if cameras else {},
        ),
        teleop=BiPiperV3LeaderConfig(
            backend="mock",
            left_port="mock_l1",
            right_port="mock_l2",
            calibration_dir=tmp_path / "calibration",
        ),
        dataset=RecordDatasetConfig(
            root=tmp_path / "dataset",
            repo_id="local/piper_recording_test",
            single_task="Synthetic recording test",
            num_episodes=episodes,
            episode_time_s=0.2,
            reset_time_s=0.0,
        ),
        fps=20,
    )


@pytest.fixture
def created_devices(monkeypatch):
    result = []
    factory = recording.make_device_from_device_class

    def create(config):
        device = factory(config)
        result.append(device)
        return device

    monkeypatch.setattr(recording, "make_device_from_device_class", create)
    return result


def test_two_rgb_episodes_then_resume_preserves_contract_and_decodes_mp4(
    tmp_path, monkeypatch, created_devices
):
    config = config_for(tmp_path, cameras=True, episodes=2)
    save = LeRobotDataset.save_episode
    save_pauses = []

    def slow_save(dataset, *args, **kwargs):
        robot = created_devices[-2]
        assert robot.is_motion_paused
        commands = [len(backend.commands) for backend in robot._group.backends.values()]
        # Exceed the normal command timeout while paused for storage.
        time.sleep(config.robot.command_timeout_s + 0.05)
        assert [len(backend.commands) for backend in robot._group.backends.values()] == commands
        assert robot.get_observation()["front"].shape == (64, 64, 3)
        save_pauses.append(True)
        return save(dataset, *args, **kwargs)

    monkeypatch.setattr(LeRobotDataset, "save_episode", slow_save)
    first = record(config)
    assert (first.episodes_recorded, first.frames_recorded) == (2, 8)
    root = config.dataset.root
    contract_before = (root / CONTRACT_FILE).read_bytes()
    contract = json.loads(contract_before)
    assert contract["piper_v3_units"] == DATASET_UNITS
    assert contract["piper_v3_action_semantics"] == "absolute_targets"
    assert contract["piper_v3_data_source"]["cameras"] == {"front": "mock"}
    assert not any(key.startswith("piper_v3_") for key in json.loads((root / "meta/info.json").read_text()))

    second = record(replace(config, resume=True, dataset=replace(config.dataset, num_episodes=1)))
    assert (second.episodes_recorded, second.frames_recorded) == (1, 4)
    assert (second.total_episodes, second.total_frames) == (3, 12)
    assert (root / CONTRACT_FILE).read_bytes() == contract_before
    assert len(save_pauses) == 3
    assert list(root.rglob("*.mp4"))
    assert all(not device.is_connected for device in created_devices)
    for device in created_devices:
        if hasattr(device, "pause_motion"):
            for backend in device._group.backends.values():
                assert sum(call[0] == "enable" for call in backend.calls) == 1

    restored = LeRobotDataset(config.dataset.repo_id, root=root, video_backend="pyav", return_uint8=True)
    assert (restored.num_episodes, len(restored)) == (3, 12)
    expected_names = list(created_devices[0].action_features)
    assert restored.features["action"]["names"] == expected_names
    for index in (0, 3, 4, 7, 8, 11):
        row = restored[index]
        assert tuple(row["action"].shape) == (14,)
        assert tuple(row["observation.state"].shape) == (14,)
        np.testing.assert_array_equal(row["action"].numpy(), row["observation.state"].numpy())
        image = row["observation.images.front"].numpy()
        assert image.shape == (3, 64, 64)
        assert image.dtype == np.uint8
        assert image.max() > image.min()
        assert row["episode_index"].item() == index // 4
    assert not np.array_equal(
        restored[0]["observation.images.front"].numpy(), restored[3]["observation.images.front"].numpy()
    )


def test_interrupted_partial_episode_is_discarded_and_completed_episode_is_resumable(
    tmp_path, monkeypatch, created_devices
):
    config = config_for(tmp_path, cameras=True, episodes=2)
    stop = threading.Event()
    add = LeRobotDataset.add_frame
    count = 0

    def stop_during_second_episode(dataset, frame):
        nonlocal count
        add(dataset, frame)
        count += 1
        if count == 6:
            stop.set()

    monkeypatch.setattr(LeRobotDataset, "add_frame", stop_during_second_episode)
    result = record(config, stop_event=stop)
    assert result.interrupted
    assert (result.total_episodes, result.total_frames) == (1, 4)
    assert all(not device.is_connected for device in created_devices)
    session = json.loads((config.dataset.root / "meta/piper_v3_recording.json").read_text())
    assert (session["state"], session["outcome"]) == ("closed", "interrupted")
    restored = LeRobotDataset(config.dataset.repo_id, root=config.dataset.root, video_backend="pyav")
    assert len(restored) == 4
    monkeypatch.setattr(LeRobotDataset, "add_frame", add)
    resumed = record(replace(config, resume=True, dataset=replace(config.dataset, num_episodes=1)))
    assert (resumed.total_episodes, resumed.total_frames) == (2, 8)


def test_resume_rejects_incompatible_units_before_opening_ports(tmp_path, created_devices):
    config = config_for(tmp_path)
    record(config)
    path = config.dataset.root / CONTRACT_FILE
    contract = json.loads(path.read_text())
    contract["piper_v3_units"]["joint_position"] = "normalized_percent"
    path.write_text(json.dumps(contract))
    with pytest.raises(ValueError, match="physical units"):
        record(replace(config, resume=True))
    for device in created_devices[-2:]:
        assert all(not backend.calls for backend in device._group.backends.values())


def test_legacy_contract_resumes_as_continuous_without_rewriting_provenance(tmp_path):
    config = config_for(tmp_path)
    record(config)
    path = config.dataset.root / CONTRACT_FILE
    contract = json.loads(path.read_text())
    del contract["piper_v3_leader_input_semantics"]
    del contract["piper_v3_leader_idle_liveness"]
    path.write_text(json.dumps(contract, indent=2) + "\n")
    original = path.read_bytes()

    result = record(replace(config, resume=True))
    assert result.total_episodes == 2
    assert path.read_bytes() == original


@pytest.mark.parametrize("legacy", [False, True])
def test_resume_rejects_changed_leader_input_semantics_before_opening_ports(
    tmp_path, created_devices, legacy
):
    config = config_for(tmp_path)
    record(config)
    if legacy:
        path = config.dataset.root / CONTRACT_FILE
        contract = json.loads(path.read_text())
        del contract["piper_v3_leader_input_semantics"]
        del contract["piper_v3_leader_idle_liveness"]
        path.write_text(json.dumps(contract))
    changed = replace(config, resume=True, teleop=replace(config.teleop, leader_input_mode="event_hold"))
    with pytest.raises(ValueError, match="leader input semantics"):
        record(changed)
    for device in created_devices[-2:]:
        assert all(not backend.calls for backend in device._group.backends.values())


def test_event_input_records_held_target_with_live_follower_state(tmp_path, monkeypatch, created_devices):
    config = config_for(tmp_path)
    config = replace(
        config,
        teleop=replace(config.teleop, leader_input_mode="event_hold"),
        dataset=replace(config.dataset, episode_time_s=0.6),
    )
    factory = recording.make_device_from_device_class

    def create(config):
        device = factory(config)
        if isinstance(config, BiPiperV3LeaderConfig):
            connect = device.connect

            def connect_then_quiet(*args, **kwargs):
                connect(*args, **kwargs)
                for backend in device._group.backends.values():
                    backend.refresh_frames = False

            device.connect = connect_then_quiet
        return device

    monkeypatch.setattr(recording, "make_device_from_device_class", create)
    result = record(config)
    assert result.total_frames == 12
    contract = json.loads((config.dataset.root / CONTRACT_FILE).read_text())
    assert contract["piper_v3_leader_input_semantics"] == "event_target_hold"
    assert contract["piper_v3_leader_idle_liveness"] == "unknown"
    restored = LeRobotDataset(config.dataset.repo_id, root=config.dataset.root)
    first = restored[0]
    last = restored[11]
    assert tuple(last["action"].shape) == tuple(last["observation.state"].shape) == (14,)
    np.testing.assert_array_equal(first["action"].numpy(), last["action"].numpy())
    np.testing.assert_array_equal(last["action"].numpy(), last["observation.state"].numpy())
    assert all(not device.is_connected for device in created_devices)
    with pytest.raises(ValueError, match="leader input semantics"):
        record(replace(config, resume=True, teleop=replace(config.teleop, leader_input_mode="continuous")))


def test_resume_rejects_camera_shape_or_channel_order_change(tmp_path, created_devices):
    config = config_for(tmp_path)
    record(config)
    path = config.dataset.root / "meta/info.json"
    info = json.loads(path.read_text())
    info["features"]["action"]["names"].reverse()
    path.write_text(json.dumps(info))
    with pytest.raises(ValueError, match="channel order"):
        record(replace(config, resume=True))
    assert all(not device.is_connected for device in created_devices)


@pytest.mark.parametrize("missing", ["data", "video"])
def test_resume_rejects_missing_referenced_storage_before_opening_ports(tmp_path, created_devices, missing):
    config = config_for(tmp_path, cameras=True)
    record(config)
    pattern = "data/**/*.parquet" if missing == "data" else "videos/**/*.mp4"
    next(config.dataset.root.glob(pattern)).unlink()
    with pytest.raises(ValueError, match="required local dataset file is missing"):
        record(replace(config, resume=True))
    for device in created_devices[-2:]:
        assert all(not backend.calls for backend in device._group.backends.values())


def test_next_episode_rechecks_both_arm_alignment_before_new_targets(tmp_path, monkeypatch, created_devices):
    config = config_for(tmp_path, episodes=2)
    save = LeRobotDataset.save_episode

    def reposition_leader_after_save(dataset, *args, **kwargs):
        save(dataset, *args, **kwargs)
        right_leader = created_devices[1]._group.backends["right"]
        right_leader.sample = replace(right_leader.sample, joints_deg=(20.0, 10.0, -10.0, 0.0, 0.0, 0.0))

    monkeypatch.setattr(LeRobotDataset, "save_episode", reposition_leader_after_save)
    with pytest.raises(SafetyFault, match="startup alignment"):
        record(config)
    robot = created_devices[0]
    assert [len(backend.commands) for backend in robot._group.backends.values()] == [4, 4]
    assert all(not device.is_connected for device in created_devices)
    restored = LeRobotDataset(config.dataset.repo_id, root=config.dataset.root)
    assert (restored.num_episodes, len(restored)) == (1, 4)


def test_device_cleanup_failure_still_closes_dataset_and_other_devices(
    tmp_path, monkeypatch, created_devices
):
    config = config_for(tmp_path)
    factory = recording.make_device_from_device_class

    def create(config):
        device = factory(config)
        if hasattr(device, "pause_motion"):
            disconnect = device.disconnect

            def fail_after_disconnect():
                disconnect()
                raise OSError("injected CAN close failure")

            device.disconnect = fail_after_disconnect
        return device

    monkeypatch.setattr(recording, "make_device_from_device_class", create)
    with pytest.raises(ExceptionGroup, match="cleanup"):
        record(config)
    assert all(not device.is_connected for device in created_devices)
    session = json.loads((config.dataset.root / "meta/piper_v3_recording.json").read_text())
    assert (session["state"], session["outcome"]) == ("closed", "failed")
    restored = LeRobotDataset(config.dataset.repo_id, root=config.dataset.root)
    assert len(restored) == 4


def test_save_failure_marks_dataset_for_review_and_refuses_automatic_resume(tmp_path, monkeypatch):
    config = config_for(tmp_path)

    def fail_save(dataset, *args, **kwargs):
        raise OSError("injected storage failure")

    monkeypatch.setattr(LeRobotDataset, "save_episode", fail_save)
    with pytest.raises(OSError, match="storage failure"):
        record(config)
    session = json.loads((config.dataset.root / "meta/piper_v3_recording.json").read_text())
    assert session["state"] == "needs_review"
    with pytest.raises(ValueError, match="not finalized"):
        record(replace(config, resume=True))


def test_config_rejects_cross_role_ports_mixed_backends_and_unbounded_settings(tmp_path):
    config = config_for(tmp_path)
    with pytest.raises(ValueError, match="distinct CAN port"):
        replace(config, teleop=replace(config.teleop, left_port="mock_f1"))
    with pytest.raises(ValueError, match="mix mock and real"):
        replace(config, teleop=replace(config.teleop, backend="real"))
    with pytest.raises(ValueError, match="allow_motion"):
        replace(config, robot=replace(config.robot, allow_motion=False))
    with pytest.raises(ValueError, match="finite"):
        replace(config.dataset, episode_time_s=float("inf"))
    with pytest.raises(ValueError, match="frame interval"):
        replace(config, fps=1)
