"""Real LeRobot datasets/checkpoints through guarded, hardware-free dispatch."""

import json
import shutil
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import torch

from lerobot_robot_piper_v3 import BiPiperV3Follower, BiPiperV3FollowerConfig
from lerobot_robot_piper_v3.config_execution import ExecutionDatasetConfig, ReplayConfig, RolloutConfig
from lerobot_robot_piper_v3.execution import (
    LocalPolicyRunner,
    run_replay,
    run_rollout,
    write_policy_contract,
)
from lerobot_robot_piper_v3.mock_camera import PiperMockCameraConfig
from lerobot_robot_piper_v3.model import AXES, SafetyFault

NAMES = [f"{side}.{axis}.pos" for side in ("left", "right") for axis in AXES]
POSE = np.asarray((0, 10, -10, 0, 0, 0, 20) * 2, dtype=np.float32)
REPO = "local/execution_test"


def _robot_config(*, camera=False):
    return BiPiperV3FollowerConfig(
        backend="mock",
        left_port="mock_left",
        right_port="mock_right",
        allow_motion=True,
        cameras={"front": PiperMockCameraConfig(width=64, height=64, fps=10)} if camera else {},
    )


@pytest.fixture(scope="module")
def source_dataset(tmp_path_factory):
    from lerobot.datasets import LeRobotDataset

    root = tmp_path_factory.mktemp("execution") / "dataset"
    features = {
        "action": {"dtype": "float32", "shape": (14,), "names": NAMES},
        "observation.state": {"dtype": "float32", "shape": (14,), "names": NAMES},
        "observation.images.front": {
            "dtype": "image",
            "shape": (64, 64, 3),
            "names": ["height", "width", "channels"],
        },
    }
    dataset = LeRobotDataset.create(
        REPO,
        root=root,
        fps=10,
        features=features,
        robot_type="bi_piper_v3_follower",
        use_videos=False,
    )
    for index in range(8):
        dataset.add_frame(
            {
                "action": POSE.copy(),
                "observation.state": POSE.copy(),
                "observation.images.front": np.full((64, 64, 3), index * 20, dtype=np.uint8),
                "task": "offline integration test",
            }
        )
    dataset.save_episode()
    dataset.finalize()
    contract = {
        "piper_v3_units": {"joint_position": "degree", "gripper_position": "mm"},
        "piper_v3_action_semantics": "absolute_targets",
        "piper_v3_schema_version": 1,
    }
    (root / "meta" / "piper_v3_contract.json").write_text(json.dumps(contract), encoding="utf-8")
    return root


def _source(path):
    return ExecutionDatasetConfig(repo_id=REPO, root=path)


def _replay(path, **kwargs):
    return ReplayConfig(robot=_robot_config(), dataset=_source(path), max_steps=3, max_duration_s=2, **kwargs)


def _rollout(path, checkpoint, **kwargs):
    return RolloutConfig(
        robot=_robot_config(camera=True),
        dataset=_source(path),
        policy_path=checkpoint,
        max_steps=3,
        max_duration_s=2,
        **kwargs,
    )


def _commands(robot):
    return [list(backend.commands) for backend in robot._group.backends.values()]


def _assert_unopened(robot):
    assert all(not backend.calls for backend in robot._group.backends.values())


def _assert_closed(robot):
    assert not robot.is_connected
    assert all(not backend.opened for backend in robot._group.backends.values())
    assert all(not camera.is_connected for camera in robot.cameras.values())


def _clone(source, tmp_path):
    return Path(shutil.copytree(source, tmp_path / "dataset"))


def _mutate_column(root, key, update):
    import pyarrow as pa
    import pyarrow.parquet as pq

    path = next((root / "data").rglob("*.parquet"))
    table = pq.read_table(path)
    values = table[key].to_pylist()
    update(values)
    idx = table.schema.get_field_index(key)
    table = table.set_column(
        idx, table.schema.field(key), pa.array(values, type=table.schema.field(key).type)
    )
    pq.write_table(table, path)


def test_actual_dataset_replay_dispatches_three_ordered_14d_actions(source_dataset):
    cfg = _replay(source_dataset)
    robot = BiPiperV3Follower(cfg.robot)
    result = run_replay(cfg, robot=robot)
    assert result["steps"] == 3 and result["action_dimensions"] == 14
    assert result["stop_reason"] == "max_steps" and result["hardware_opened"] is False
    assert all(len(commands) == 3 for commands in _commands(robot))
    np.testing.assert_allclose(list(result["last_action"].values()), POSE)
    _assert_closed(robot)


