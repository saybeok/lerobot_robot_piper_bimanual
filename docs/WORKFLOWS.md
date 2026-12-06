# Standard LeRobot workflow

Use LeRobot's installed console commands with device types, ports, cameras,
dataset settings and policy options supplied directly on the command line.
This package registers PiPER single-arm and bimanual robot/teleoperator types.
The examples below use plugin `0.3.0`, LeRobot `0.7.0` and PiPER SDK `0.7.0a1`.
Run them from the repository after installation, environment activation and
CAN/camera setup.

## Teleoperate both arms

Align each leader with its follower before enabling motion. One process handles
both arms' 14D actions. `--robot.allow_motion=true` explicitly permits target
writes; connecting alone does not enable motion.

```bash
lerobot-teleoperate \
  --robot.type=bi_piper_v3_follower \
  --robot.id=piper_bimanual \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --teleop.type=bi_piper_v3_leader \
  --teleop.id=piper_bimanual_leader \
  --teleop.left_port=can_leader1 \
  --teleop.right_port=can_leader2 \
  --teleop.leader_input_mode=event_hold \
  --teleop.connect_timeout_s=60 \
  --fps=30
```

The `event_hold` input mode keeps the last complete target when a leader becomes
quiet. If startup is waiting for the first complete input, support each leader
and move it slightly. The example allows 60 seconds for that initial input.
When a mode transition is needed from an allowed stopped state, add
`--robot.allow_mode_transition=true` to the command. See [Runtime behavior](SAFETY.md)
for its conditions.

## Record demonstrations

Run `lerobot-find-cameras opencv` and use the camera's actual **`Id`** as
`index_or_path`. The `0` below is an example, not the camera's position in the
printed list.

```bash
lerobot-record \
  --robot.type=bi_piper_v3_follower \
  --robot.id=piper_bimanual \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --robot.command_timeout_action=pause \
  --robot.cameras='{"front":{"type":"opencv","index_or_path":0,"width":640,"height":480,"fps":30}}' \
  --teleop.type=bi_piper_v3_leader \
  --teleop.id=piper_bimanual_leader \
  --teleop.left_port=can_leader1 \
  --teleop.right_port=can_leader2 \
  --teleop.leader_input_mode=event_hold \
  --teleop.connect_timeout_s=60 \
  --dataset.repo_id=local/bimanual_pick_place \
  --dataset.root=local_data/bimanual_pick_place \
  --dataset.single_task="Pick up the box with both arms and place it in the target area." \
  --dataset.fps=30 \
  --dataset.num_episodes=10 \
  --dataset.episode_time_s=20 \
  --dataset.reset_time_s=10 \
  --dataset.push_to_hub=false \
  --dataset.no_stamp=true \
  --dataset.streaming_encoding=true \
  --dataset.encoder_threads=2 \
  --play_sounds=false
```

Recording combines both arms' 14D actions and state with camera frames in one
LeRobotDataset. This example uses `local/bimanual_pick_place`, `local_data/bimanual_pick_place`, 30 FPS,
20-second episodes and 10-second reset intervals. Upload is disabled. During the
recorder's reset phase, **teleoperation stays active** without saving frames.
Use `n` to advance, `r` to re-record the current episode and `q` to finish saving
and exit. Set a new dataset identifier and root for a new task.

To add cameras, replace the `--robot.cameras` option in the recording command
with a JSON object containing all desired cameras. For example:

```bash
--robot.cameras='{"front":{"type":"opencv","index_or_path":0,"width":640,"height":480,"fps":30},"left_wrist":{"type":"opencv","index_or_path":2,"width":640,"height":480,"fps":30},"right_wrist":{"type":"opencv","index_or_path":4,"width":640,"height":480,"fps":30}}'
```

Replace the example IDs with the discovered device IDs and use supported
resolutions and frame rates. Keep camera names and resolutions consistent
between recording and policy execution. Use `--robot.cameras='{}'` to record
joint data without images.

### Append episodes

Keep the existing dataset's device, camera and task settings and add
`--resume=true`. `--dataset.num_episodes=5` means **five additional episodes**.

```bash
lerobot-record \
  --robot.type=bi_piper_v3_follower \
  --robot.id=piper_bimanual \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --robot.command_timeout_action=pause \
  --robot.cameras='{"front":{"type":"opencv","index_or_path":0,"width":640,"height":480,"fps":30}}' \
  --teleop.type=bi_piper_v3_leader \
  --teleop.id=piper_bimanual_leader \
  --teleop.left_port=can_leader1 \
  --teleop.right_port=can_leader2 \
  --teleop.leader_input_mode=event_hold \
  --teleop.connect_timeout_s=60 \
  --dataset.repo_id=local/bimanual_pick_place \
  --dataset.root=local_data/bimanual_pick_place \
  --dataset.single_task="Pick up the box with both arms and place it in the target area." \
  --dataset.fps=30 \
  --dataset.num_episodes=5 \
  --dataset.episode_time_s=20 \
  --dataset.reset_time_s=10 \
  --dataset.push_to_hub=false \
  --dataset.no_stamp=true \
  --dataset.streaming_encoding=true \
  --dataset.encoder_threads=2 \
  --play_sounds=false \
  --resume=true
```

