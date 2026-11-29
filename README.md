# PiPER Bimanual for LeRobot

[![Software checks](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/workflows/test.yml)

Control two PiPER leaders and two followers through four independent CAN
interfaces in a single LeRobot process. The integration uses AgileX PiPER SDK V3
and LeRobot's standard Robot/Teleoperator interfaces, with 14-dimensional
actions and observations for both arms. Single leader/follower pairs are also
supported.

The project targets the full LeRobot workflow: **teleoperation → data collection
→ policy training → dataset replay and policy execution**. The current release
is **0.1.0a1 (alpha)**; the table below distinguishes implemented functionality
from integration and validation still in progress.

[한국어 시작 안내](docs/QUICKSTART_KO.md) · [Safety and limitations](docs/SAFETY.md) ·
[Validation](docs/VALIDATION.md) · [Roadmap](ROADMAP.md)

| Reference | Name |
| --- | --- |
| Repository | [saybeok/lerobot_robot_piper_bimanual](https://github.com/saybeok/lerobot_robot_piper_bimanual) |
| Python package / import | `lerobot_robot_piper_v3` |
| Single-arm device types | `piper_v3_leader`, `piper_v3_follower` |
| Bimanual device types | `bi_piper_v3_leader`, `bi_piper_v3_follower` |

## Current scope — 0.1.0a1

| Capability | Status |
| --- | --- |
| Single leader and follower | Implemented, mock tested |
| Two leaders + two followers in one LeRobot process | Implemented, mock tested |
| Standard `lerobot-teleoperate` device discovery | Tested with LeRobot 0.7.0 |
| 14-dimensional action and observation state | Tested through native record + reload |
| Optional RGB cameras | Implemented; software contract tested, physical camera capture untested |
| Official V3 command encoding | Tested with the real SDK and python-can VirtualBus |
| Physical teleoperation and recording | Not yet validated with this plugin |
| Policy training | Integration goal; training recipes and model compatibility not yet validated |
| Dataset replay and policy execution | Integration goal; end-to-end operation not yet validated |
| Physical robot latency, collision avoidance, emergency stop | Not validated or provided |
| Roles, CAN renaming, zero calibration, automatic parking | Intentionally outside runtime control |

The SDK command adapter is pinned to `piper_sdk==0.7.0a1`; LeRobot is pinned to
`0.7.0`. Use Python 3.12 on Linux. See [Validation](docs/VALIDATION.md) for the
tested dependency set and [Data and API](docs/DATA_AND_API.md) for interface details.

## Install in a separate environment

Clone the source repository and enter its directory:

```bash
git clone https://github.com/saybeok/lerobot_robot_piper_bimanual.git
cd lerobot_robot_piper_bimanual
conda create -n piper_v3_plugin python=3.12 -y
conda activate piper_v3_plugin
python -m pip install --upgrade pip
python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e ".[cli,dev]"
```

If using a source ZIP instead, run the installation commands from its extracted
directory containing `pyproject.toml`.

The CPU PyTorch command supports teleoperation and recording. For GPU training,
install a PyTorch build compatible with the GPU driver in a dedicated training
environment. The SDK is prerelease software and is selected by an exact version.
On Ubuntu, `iproute2` and `can-utils` are needed for physical CAN inspection;
install compiler/Python development headers if a dependency requires building.

## First run: no hardware

```bash
piper-v3-check --mock
piper-v3-mock-demo --seconds 2 --fps 30
python -m pytest -q
```

All mock results are synthetic. No CAN interface is opened. The finite demo
uses a small sinusoidal mock target; native LeRobot smoke tests use static mock
targets. Neither models physical dynamics.

## Read-only hardware inspection

Stop all other robot control programs before opening the same ports.

```bash
piper-v3-check
```

Default four-CAN mapping:

| Logical side | Leader | Follower |
| --- | --- | --- |
| `left` (pair 1) | `can_leader1` | `can_follower1` |
| `right` (pair 2) | `can_leader2` | `can_follower2` |

`left` and `right` are logical channel labels. Verify their physical mapping.
Four independent CAN buses must already be UP at 1 Mbps. This program does not
rename ports, change roles, enable torque, move, reset or calibrate arms.

A leader must publish `0x155`, `0x156`, `0x157`, `0x159`; a follower must publish
`0x2A1`, `0x2A5..0x2A8`, `0x261..0x266`. Each message family is monitored
individually. Aggregate FPS is not used as a connection acceptance criterion.

## One-process bimanual teleoperation

**Real motion.** Only after physical acceptance and reading `docs/SAFETY.md`:
clear the workspace, have the hardware stopping procedure available, ensure
followers are in CAN control, and manually align both leader/follower pairs.
Do not force a powered joint. Ensure gripper software calibration is measured.

```bash
lerobot-teleoperate \
    --robot.type=bi_piper_v3_follower \
    --robot.id=piper_followers \
    --robot.left_port=can_follower1 \
    --robot.right_port=can_follower2 \
    --robot.allow_motion=true \
    --teleop.type=bi_piper_v3_leader \
    --teleop.id=piper_leaders \
    --teleop.left_port=can_leader1 \
    --teleop.right_port=can_leader2 \
    --fps=30
```

Both pairs share one bimanual robot, one bimanual teleoperator and a single
control loop. CAN writes still occur sequentially, not atomically or at a shared
hardware clock. `connect()` is read-only; the first valid `send_action()` may
change mode/enable motors and send targets because `allow_motion=true` was
explicitly selected. No implicit return to zero is performed.

`Ctrl+C` ends the application and closes connections. It does not cancel an
already accepted target, disable torque, park, or constitute an emergency stop.

The analogous single-arm types are `piper_v3_leader` and `piper_v3_follower`,
with `--teleop.port` and `--robot.port` respectively.

## Record one bimanual episode

After teleoperation has been accepted on hardware:

```bash
lerobot-record \
    --robot.type=bi_piper_v3_follower \
    --robot.id=piper_followers \
    --robot.left_port=can_follower1 \
    --robot.right_port=can_follower2 \
    --robot.allow_motion=true \
    --teleop.type=bi_piper_v3_leader \
    --teleop.id=piper_leaders \
    --teleop.left_port=can_leader1 \
    --teleop.right_port=can_leader2 \
    --dataset.repo_id=local/piper_bimanual_trial \
    --dataset.root=./local_data/piper_bimanual_trial \
    --dataset.single_task="Move the object with both arms" \
    --dataset.num_episodes=1 \
    --dataset.episode_time_s=20 \
    --dataset.reset_time_s=0 \
    --dataset.fps=30 \
    --dataset.push_to_hub=false \
    --dataset.no_stamp=true \
    --play_sounds=false \
    --display_data=false
```

Use a new `dataset.root` for each trial. Data remains local. This initial release
qualifies single-episode sessions: saving or waiting between episodes may trip
the command watchdog, and automatic rearming is not supported. Multi-episode
pause/resume needs a deliberate lifecycle integration before use.

Add a physically validated camera, for example:

```text
--robot.cameras='{"front":{"type":"opencv","index_or_path":0,"width":640,"height":480,"fps":30}}'
```

Only RGB camera implementations with nonblocking `read_latest(max_age_ms=...)`
are supported. Camera failure/staleness ends this robot session. Exposure/CAN
timestamps are not hardware synchronized. Camera-enabled recording and model
training/replay on physical arms remain outside the verified scope.

## Data contract

The 14 feature keys have fixed order: six left joints, left gripper, six right
joints, right gripper. For example `left.joint_1.pos`, `left.gripper.pos`, and
`right.joint_6.pos`.

| Channels | Public unit | SDK encoding |
| --- | --- | --- |
| J1..J6 per arm | degrees | integer millidegrees |
| Gripper per arm | opening width in millimetres | integer micrometres |

No normalized percentage conversion is applied. Gripper angle mode is rejected.
Recorded state is feedback; recorded action is the validated requested target,
not evidence of physical attainment. Encoding rounds to 0.001 degree/mm.
LeRobot 0.7.0 records pre-`send_action` actions, so this plugin **rejects** targets
outside its envelope instead of silently clipping them and corrupting the
action/command relationship. See `docs/DATA_AND_API.md` for the full contract.

## Defaults and limits

The SDK runs MOVE J position/velocity mode (`0x00`), not high-follow `0xAD`.
Defaults are a 20% SDK speed ratio, 30 degrees/s maximum target change,
40 mm/s gripper target change, 5 degree/mm startup mismatch, 15 degree/mm
tracking mismatch, 250 ms freshness/command deadlines, and 50 ms joint receive
skew. These are software envelopes, not certified speed or collision limits.
Declared joint bounds must be checked against the actual model and mounting.

If a follower remains in teaching mode after recording has stopped, optional
`--robot.allow_mode_transition=true` enables the explicitly checked
`STANDBY -> CAN_CTRL` sequence. Active recording/playback is rejected. Follow
the manufacturer's posture requirements before permitting a mode transition.
The plugin never changes a leader's mode or Master/Slave roles.

## Development

```bash
ruff check src tests
ruff format --check src tests
python -m pytest -q
python -m build
```

See [Contributing](CONTRIBUTING.md), [Attribution](NOTICE) and the
[Contribution plan](docs/CONTRIBUTION_PLAN.md) for review and contribution guidance.

Upstream sources:

- [LeRobot plugin guide](https://huggingface.co/docs/lerobot/main/integrate_hardware)
- [LeRobot third-party devices](https://huggingface.co/docs/lerobot/main/third_party_robots)
- [PiPER SDK 0.7.0a1](https://github.com/agilexrobotics/piper_sdk/tree/0.7.0a1)
- [Official direct CAN teleoperation](https://github.com/agilexrobotics/piper_sdk/blob/0.7.0a1/assets/double_piper.MD)

Apache-2.0 for this package; upstream dependencies retain their own licenses.