@pytest.mark.parametrize(
    "field,value", [("fps", 0), ("fps", float("nan")), ("max_steps", 0), ("max_duration_s", -1)]
)
def test_execution_requires_positive_finite_bounds(source_dataset, field, value):
    with pytest.raises(ValueError):
        replace(_replay(source_dataset), **{field: value})


@pytest.mark.parametrize(
    "key,change,match",
    [
        ("timestamp", lambda rows: rows.__setitem__(4, 0.1), "timestamps"),
        ("frame_index", lambda rows: rows.__setitem__(4, 3), "frame_index"),
        ("index", lambda rows: rows.__setitem__(4, 3), "indices"),
        ("action", lambda rows: rows[7].__setitem__(0, float("nan")), "finite"),
        ("observation.state", lambda rows: rows[7].__setitem__(0, float("inf")), "finite"),
        ("action", lambda rows: rows[7].__setitem__(0, 151), "outside"),
        ("action", lambda rows: rows[7].__setitem__(0, 10), "target jump"),
    ],
)
def test_entire_episode_is_checked_before_open_even_beyond_step_bound(
    source_dataset, tmp_path, key, change, match
):
    source = _clone(source_dataset, tmp_path)
    _mutate_column(source, key, change)
    cfg = _replay(source)
    robot = BiPiperV3Follower(cfg.robot)
    with pytest.raises(ValueError, match=match):
        run_replay(cfg, robot=robot)
    _assert_unopened(robot)


def test_units_and_canonical_name_order_are_checked_before_open(source_dataset, tmp_path):
    source = _clone(source_dataset, tmp_path)
    contract = source / "meta" / "piper_v3_contract.json"
    payload = json.loads(contract.read_text())
    payload["piper_v3_units"]["joint_position"] = "radian"
    contract.write_text(json.dumps(payload))
    cfg = _replay(source)
    robot = BiPiperV3Follower(cfg.robot)
    with pytest.raises(ValueError, match="units"):
        run_replay(cfg, robot=robot)
    _assert_unopened(robot)
    shutil.copyfile(source_dataset / "meta" / "piper_v3_contract.json", contract)
    info_path = source / "meta" / "info.json"
    info = json.loads(info_path.read_text())
    info["features"]["action"]["names"][0:2] = list(reversed(info["features"]["action"]["names"][0:2]))
    info_path.write_text(json.dumps(info))
    with pytest.raises(ValueError, match="names/order"):
        run_replay(cfg, robot=robot)
    _assert_unopened(robot)


def test_startup_alignment_remains_enforced(source_dataset, tmp_path):
    source = _clone(source_dataset, tmp_path)
    _mutate_column(source, "action", lambda rows: [row.__setitem__(0, 20) for row in rows])
    cfg = _replay(source)
    robot = BiPiperV3Follower(cfg.robot)
    with pytest.raises(SafetyFault, match="align|startup|initial"):
        run_replay(cfg, robot=robot)
    assert all(not commands for commands in _commands(robot))
    _assert_closed(robot)


def test_slow_first_enable_does_not_trigger_active_cadence_fault(source_dataset, monkeypatch):
    cfg = _replay(source_dataset)
    robot = BiPiperV3Follower(cfg.robot)
    backend = robot._group.backends["left"]
    original = backend.enable

    def slow_enable():
        time.sleep(0.21)
        original()

    monkeypatch.setattr(backend, "enable", slow_enable)
    result = run_replay(cfg, robot=robot)
    assert result["steps"] == 3 and result["elapsed_s"] >= 0.4
    _assert_closed(robot)


def test_replay_duration_and_motion_opt_in_are_effective(source_dataset):
    cfg = replace(_replay(source_dataset), max_duration_s=0.15)
    robot = BiPiperV3Follower(cfg.robot)
    result = run_replay(cfg, robot=robot)
    assert result["steps"] == 2 and result["stop_reason"] == "max_duration_s"
    _assert_closed(robot)
    cfg.robot.allow_motion = False
    robot = BiPiperV3Follower(cfg.robot)
    with pytest.raises(ValueError, match="allow_motion"):
        run_replay(cfg, robot=robot)
    _assert_unopened(robot)


