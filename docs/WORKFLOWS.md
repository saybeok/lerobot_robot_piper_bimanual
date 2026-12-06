# Standard LeRobot workflow

The primary workflow uses LeRobot's installed, unmodified console commands.
This package registers PiPER single-arm and bimanual robot/teleoperator types.
The JSON files are standard `--config_path` files, not a separate profile format.

Run from the repository after installation and CAN/camera setup:

```bash
lerobot-teleoperate --config_path configs/teleop.json --robot.allow_motion=true
lerobot-record --config_path configs/record.json --robot.allow_motion=true
lerobot-train --config_path configs/train_act.json
```

Recording combines both arms' 14D actions and state with camera frames in one
LeRobotDataset. Default files use `local/demo01`, `local_data/demo01`, 30 FPS,
20-second episodes and 10-second reset intervals. Upload is disabled. During the
upstream recorder reset phase, **teleoperation stays active** without saving frames.

Append episodes using the same settings:

```bash
lerobot-record --config_path configs/record.json --robot.allow_motion=true --resume=true --dataset.num_episodes=5
```

The episode count is the number to add. Set a new dataset identifier and root
for a new task. The native recorder stores its normal metadata and does not
create the legacy PiPER-specific sidecar files.

After checking the initial pose and matching dataset/robot configuration:

```bash
lerobot-replay --config_path configs/replay.json --robot.allow_motion=true
lerobot-rollout --config_path configs/rollout.json --robot.allow_motion=true
```

Replay selects episode 0 by default. Rollout runs the saved ACT checkpoint for
10 seconds and explicitly sets `return_to_initial_position=false`. Both are
physical-control commands. Training itself does not connect to hardware.

## Recording gaps

`configs/record.json` selects `robot.command_timeout_action=pause` because the
native recorder can save/encode episodes between device calls. Expiration of a
target lease stops new writes; it does not retransmit a cached target. Follower
feedback, mode, motor/gripper enable and error checks continue. The next supplied
action requires fresh feedback and startup alignment on both sides. Real faults
remain latched. Reset intervals remain normal active teleoperation.

The default policy remains `fault` for teleop, replay and rollout. The native
LeRobot package is not patched or shadowed. See [Runtime behavior](SAFETY.md).

## Software check

```bash
python scripts/validate_native_workflow.py --output-dir /tmp/piper-native-workflow-new
```

This invokes all five real LeRobot executables with mock arms and synthetic RGB
images, records/resumes/reloads a dataset, performs an actual ACT optimizer step,
and executes saved replay/policy actions. It reports software integration, not
physical tracking or learned task quality. Use a new output directory each time.

[Quick start](QUICKSTART_KO.md) · [All native options](ADVANCED_USAGE_KO.md) ·
[Data/API](DATA_AND_API.md) · [Legacy scoped tools](LEGACY_WORKFLOWS.md)