The native recorder stores its normal metadata and does not create the legacy
PiPER-specific sidecar files.

## Train ACT

Choose an `--output_dir` that does not already exist. Training reads the saved
dataset without connecting to hardware.

```bash
lerobot-train \
  --dataset.repo_id=local/bimanual_pick_place \
  --dataset.root=local_data/bimanual_pick_place \
  --dataset.video_backend=pyav \
  --policy.type=act \
  --policy.device=cpu \
  --policy.push_to_hub=false \
  --output_dir=outputs/train/bimanual_pick_place_act \
  --batch_size=8 \
  --num_workers=4 \
  --steps=100000 \
  --env_eval_freq=0 \
  --trackio.enable=false
```

For a training machine with CUDA, replace `--policy.device=cpu` with
`--policy.device=cuda`. Adjust the training steps after inspecting the data and
results. If subprocess data loading is unavailable, set `--num_workers=0`.
The final checkpoint is saved under
`outputs/train/bimanual_pick_place_act/checkpoints/last/pretrained_model`.

## Replay a recorded episode

Match the named axes, degree/mm units and arm configuration to the dataset,
and align the follower with the episode's first target before replay.
This command moves the followers without using the leaders.

```bash
lerobot-replay \
  --robot.type=bi_piper_v3_follower \
  --robot.id=piper_bimanual \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --dataset.repo_id=local/bimanual_pick_place \
  --dataset.root=local_data/bimanual_pick_place \
  --dataset.episode=0 \
  --dataset.fps=30 \
  --play_sounds=false
```

The example selects episode 0. Change `--dataset.episode` to replay another
episode in the same dataset.

## Run a saved policy

Set the follower ports and actual camera IDs. Camera names and resolutions
must match training. Check the initial pose before running the policy.

```bash
lerobot-rollout \
  --robot.type=bi_piper_v3_follower \
  --robot.id=piper_bimanual \
  --robot.left_port=can_follower1 \
  --robot.right_port=can_follower2 \
  --robot.allow_motion=true \
  --robot.cameras='{"front":{"type":"opencv","index_or_path":0,"width":640,"height":480,"fps":30}}' \
  --policy.path=outputs/train/bimanual_pick_place_act/checkpoints/last/pretrained_model \
  --strategy.type=base \
  --inference.type=sync \
  --device=cpu \
  --fps=30 \
  --duration=10 \
  --task="Pick up the box with both arms and place it in the target area." \
  --return_to_initial_position=false \
  --play_sounds=false
```

This runs the saved ACT checkpoint on CPU for 10 seconds. For GPU inference,
use `--device=cuda`; training uses the separate `--policy.device` option.
`--return_to_initial_position=false` disables automatic return at the end.
The driver's pose, rate and feedback checks still apply to every target.

## Recording gaps and shutdown

The recording command explicitly selects `--robot.command_timeout_action=pause`
because the recorder can save/encode episodes between device calls. Expiration
of a target lease stops new writes; it does not retransmit a cached target.
Follower feedback, mode, motor/gripper enable and error checks continue. The
next supplied action requires fresh feedback and startup alignment on both
sides. Real faults remain latched. Reset intervals remain normal active
teleoperation.

The default policy remains `fault` for teleop, replay and rollout. `Ctrl+C`
ends the application; it is not a hardware emergency stop and does not disable
torque or return the arms home. An already accepted motion can still complete.
See [Runtime behavior](SAFETY.md).

## Software check

```bash
python scripts/validate_native_workflow.py --output-dir /tmp/piper-native-workflow-new
```

This invokes all five real LeRobot executables with mock arms and synthetic RGB
images, records/resumes/reloads a dataset, performs an actual ACT optimizer step,
and executes saved replay/policy actions. It reports software integration, not
physical tracking or learned task quality. Use a new output directory each time.

## Optional native configuration files

The `configs/*.json` files remain available for users who prefer to store these
options in files. LeRobot reads them through its native `--config_path` option.
They are optional and require no separate launcher. Match the ports, camera IDs
and data paths to your installation. Motion presets store `allow_motion=false`,
so motion is explicitly enabled on the command line:

```bash
lerobot-teleoperate --config_path=configs/teleop.json --robot.allow_motion=true
lerobot-record --config_path=configs/record.json --robot.allow_motion=true
lerobot-train --config_path=configs/train_act.json
lerobot-replay --config_path=configs/replay.json --robot.allow_motion=true
lerobot-rollout --config_path=configs/rollout.json --robot.allow_motion=true
```

[Quick start](QUICKSTART_KO.md) · [All native options](ADVANCED_USAGE_KO.md) ·
[Data/API](DATA_AND_API.md) · [Legacy scoped tools](LEGACY_WORKFLOWS.md)
