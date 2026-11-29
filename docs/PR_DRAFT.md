# Add PiPER SDK V3 bimanual integration to the community device list

Proposed PR description only; no upstream PR has been submitted.

Repository: [saybeok/lerobot_robot_piper_bimanual](https://github.com/saybeok/lerobot_robot_piper_bimanual).
Python package and import: `lerobot_robot_piper_v3` (version `0.2.0`).
The repository and package names intentionally differ; existing CLI and device
type names are unchanged.

## Motivation

Researchers operating two PiPER leader/follower pairs need a consistent action
and observation contract across teleoperation, demonstration recording, training
and policy execution. This independent plugin provides that workflow through
the AgileX PiPER SDK V3 and standard LeRobot interfaces.

The proposed change adds the integration to the community-device documentation
with a link to its maintained repository. Implementation and SDK dependencies
remain in that repository. A listing would not imply official LeRobot hardware
support or manufacturer certification.

## What the integration provides

- Standard single-arm and bimanual Robot/Teleoperator registrations.
- One bimanual process and a documented 14D degree/mm action/state contract.
- RGB multi-episode recording, explicit episode pause/resume and continuation
  of an existing local LeRobotDataset in a new session.
- Native ACT training and training-state resume through `lerobot-train`.
- Checkpoint preparation that binds channel schema, units and fps to model and
  processor files; bounded dataset replay and saved-policy execution.
- Explicit motion opt-in, startup pose checks, per-frame freshness validation,
  bounded SDK transport calls and fault latching across both follower arms.
- No automatic role changes, zero calibration, CAN renaming, reset or parking.
- English/Korean usage documentation and a reproducible complete workflow check.

The device registrations are `piper_v3_leader`, `piper_v3_follower`,
`bi_piper_v3_leader` and `bi_piper_v3_follower`. Users teleoperate with native
`lerobot-teleoperate`, record with `piper-v3-record`, train with `lerobot-train`,
prepare the checkpoint with `piper-v3-prepare-policy`, and execute with
`piper-v3-replay` or `piper-v3-rollout`.

## Verification

The integration pins LeRobot `0.7.0` and PiPER SDK `0.7.0a1`.

- `pytest` covers the controller and SDK adapter, actual SDK VirtualBus
  operations, native LeRobot interfaces, multi-episode data handling, execution
  preflight and error cleanup.
- Policy integration tests train a tiny ACT checkpoint, reload its actual
  saved pre/postprocessors, invoke `select_action`, and dispatch the resulting
  14D physical-unit actions to mock followers. State-only policy execution is
  also exercised with a real LeRobot policy implementation.
- `piper-v3-workflow-smoke` has completed RGB recording of two episodes, dataset
  resume for a third episode, saved-video decoding with PyAV, native ACT
  training for three optimizer steps, and training resume to step four.
- The same workflow prepares the checkpoint and verifies three 14D dispatches
  for dataset replay and another three for policy execution. Per-stage logs,
  stored training-step checks and the final execution report make the run
  reproducible.
- Static checks, package build and the complete synthetic workflow are defined
  as repository validation gates. See [VALIDATION.md](VALIDATION.md) for the
  recorded environment and results.

All device endpoints used for these checks were mock or virtual CAN. No real
robot, CAN interface or physical camera was connected. Synthetic smoke data and
a few optimizer steps demonstrate integration, not useful learned behavior.

## Operating scope

Recording pause/resume is implemented and tested, with feedback monitoring
maintained across episode boundaries. Active policy inference retains the
command watchdog. Startup alignment, finite-value, range and target-rate checks
remain in force during replay and policy execution.

These software checks do not provide a certified stop, collision avoidance or
hardware synchronization. Physical tracking, timing, stopping and policy
performance require measurements on the installed robot system. Disconnecting
the application sends no automatic park or torque-disable command and does not
cancel an already accepted motion.

## AI assistance

Substantial implementation, tests and documentation were developed with
ChatGPT assistance. This draft makes no claim that external human review or
physical qualification has occurred. The submitting contributor must understand
the changes, review the proposed listing and accurately state the verification
scope.