def _save_checkpoint(policy, preprocessor, postprocessor, path, source_dataset):
    policy.save_pretrained(path)
    preprocessor.save_pretrained(path)
    postprocessor.save_pretrained(path)
    config = json.loads((path / "config.json").read_text())
    (path / "train_config.json").write_text(json.dumps({"dataset": {"repo_id": REPO}, "policy": config}))
    write_policy_contract(path, source_dataset, REPO)
    return path


@pytest.fixture(scope="module")
def trained_act_checkpoint(source_dataset, tmp_path_factory):
    from lerobot.configs import FeatureType, PolicyFeature
    from lerobot.policies.act.configuration_act import ACTConfig
    from lerobot.policies.act.modeling_act import ACTPolicy
    from lerobot.policies.factory import make_pre_post_processors

    previous_threads = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        torch.manual_seed(71)
        config = ACTConfig(
            device="cpu",
            push_to_hub=False,
            pretrained_backbone_weights=None,
            input_features={
                "observation.state": PolicyFeature(FeatureType.STATE, (14,)),
                "observation.images.front": PolicyFeature(FeatureType.VISUAL, (3, 64, 64)),
            },
            output_features={"action": PolicyFeature(FeatureType.ACTION, (14,))},
            chunk_size=2,
            n_action_steps=1,
            dim_model=32,
            n_heads=4,
            dim_feedforward=64,
            n_encoder_layers=1,
            n_decoder_layers=1,
            use_vae=False,
        )
        stats = {
            key: {"mean": torch.tensor(POSE.copy()), "std": torch.full((14,), 0.001)}
            for key in ("action", "observation.state")
        }
        stats["observation.images.front"] = {"mean": torch.zeros(3, 1, 1), "std": torch.ones(3, 1, 1)}
        pre, post = make_pre_post_processors(config, dataset_stats=stats)
        policy = ACTPolicy(config)
        batch = pre(
            {
                "observation.state": torch.tensor(np.stack([POSE, POSE])),
                "observation.images.front": torch.zeros(2, 3, 64, 64),
                "action": torch.tensor(np.tile(POSE, (2, 2, 1))),
                "action_is_pad": torch.zeros(2, 2, dtype=torch.bool),
            }
        )
        policy.train()
        optimizer = torch.optim.SGD(policy.parameters(), lr=1e-4)
        loss, _ = policy(batch)
        assert torch.isfinite(loss)
        loss.backward()
        optimizer.step()
        policy.eval()
        return _save_checkpoint(policy, pre, post, tmp_path_factory.mktemp("trained-act"), source_dataset)
    finally:
        torch.set_num_threads(previous_threads)


def test_real_trained_act_select_action_processors_and_14d_dispatch(
    source_dataset, trained_act_checkpoint, monkeypatch
):
    from lerobot.policies.act.modeling_act import ACTPolicy

    calls = []
    original = ACTPolicy.select_action

    def tracked(self, batch):
        assert tuple(batch["observation.state"].shape) == (1, 14)
        assert tuple(batch["observation.images.front"].shape) == (1, 3, 64, 64)
        calls.append(True)
        return original(self, batch)

    monkeypatch.setattr(ACTPolicy, "select_action", tracked)
    cfg = _rollout(source_dataset, trained_act_checkpoint)
    robot = BiPiperV3Follower(cfg.robot)
    result = run_rollout(cfg, robot=robot)
    assert len(calls) == result["steps"] == 3
    assert result["action_dimensions"] == 14 and result["hardware_opened"] is False
    assert all(len(commands) == 3 for commands in _commands(robot))
    # The saved output unnormalizer restores degree/mm; normalized near-zero
    # values would fail these joint_2/gripper expectations.
    np.testing.assert_allclose(list(result["last_action"].values()), POSE, atol=0.01)
    _assert_closed(robot)


