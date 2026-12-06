# Add PiPER SDK V3 bimanual integration to the community device list

Proposed PR description only; no upstream PR has been submitted.

Repository: [saybeok/lerobot_robot_piper_bimanual](https://github.com/saybeok/lerobot_robot_piper_bimanual).
Python package and import: `lerobot_robot_piper_v3` (version `0.3.0`).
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
- Native RGB multi-episode recording, active unrecorded reset and continuation
  of an existing local LeRobotDataset in a new session.
- Native ACT training and training-state resume through `lerobot-train`.
- Native dataset replay and duration-bounded saved-policy rollout; the example
  disables automatic return to the initial position.
- Explicit motion opt-in, startup pose checks, per-frame freshness validation,
  bounded SDK transport calls and fault latching across both follower arms.
- No automatic role changes, zero calibration, CAN renaming, reset or parking.
- English/Korean usage documentation and a reproducible complete workflow check.

The device registrations are `piper_v3_leader`, `piper_v3_follower`,
`bi_piper_v3_leader` and `bi_piper_v3_follower`. Users teleoperate with native
`lerobot-teleoperate`, record with `lerobot-record`, train with `lerobot-train`,
and execute with `lerobot-replay` or `lerobot-rollout`. The primary examples pass
`--robot.type`, `--teleop.type`, ports, cameras, dataset settings and policy
options directly to those commands. Native `--config_path` files remain an
optional way to store the same settings.

## Verification

The integration pins LeRobot `0.7.0` and PiPER SDK `0.7.0a1`.

- `pytest` covers the controller and SDK adapter, actual SDK VirtualBus
  operations, native LeRobot interfaces, multi-episode data handling, execution
  preflight and error cleanup.
- Policy integration tests train a tiny ACT checkpoint, reload its actual
  saved pre/postprocessors, invoke `select_action`, and dispatch the resulting
  14D physical-unit actions to mock followers. State-only policy execution is
  also exercised with a real LeRobot policy implementation.
- `scripts/validate_native_workflow.py` invokes all five installed, unmodified
  LeRobot CLIs: finite teleop, RGB recording of two episodes with reset, resume
  for a third, actual ACT training, native replay and saved-policy rollout.
- Native data reload verifies 14D actions/states and RGB video. Replay and
  rollout each dispatch five targets to both mock followers. Logs and a JSON
  report are retained by CI.
- Static checks, package build and the complete synthetic workflow are defined
  as repository validation gates. See [VALIDATION.md](VALIDATION.md) for the
  recorded environment and results.

All device endpoints used for these checks were mock or virtual CAN. No real
robot, CAN interface or physical camera was connected. Synthetic smoke data and
a few optimizer steps demonstrate integration, not useful learned behavior.

## Operating scope

Native recording selects an explicit command-gap pause policy, with feedback
monitoring maintained during file-save gaps and renewed startup checks on the
next supplied action. The device cannot distinguish a save from a stalled loop;
this policy applies to any between-call gap. Standard reset remains active
teleoperation. Real feedback/hardware errors remain latched. Active policy inference retains the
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
