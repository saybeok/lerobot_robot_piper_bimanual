# PiPER Bimanual for LeRobot

[![Software checks](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/workflows/test.yml)

Control two PiPER leaders and two followers through four independent CAN
interfaces in one LeRobot process. Record RGB demonstrations, continue a dataset
across sessions, train with LeRobot, replay an episode, and execute a saved policy.

The integration uses AgileX PiPER SDK V3, standard LeRobot Robot/Teleoperator
interfaces, and LeRobotDataset storage. Each arm contributes six joint angles
and one gripper opening, giving a fixed 14-dimensional action/state contract.
Single leader/follower pairs use the same controller and workflow commands.

[Linux 기준 설치](docs/LINUX_STANDARD_KO.md) · [한국어 사용 안내](docs/QUICKSTART_KO.md) ·
[공식 참고자료](docs/REFERENCES_KO.md) ·
[Workflow commands](docs/WORKFLOWS.md) ·
[Operation and stopping](docs/SAFETY.md) · [Test results](docs/VALIDATION.md)

## Linux reference setup

The project's reference deployment targets **Ubuntu 22.04 LTS x86_64, Python
3.12 and four independent 1 Mbps SocketCAN interfaces**. Start with the
[Linux setup guide](docs/LINUX_STANDARD_KO.md) on a new computer. It covers a
pinned code revision, software checks, persistent CAN names and activation,
camera identification, and an [installation record](docs/INSTALLATION_RECORD_KO.md).
Then follow the Korean usage guide for single-process bimanual teleoperation,
RGB recording, ACT training, episode replay and saved-policy execution.

The reference code is version **0.2.1** at
[`98575a9`](https://github.com/saybeok/lerobot_robot_piper_bimanual/tree/98575a93db9084b6fe253ee6b1fcc32c3dadbd0a).
Its [software CI passed](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/runs/47022074367).
CI runs on `ubuntu-latest`; record the actual installed OS and robot results
separately. ROS 2 is not required for this LeRobot workflow.

## Commands

| Task | Command | Behavior |
| --- | --- | --- |
| Inspect four CAN channels | `piper-v3-check` | Read feedback without enabling motors |
| Teleoperate | `lerobot-teleoperate` | Native LeRobot loop using registered PiPER devices |
| Record demonstrations | `piper-v3-record` | Multiple episodes, RGB video, explicit episode pause, local dataset resume |
| Train a policy | `lerobot-train` | Native LeRobot training and saved policy processors |
| Prepare a checkpoint | `piper-v3-prepare-policy` | Bind the dataset schema and checkpoint hashes for execution |
| Replay a demonstration | `piper-v3-replay` | Episode and feature validation, bounded playback |
| Execute a policy | `piper-v3-rollout` | Load saved pre/postprocessors, validate dataset contract, run bounded inference |
| Check the complete software workflow | `piper-v3-workflow-smoke` | Synthetic recording through training, replay and policy execution |

The recording/execution commands add PiPER session handling around LeRobot
APIs. Datasets and checkpoints stay in standard LeRobot formats.

## Install

Use Ubuntu 22.04 LTS, Python 3.12, LeRobot 0.7.0, and PiPER SDK 0.7.0a1. The SDK version
is pinned because the transport adapter uses its exact command and thread APIs.
The following installs the reference code; read the Linux setup guide for a
new PC's system packages and CAN preparation.

```bash
git clone https://github.com/saybeok/lerobot_robot_piper_bimanual.git
cd lerobot_robot_piper_bimanual
git checkout --detach 98575a93db9084b6fe253ee6b1fcc32c3dadbd0a
conda create -n piper_v3_plugin python=3.12 -y
conda activate piper_v3_plugin
python -m pip install --upgrade pip
python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
python -m pip install "python-can==4.6.1"
python -m pip install -e ".[cli,training,dev]"
```

The command above selects CPU PyTorch. For GPU training, install the PyTorch
build appropriate to the GPU driver instead. Ubuntu `iproute2` and `can-utils`
provide physical CAN inspection; use compiler/Python development headers if a
dependency needs a local build. A source ZIP can also be installed from the
folder containing `pyproject.toml`.
The Linux onboarding documents were added after the reference code commit;
read those documents on GitHub when using the pinned checkout. Capture installed
versions because PyTorch and all transitive dependencies are not fully locked.

| Reference | Name |
| --- | --- |
| Python package / import | `lerobot_robot_piper_v3` |
| Single-arm device types | `piper_v3_leader`, `piper_v3_follower` |
| Bimanual device types | `bi_piper_v3_leader`, `bi_piper_v3_follower` |

## Check the installation

```bash
piper-v3-check --mock --leader-input-mode event_hold
piper-v3-mock-demo --seconds 2 --fps 30
piper-v3-workflow-smoke --output-dir ./test-output/workflow-check
```

Use a new output directory. The complete check records two RGB-video episodes,
adds a third episode in a new session, reloads the videos with PyAV, runs three
real ACT optimizer steps through `lerobot-train`, resumes for a fourth step,
then replays data and executes the saved checkpoint on mock devices. Reports
and step logs are saved locally.
It uses synthetic images/positions and never opens real CAN or camera devices.
The tiny checkpoint exercises the software pipeline; task learning requires
representative physical demonstrations and a suitable training run.

## Connect the hardware

Stop other control programs using the same interfaces, then inspect feedback:

```bash
ip -br link show type can
piper-v3-check --leader-input-mode event_hold --timeout 30
```

| Logical side | Leader | Follower |
| --- | --- | --- |
| left / pair 1 | `can_leader1` | `can_follower1` |
| right / pair 2 | `can_leader2` | `can_follower2` |

Verify physical labels. Four independent buses must already be UP at 1 Mbps.
A leader publishes `0x155`, `0x156`, `0x157`, `0x159`; a follower publishes
`0x2A1`, `0x2A5..0x2A8`, `0x261..0x266`. The program checks individual message
ages. Port inspection does not rename CAN interfaces, change roles or calibrate
zeros. Follow the [commissioning procedure](docs/HARDWARE_ACCEPTANCE.md) when
installing on a robot system.

Some PiPER masters stop sending targets while stationary. After the check says
its receive paths are open, move each supported leader slightly, one at a time,
to provide an initial input event. The check sends no follower motion. Its
`quiet_or_offline` result means a previously received target is available but
current source liveness is unknown; silence alone cannot identify disconnection.
See [Leader input modes](docs/LEADER_INPUT.md).

## Teleoperate both pairs

Align each leader with its follower before the first target. Clear the work
area and have the hardware stopping procedure available. The following command
permits motor activation and real motion:

```bash
lerobot-teleoperate \
    --robot.type=bi_piper_v3_follower \
    --robot.left_port=can_follower1 \
    --robot.right_port=can_follower2 \
    --robot.allow_motion=true \
    --teleop.type=bi_piper_v3_leader \
    --teleop.left_port=can_leader1 \
    --teleop.right_port=can_leader2 \
    --teleop.leader_input_mode=event_hold \
    --teleop.connect_timeout_s=60 \
    --fps=30
```

`connect()` reads feedback. The first accepted `send_action()` checks both
poses, selects the permitted control mode, enables motors and sends targets.
CAN writes are sequential, without a shared hardware clock or atomic delivery.

The explicit `event_hold` option accepts a complete fresh four-frame target
from each leader, then retains that last requested target during silence. Both
leaders must provide an initial event within the configured 60 seconds; they
can do so at different times. Newly received bursts still undergo age, order,
coherence and value checks. Follower feedback, command deadlines, tracking and
target-rate checks remain active. The default `continuous` mode retains the
original requirement for a periodic leader stream.

A follower in stopped teaching mode can use `--robot.allow_mode_transition=true`
to request the checked `STANDBY -> CAN_CTRL` transition. Active recording or
playback is rejected. Use the manufacturer's posture requirements for a mode
change. Leaders' modes and Master/Slave roles are never changed by the runtime.

**Stopping:** `Ctrl+C` closes the application. It does not cancel a previously
accepted motion, remove torque or park the arm. Use the manufacturer's hardware
stop procedure when physical stopping is required.

## Record, train and execute

[Workflow commands](docs/WORKFLOWS.md) gives complete commands for:

1. Multiple episodes with an RGB camera.
2. Appending episodes to an existing local dataset.
3. Training ACT and continuing from a training checkpoint.
4. Replaying a selected episode.
5. Loading the saved policy and its normalization processors for inference.

`piper-v3-record` explicitly pauses target delivery before saving or waiting
between episodes. Feedback monitoring remains active. Resume checks the current
poses again and cannot clear an existing fault. The pause does not change motor
torque or serve as a physical stop. Faults require inspecting the cause and
starting a fresh control session.

The ordinary `lerobot-record` command also recognizes these device types, but
its generic lifecycle has no PiPER pause/resume calls. Use `piper-v3-record` for
multi-episode sessions so saving and reset intervals are handled explicitly.

## Data and motion contract

| Channels | Public unit | SDK encoding |
| --- | --- | --- |
| J1..J6 for each arm | degrees | integer millidegrees |
| Gripper opening for each arm | millimetres | integer micrometres |

Feature order is left J1..J6, left gripper, right J1..J6, right gripper.
Examples are `left.joint_1.pos`, `left.gripper.pos`, `right.joint_6.pos`.
Datasets carry explicit units and absolute-target semantics; replay and policy
execution check names, shapes and units before sending commands. Recorded state
is feedback, while action is the requested target. It does not certify that a
physical arm reached that target. Encoding rounds to 0.001 degree/mm.

RGB observations use camera names from the dataset. Use the same names and
image shapes during policy execution. Camera frames, CAN feedback and policy
outputs have host timing; this does not provide hardware exposure synchronization.
Grippers use width mode. Apply measured `gripper_scale` / `gripper_offset_mm`
values explicitly when raw leader coordinates differ from the physical opening.

The controller rejects out-of-range or excessive-rate actions; it does not
silently clip the recorded request. Defaults include a 20% SDK speed ratio in
MOVE J position/velocity mode (`0x00`), a 30 degrees/s target-rate limit, a
40 mm/s gripper target-rate limit, 5 degree/mm startup mismatch, 15 degree/mm
tracking mismatch, 250 ms message/command deadlines and 50 ms joint receive
skew. Set limits for the actual robot model and task. These checks do not
provide collision avoidance, gravity support or a safety-rated stop.

## Development

```bash
ruff check src tests
ruff format --check src tests
python -m pytest -q
piper-v3-workflow-smoke --output-dir ./test-output/workflow-regression
python -m build
```

GitHub Actions runs the software tests, complete synthetic workflow and package
build. [Validation](docs/VALIDATION.md) records the execution environment and
results. [Contributing](CONTRIBUTING.md) and [NOTICE](NOTICE) describe review,
licensing and development attribution.

## Official upstream references

| Maintainer | Official reference | Role in this setup |
| --- | --- | --- |
| AgileX Robotics | [PiPER SDK 0.7.0a1](https://github.com/agilexrobotics/piper_sdk/tree/0.7.0a1) | CAN transport and robot commands |
| AgileX Robotics | [V3 API](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/assets/V3/INTERFACE_V3.MD) and [V3 examples](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/piper_sdk/demo/V3/README.MD) | Status, joint/gripper control, modes and role APIs |
| Hugging Face | [LeRobot v0.7.0](https://github.com/huggingface/lerobot/tree/v0.7.0) | Hardware interfaces, cameras, datasets and policy training |

The [official reference index](docs/REFERENCES_KO.md) links the versioned CAN,
master/slave, camera, dataset and ACT documentation, with notes on how each
applies to this four-interface setup. It also lists AgileX's pyAgxArm and
ROS 2 paths for separate integration work. This package implements the
bimanual and session integration on top of the SDK and LeRobot.

Apache-2.0 for this package; dependencies retain their own licenses.