def test_missing_processors_and_changed_checkpoint_never_open_can(
    source_dataset, trained_act_checkpoint, tmp_path
):
    checkpoint = Path(shutil.copytree(trained_act_checkpoint, tmp_path / "policy"))
    cfg = _rollout(source_dataset, checkpoint)
    robot = BiPiperV3Follower(cfg.robot)
    processor = checkpoint / "policy_postprocessor.json"
    original = processor.read_text()
    processor.unlink()
    with pytest.raises(FileNotFoundError, match="processor"):
        run_rollout(cfg, robot=robot)
    _assert_unopened(robot)
    processor.write_text(original + "\n")
    with pytest.raises(ValueError, match="contract mismatch"):
        run_rollout(cfg, robot=robot)
    _assert_unopened(robot)


def test_changed_dataset_fps_is_rejected_by_saved_policy_contract(
    source_dataset, trained_act_checkpoint, tmp_path
):
    source = _clone(source_dataset, tmp_path)
    info_path = source / "meta" / "info.json"
    info = json.loads(info_path.read_text())
    info["fps"] = 20
    info_path.write_text(json.dumps(info))
    cfg = _rollout(source, trained_act_checkpoint)
    robot = BiPiperV3Follower(cfg.robot)
    with pytest.raises(ValueError, match="contract mismatch"):
        run_rollout(cfg, robot=robot)
    _assert_unopened(robot)


def test_slow_active_inference_faults_and_disconnects_without_pause(
    source_dataset, trained_act_checkpoint, monkeypatch
):
    original = LocalPolicyRunner.select_action
    calls = 0

    def slow(self, observation):
        nonlocal calls
        calls += 1
        if calls == 2:
            time.sleep(0.3)
        return original(self, observation)

    monkeypatch.setattr(LocalPolicyRunner, "select_action", slow)
    cfg = _rollout(source_dataset, trained_act_checkpoint)
    robot = BiPiperV3Follower(cfg.robot)
    with pytest.raises(SafetyFault, match="freshness"):
        run_rollout(cfg, robot=robot)
    assert all(len(commands) == 1 for commands in _commands(robot))
    _assert_closed(robot)


def test_interrupted_inference_closes_devices_and_restores_threads(
    source_dataset, trained_act_checkpoint, monkeypatch
):
    def interrupted(self, observation):
        raise KeyboardInterrupt

    monkeypatch.setattr(LocalPolicyRunner, "select_action", interrupted)
    previous_threads = torch.get_num_threads()
    cfg = _rollout(source_dataset, trained_act_checkpoint)
    robot = BiPiperV3Follower(cfg.robot)
    with pytest.raises(KeyboardInterrupt):
        run_rollout(cfg, robot=robot)
    assert torch.get_num_threads() == previous_threads
    assert all(not commands for commands in _commands(robot))
    _assert_closed(robot)


def test_state_only_real_lerobot_policy_uses_same_dispatch_contract(source_dataset, tmp_path):
    from lerobot.configs import FeatureType, NormalizationMode, PolicyFeature
    from lerobot.policies.factory import make_pre_post_processors
    from lerobot.policies.gaussian_actor.configuration_gaussian_actor import (
        ActorNetworkConfig,
        GaussianActorConfig,
    )
    from lerobot.policies.gaussian_actor.modeling_gaussian_actor import GaussianActorPolicy

    config = GaussianActorConfig(
        device="cpu",
        push_to_hub=False,
        dataset_stats=None,
        input_features={"observation.state": PolicyFeature(FeatureType.STATE, (14,))},
        output_features={"action": PolicyFeature(FeatureType.ACTION, (14,))},
        normalization_mapping={"STATE": NormalizationMode.MEAN_STD, "ACTION": NormalizationMode.MEAN_STD},
        state_encoder_hidden_dim=16,
        latent_dim=16,
        actor_network_kwargs=ActorNetworkConfig(hidden_dims=[16]),
    )
    stats = {
        key: {"mean": torch.tensor(POSE.copy()), "std": torch.full((14,), 0.001)}
        for key in ("action", "observation.state")
    }
    pre, post = make_pre_post_processors(config, dataset_stats=stats)
    checkpoint = _save_checkpoint(
        GaussianActorPolicy(config), pre, post, tmp_path / "state-policy", source_dataset
    )
    cfg = replace(_rollout(source_dataset, checkpoint), robot=_robot_config(camera=False))
    robot = BiPiperV3Follower(cfg.robot)
    result = run_rollout(cfg, robot=robot)
    assert result["steps"] == 3
    np.testing.assert_allclose(list(result["last_action"].values()), POSE, atol=0.01)
    _assert_closed(robot)
