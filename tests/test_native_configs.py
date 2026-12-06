"""The delivered files use the upstream LeRobot parsers and configuration types."""

from pathlib import Path

import pytest

pytest.importorskip("lerobot")

import draccus
from lerobot.configs.train import TrainPipelineConfig
from lerobot.policies.act.configuration_act import ACTConfig
from lerobot.scripts.lerobot_record import RecordConfig
from lerobot.scripts.lerobot_replay import ReplayConfig
from lerobot.scripts.lerobot_teleoperate import TeleoperateConfig

from lerobot_robot_piper_v3.devices import BiPiperV3FollowerConfig, BiPiperV3LeaderConfig

CONFIGS = Path(__file__).resolve().parents[1] / "configs"


@pytest.mark.parametrize("motion", [False, True])
def test_native_teleoperate_config_and_explicit_cli_motion_override(motion):
    config = draccus.parse(
        TeleoperateConfig,
        config_path=CONFIGS / "teleop.json",
        args=["--robot.allow_motion=true"] if motion else [],
    )
    assert isinstance(config.robot, BiPiperV3FollowerConfig)
    assert isinstance(config.teleop, BiPiperV3LeaderConfig)
    assert (config.robot.left_port, config.robot.right_port) == ("can_follower1", "can_follower2")
    assert (config.teleop.left_port, config.teleop.right_port) == ("can_leader1", "can_leader2")
    assert config.robot.allow_motion is motion
    assert config.robot.allow_mode_transition is False
    assert config.robot.command_timeout_action == "fault"
    assert config.teleop.leader_input_mode == "event_hold"
    assert config.fps == 30


def test_native_record_config_is_one_bimanual_dataset_and_reuses_port_mapping():
    config = draccus.parse(RecordConfig, config_path=CONFIGS / "record.json", args=[])
    teleop = draccus.parse(TeleoperateConfig, config_path=CONFIGS / "teleop.json", args=[])
    assert isinstance(config.robot, BiPiperV3FollowerConfig)
    assert isinstance(config.teleop, BiPiperV3LeaderConfig)
    assert (config.robot.left_port, config.robot.right_port) == (
        teleop.robot.left_port,
        teleop.robot.right_port,
    )
    assert (config.teleop.left_port, config.teleop.right_port) == (
        teleop.teleop.left_port,
        teleop.teleop.right_port,
    )
    assert config.robot.allow_motion is False
    assert config.robot.allow_mode_transition is False
    assert config.robot.command_timeout_action == "pause"
    assert config.dataset.push_to_hub is False
    assert config.dataset.no_stamp is True
    assert config.dataset.fps == config.robot.cameras["front"].fps == 30
    assert config.robot.cameras["front"].index_or_path == 0
    assert (config.dataset.num_episodes, config.dataset.episode_time_s, config.dataset.reset_time_s) == (
        10,
        20,
        10,
    )
    original_id = config.dataset.repo_id
    config.dataset.stamp_repo_id()
    assert config.dataset.repo_id == original_id


def test_native_train_config_reads_native_recording_without_cloud_upload():
    config = TrainPipelineConfig.from_pretrained(CONFIGS / "train_act.json", cli_args=[])
    record = draccus.parse(RecordConfig, config_path=CONFIGS / "record.json", args=[])
    assert isinstance(config.policy, ACTConfig)
    assert config.dataset.repo_id == record.dataset.repo_id == "local/bimanual_pick_place"
    assert Path(config.dataset.root) == Path(record.dataset.root) == Path("local_data/bimanual_pick_place")
    assert config.policy.device == "cpu"
    assert config.policy.push_to_hub is False
    assert config.dataset.video_backend == "pyav"
    assert config.output_dir == Path("outputs/train/bimanual_pick_place_act")
    assert config.trackio.enable is False


def test_native_replay_keeps_motion_explicit_and_uses_default_fault_policy():
    config = draccus.parse(ReplayConfig, config_path=CONFIGS / "replay.json", args=[])
    assert isinstance(config.robot, BiPiperV3FollowerConfig)
    assert config.robot.allow_motion is False
    assert config.robot.command_timeout_action == "fault"
    assert config.robot.cameras == {}
    assert config.dataset.repo_id == "local/bimanual_pick_place"
    assert config.dataset.episode == 0
