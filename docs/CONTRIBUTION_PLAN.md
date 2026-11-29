# Contribution package: 0.2.0

This package integrates one or two PiPER leader/follower pairs with LeRobot and
provides the local workflow from RGB demonstrations to trained-policy execution.
The implementation remains in its own repository; the proposed upstream
contribution is a community-device documentation entry.

| Reference | Value |
| --- | --- |
| Repository | [saybeok/lerobot_robot_piper_bimanual](https://github.com/saybeok/lerobot_robot_piper_bimanual) |
| Distribution / import | `lerobot_robot_piper_v3` |
| Package version | `0.2.0` |
| Pinned integrations | LeRobot `0.7.0`, PiPER SDK `0.7.0a1` |
| Bimanual contract | Left J1..J6 + gripper, then right J1..J6 + gripper; degrees/mm |

## Implemented contribution

The plugin registers standard single-arm and bimanual Robot/Teleoperator types.
Its SDK adapter uses the official AgileX V3 writer with a version-specific
transport wrapper, while a separate CAN observer validates each required
feedback frame. Motion requires explicit opt-in and passes startup alignment,
freshness, range, target-rate and tracking checks.

The workflow uses standard LeRobot datasets and checkpoints:

| Stage | Entry point | Implemented behavior |
| --- | --- | --- |
| Inspect | `piper-v3-check` | Read-only per-frame feedback checks |
| Teleoperate | `lerobot-teleoperate` | Both leader/follower pairs in one process |
| Record / resume | `piper-v3-record` | RGB video, multiple episodes, explicit episode pause, local dataset resume |
| Train / resume | `lerobot-train` | Native ACT training and saved training-state resume |
| Prepare policy | `piper-v3-prepare-policy` | Canonical channel/unit schema and checkpoint/processor hashes |
| Replay | `piper-v3-replay` | Complete episode preflight and bounded target dispatch |
| Run policy | `piper-v3-rollout` | Saved policy processors, checked observations/actions and bounded inference |

[WORKFLOWS.md](WORKFLOWS.md) contains the command sequence.
`examples/train_act.sh` runs native ACT training and then prepares the resulting
checkpoint. Dataset and checkpoint sidecars preserve the PiPER unit/order
contract without altering upstream file formats.

## Reproducible evidence

The repository defines these local software gates:

```bash
ruff check src tests
ruff format --check src tests
python -m pytest -q
piper-v3-workflow-smoke --output-dir ./test-output/contribution-check
python -m build
```

Use a new output directory for each workflow run. The pytest suite exercises
controller faults, the actual SDK on virtual CAN, native LeRobot device
integration, dataset lifecycle, execution contracts and cleanup. Its policy
tests include a trained tiny ACT checkpoint loaded through real saved
pre/postprocessors and a state-only LeRobot policy.

The complete workflow smoke run has been executed: two RGB-video episodes were
recorded, a third was appended in a separate session, and the saved videos were
reloaded with PyAV. Native `lerobot-train` performed three ACT optimizer steps
and resumed to step four. The prepared checkpoint then ran through replay and
policy execution, each dispatching three 14D actions to mock followers. The
workflow checks stored training-step metadata and execution reports, and saves
stage logs with its report.

These executions used synthetic images/positions and opened no real CAN
interface, robot or physical camera. They establish working software paths;
they do not measure physical latency, stopping, camera synchronization or
learned-task success. [VALIDATION.md](VALIDATION.md) records the precise evidence.

## Upstream change scope

The proposed PR adds a concise entry to LeRobot's Third-Party Robots &
Teleoperators documentation, linking this repository and its supported device
types. Robot-specific control, SDK dependencies and workflow commands remain
maintained here. A community listing would not imply manufacturer endorsement,
official LeRobot hardware support or certification.

[PR_DRAFT.md](PR_DRAFT.md) supplies a proposed description. It is an authoring
document; no upstream issue or pull request has been submitted as part of this
work. Separately scoped SDK example fixes can be proposed independently with
their own reproduction and attribution.

## Contributor review

Review the control state machine, physical units, configured limits, transport
wrapper, pause/resume behavior, policy contract and cleanup semantics. Software
pause and disconnect do not promise physical stopping or gravity support;
machine commissioning is documented in
[HARDWARE_ACCEPTANCE.md](HARDWARE_ACCEPTANCE.md).

Substantial implementation, test and documentation work used ChatGPT assistance.
The PR draft discloses that assistance. The submitting contributor is responsible
for understanding the changes and accurately describing review and hardware
evidence; this package does not assert that external human review or physical
qualification has occurred.

## Suggested repository description

Independent PiPER SDK V3 integration for LeRobot: single-arm and one-process
bimanual teleoperation, RGB multi-episode recording and resume, native ACT
training, checked replay and policy execution, with a fixed degree/mm contract
and reproducible hardware-free workflow tests.

## Upstream references

- https://huggingface.co/docs/lerobot/main/integrate_hardware
- https://huggingface.co/docs/lerobot/main/third_party_robots
- https://github.com/huggingface/lerobot/blob/v0.7.0/CONTRIBUTING.md
- https://github.com/huggingface/lerobot/blob/main/AI_POLICY.md
