# Data and API contract

## Device registration

Distribution/import module: `lerobot_robot_piper_v3`.

| CLI type | Config | Device |
| --- | --- | --- |
| `piper_v3_leader` | `PiperV3LeaderConfig` | `PiperV3Leader` |
| `piper_v3_follower` | `PiperV3FollowerConfig` | `PiperV3Follower` |
| `bi_piper_v3_leader` | `BiPiperV3LeaderConfig` | `BiPiperV3Leader` |
| `bi_piper_v3_follower` | `BiPiperV3FollowerConfig` | `BiPiperV3Follower` |

Config and device live together in `devices.py` and are exported from
`__init__.py`, following LeRobot's auto-discovery rules. Type names are
distinct from existing `piper_leader`/`piper_follower` registrations.

The `lerobot-*` console commands and their common options belong to LeRobot.
The `piper_v3_*` / `bi_piper_v3_*` types and device-specific options are supplied
by this package in the same Python environment. Pass the device types before
`--help` to show their fields. See [CLI options](CLI_REFERENCE_KO.md).
`robot.id` and `teleop.id` are optional in this plugin; the quick start does not
need user calibration IDs because it uses the manufacturer's calibration.

## Exact bimanual order

1. `left.joint_1.pos`
2. `left.joint_2.pos`
3. `left.joint_3.pos`
4. `left.joint_4.pos`
5. `left.joint_5.pos`
6. `left.joint_6.pos`
7. `left.gripper.pos`
8. `right.joint_1.pos`
9. `right.joint_2.pos`
10. `right.joint_3.pos`
11. `right.joint_4.pos`
12. `right.joint_5.pos`
13. `right.joint_6.pos`
14. `right.gripper.pos`

Six joints are in degrees, gripper in opening mm. Single-arm keys omit the
`left.`/`right.` prefix. This mixed-unit contract must be respected by learned
policy normalization and downstream consumers. Percentage-based and radian
datasets require an explicit conversion before use.

## Leader versus follower

Leader action comes from master control messages 155/156/157/159, not slave
position feedback. Leader role is a prerequisite, never set by this plugin.
Follower state comes from real feedback 2A5/2A6/2A7/2A8. The first does not prove
the second physically reached a target. Control/config frames from the leader
are never blindly forwarded.

The controller reads each side in sequence. `max_joint_skew_s` bounds local
receive-time spread, not simultaneous hardware measurements. A common
LeRobot frame index is not a common sensor exposure clock.

In the explicit `event_hold` leader mode, each side independently commits one
complete 155/156/157/159 target and retains it during silence. The returned
action is a requested target, not a newly measured leader pose. The side's
original receive timestamps, snapshot sequence and `quiet_or_offline` state
are available through `teleoperator.input_status`. New bursts are validated
before replacing the cache. See [LEADER_INPUT.md](LEADER_INPUT.md).

## Action recording fidelity

The standard `lerobot-record` command stores both arms and configured cameras
in one dataset. Reset intervals keep teleoperation active but do not add frames.
The record config uses expiring target leases during file-save gaps; renewed
commands must pass fresh feedback and initial-pose checks. Frame timestamps
follow LeRobot's nominal frame-index/FPS convention and are not hardware capture
timestamps. Inspect LeRobot's reported cadence before using the data.

In the inspected LeRobot 0.7.0 `lerobot_record.py`, the recorder logs the
processor's action values rather than `_sent_action` returned by the robot.
Therefore this plugin never performs hidden rate/range clipping in
`send_action()`. Invalid targets cause a fault before target transmission.
Accepted targets are returned in declared feature order. SDK encoding rounds
them to integer millidegrees/micrometres, at most half a least-significant
unit away from the floating target. A future smoothing/rate limiter must
live in a recorder-visible processor or a recorder that stores applied targets.

Master gripper calibration is a declared affine transform in
`get_action()`: `width_mm = raw_width_mm * scale + offset_mm`. It is visible to
the recorder and configurable per side. It does not redefine hardware zero.

## Cameras

Follower config takes a standard `dict[str, CameraConfig]`, shared by the
bimanual device. Distinct camera names produce distinct image features.
Each camera must provide RGB uint8 frames with the declared `(height,width,3)`
shape and nonblocking `read_latest(max_age_ms)` support. The plugin refuses a
blocking base-class fallback. `camera_max_age_ms=250` by default. It does not
guarantee exposure-time alignment among cameras or with CAN feedback.

## Native dataset and policy format

The main workflow uses standard `lerobot-record`, `lerobot-train`,
`lerobot-replay` and `lerobot-rollout`. Native datasets contain LeRobot metadata,
Parquet state/action rows and configured RGB videos. No PiPER-specific sidecar
or checkpoint-preparation step is required by these native commands. Users
must keep the declared named axes, degree/mm units, input mode and camera setup
consistent when recording, appending, training and deploying. Native resume
checks the upstream dataset feature/fps/robot compatibility; it does not add
the legacy semantic-sidecar checks described below.

## Legacy scoped dataset and policy contracts

The retained `piper-v3-record/replay/rollout` development tools use an additional
sidecar contract. The following applies to those tools, not automatically to
standard LeRobot recordings.

LeRobot's `meta/info.json` retains the upstream format. PiPER-specific values
live in `meta/piper_v3_contract.json` so typed metadata readers do not discard
them. The contract includes:

```json
{
  "piper_v3_schema_version": 1,
  "piper_v3_units": {
    "joint_position": "degree",
    "gripper_position": "mm"
  },
  "piper_v3_action_semantics": "absolute_targets"
}
```

The recorder also records data source, dataset identifier and timestamp
semantics. A separate session marker records whether the writer finalized;
an interrupted save requiring inspection cannot be silently resumed. A local
lock prevents two cooperating recorders from writing the same dataset.

The sidecar records `piper_v3_leader_input_semantics` (`continuous_samples` or
`event_target_hold`) and `piper_v3_leader_idle_liveness` (`periodic_frames` or
`unknown`). Repeated held actions are the targets actually sent to the
followers; `observation.state` remains follower feedback. Resume rejects a
change of leader input mode. Older 0.2.0 sidecars without both fields retain
their original continuous semantics and are not silently rewritten.

The execution tools verify ordered names, feature shapes, units and FPS before
connecting to CAN. A policy prepared with `piper-v3-prepare-policy` includes
the dataset contract fingerprint beside its normal LeRobot checkpoint files.
Rollout checks the fingerprint and loads the saved pre/postprocessors, including
normalization, before opening devices. For this legacy path, prepare a new checkpoint again after resuming training.
The native workflow does not require checkpoint preparation.

## Source/API versions

- [PiPER V3 API](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/piper_sdk/interface/piper_interface_v3.py)
- [PiPER inherited interface](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/piper_sdk/interface/piper_interface_v2.py)
- [PiPER transport](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/piper_sdk/hardware_port/can_encapsulation_v0_4_0.py)
- [LeRobot record implementation](https://github.com/huggingface/lerobot/blob/v0.7.0/src/lerobot/scripts/lerobot_record.py)
- [LeRobot camera interface](https://github.com/huggingface/lerobot/blob/v0.7.0/src/lerobot/cameras/camera.py)
- [LeRobot device discovery](https://github.com/huggingface/lerobot/blob/v0.7.0/src/lerobot/utils/import_utils.py)
