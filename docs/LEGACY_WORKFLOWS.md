# Legacy scoped execution tools


The following tools retain the 0.2.x dataset sidecar and checkpoint contract workflow.
They are development/compatibility tools, not required for the native workflow above.
Their sidecar validation does not apply automatically to datasets made by `lerobot-record`.

# Record, train, replay and execute

These commands use the four-CAN mapping in the README. Align both pairs before
enabling motion. During an episode pause the follower retains its motor state;
reposition objects and align the leaders without changing the follower's mode.
`Ctrl+C` closes software connections; use the hardware stopping procedure to
stop physical motion.

## 1. Record multiple episodes with an RGB camera

Choose a new dataset directory and a task description that describes the
demonstration. The camera below is OpenCV device 0; set the actual device index.

```bash
piper-v3-record \
  --robot.type=bi_piper_v3_follower \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --robot.cameras='{"front":{"type":"opencv","index_or_path":0,"width":640,"height":480,"fps":30}}' \
  --teleop.type=bi_piper_v3_leader \
  --teleop.left_port=can_leader1 \
  --teleop.right_port=can_leader2 \
  --teleop.leader_input_mode=event_hold \
  --teleop.connect_timeout_s=60 \
  --dataset.repo_id=local/piper_bimanual \
  --dataset.root=./local_data/piper_bimanual \
  --dataset.single_task="Place the object in the tray using both arms" \
  --dataset.num_episodes=10 \
  --dataset.episode_time_s=20 \
  --dataset.reset_time_s=10 \
  --dataset.video=true \
  --fps=30
```

The recording command saves locally. It uses explicit pause/resume around
episode saving and reset intervals. The first target after resume must satisfy
startup alignment again. A fault ends the session instead of silently rearming.
Camera read failures, outdated frames, feature changes and inconsistent units
are reported as errors.

The explicit `event_hold` leader mode supports masters which are silent while
stationary. Initial complete input is required from each leader within 60
seconds; move them one at a time during that wait. Quiet input then retains
the last requested target, without inventing fresh source timestamps. Follower
feedback and motion limits remain active. Source silence alone cannot identify
power loss or disconnection. See [Leader input modes](LEADER_INPUT.md).

On real hardware, press Enter at each episode prompt after aligning the leaders
and preparing the scene. The default confirmation timeout is 120 seconds;
`--reset_timeout_s` changes it. `--wait_for_enter=false` selects timed batch
recording with the configured reset interval. Mock recording uses timed batch
mode by default.

`Ctrl+C` or SIGTERM discards an unfinished episode and retains saved episodes.
If saving has already started, that save is completed before closing the
dataset. A failed save is marked `needs_review` and blocks automatic append.

## 2. Append to an existing dataset

Run the same recording command with `--resume=true`. `dataset.num_episodes`
specifies how many **additional** episodes to record. Keep robot type, feature
order, units, camera names/shapes and FPS identical. The command validates the
existing dataset before appending; it does not replace earlier episodes.

Use a new output directory when changing the feature contract. After an
interrupted session, inspect the command's report and saved episode count
before collecting more demonstrations.

## 3. Train ACT with LeRobot

Install the training dependencies once:

```bash
python -m pip install -e ".[cli,training]"
```

Run the supplied wrapper for the native LeRobot training command:

```bash
bash examples/train_act.sh \
  ./local_data/piper_bimanual \
  ./outputs/train/piper_act \
  cuda
```

Use `cpu` for CPU training. `PIPER_TRAIN_STEPS` and `PIPER_BATCH_SIZE` override
the wrapper's defaults of 100000 steps and batch size 8.
`PIPER_DATASET_REPO_ID` selects a dataset identifier other than `local/piper_bimanual`.
ACT uses the RGB images and proprioceptive state. The normal training configuration may download its
vision backbone weights; the synthetic workflow check disables that download.
Use diverse task demonstrations to train a usable policy.

The trainer saves model configuration, weights, pre/postprocessors and training
state under `outputs/train/piper_act/checkpoints/`. The latest checkpoint is
available through `checkpoints/last/pretrained_model`.
The wrapper also prepares the checkpoint's PiPER data contract for execution.

To continue training from that checkpoint:

```bash
lerobot-train \
  --config_path=./outputs/train/piper_act/checkpoints/last/pretrained_model/train_config.json \
  --resume=true \
  --steps=200000

piper-v3-prepare-policy \
  --policy_path=./outputs/train/piper_act/checkpoints/last/pretrained_model \
  --dataset.root=./local_data/piper_bimanual \
  --dataset.repo_id=local/piper_bimanual
```

Keep the dataset available at the path in the saved configuration. Select a
new run directory if beginning an independent training experiment.

## 4. Replay an episode

Align both followers with the first action of the selected episode. The replay
command validates ordered feature names, physical units, finite targets and
episode timing before dispatch. Use the recorded FPS, or a lower playback FPS;
motion bounds still apply to every dispatched target.

```bash
piper-v3-replay \
  --robot.type=bi_piper_v3_follower \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --dataset.repo_id=local/piper_bimanual \
  --dataset.root=./local_data/piper_bimanual \
  --dataset.episode=0 \
  --fps=30 \
  --max_steps=600 \
  --max_duration_s=25
```

Replaying sends the stored absolute targets. It does not automatically move to
the first pose. No camera is needed to replay the joint/gripper action stream.

## 5. Execute a saved policy

Use the dataset that defined the checkpoint's features, with matching camera
names and image shapes. The policy command restores LeRobot preprocessing and
postprocessing, including normalization, and validates the 14 action channels
against the robot before enabling motion.

```bash
piper-v3-rollout \
  --robot.type=bi_piper_v3_follower \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --robot.cameras='{"front":{"type":"opencv","index_or_path":0,"width":640,"height":480,"fps":30}}' \
  --dataset.repo_id=local/piper_bimanual \
  --dataset.root=./local_data/piper_bimanual \
  --policy_path=./outputs/train/piper_act/checkpoints/last/pretrained_model \
  --device=cuda \
  --task="Place the object in the tray using both arms" \
  --fps=30 \
  --max_steps=600 \
  --max_duration_s=25
```

Policy output must satisfy the same startup alignment, target-rate, tracking
and range checks as teleoperation. A slow inference loop can exceed the
command deadline; measure inference timing on the selected computer and set
validated task limits. A completed model-loading step does not bypass motion
checks.

## 6. Run the software workflow without hardware

```bash
piper-v3-workflow-smoke --output-dir ./test-output/workflow-check
```

This invokes real recording, video encoding/decoding, LeRobot training,
checkpoint loading, replay and policy dispatch with mock hardware. It does not
download pretrained weights or upload datasets/models. The output includes a
JSON report and a log for every command.

Use the same command after dependency upgrades or changes to dataset and
policy integration. See [VALIDATION.md](VALIDATION.md) for recorded results.
