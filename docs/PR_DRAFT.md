# Draft: add PiPER SDK V3 bimanual integration to the community device list

Draft only; no upstream PR has been submitted. Review the claims before posting.

Repository: [saybeok/lerobot_robot_piper_bimanual](https://github.com/saybeok/lerobot_robot_piper_bimanual).
Python package and import: `lerobot_robot_piper_v3` (version `0.1.0a1`).
The repository and package names intentionally differ; existing CLI and device
type names are unchanged.

## Motivation

This independent package connects one or two PiPER leader/follower pairs to
LeRobot through the official AgileX SDK V3. The intended contribution is a
community-device listing, with implementation maintained in its own repository.
This listing would not imply official hardware support or manufacturer certification.

## What the integration provides

- Standard single-arm and bimanual Robot/Teleoperator registrations.
- One bimanual process and a documented 14D degree/mm action/state contract.
- Explicit motion opt-in, startup pose checks, per-frame freshness validation,
  bounded SDK transport calls and fault latching across both follower arms.
- No automatic role changes, zero calibration, CAN renaming, reset or parking.
- English/Korean documentation and source-level failure-path tests.

## Evidence

- LeRobot 0.7.0 and PiPER SDK 0.7.0a1.
- Offline unit/integration and actual SDK VirtualBus checks: see VALIDATION.md.
- Native LeRobot mock teleoperate and local single-episode record/reload:
  60 frames, action/state each shaped (60,14).
- Physical hardware and camera validation: **not yet performed for this plugin**.

## Limitations

Software guardrails are not a certified robot stop or collision prevention.
The initial recording scope is one episode per session. Physical timing,
multi-episode pause/resume, camera synchronization and physical policy replay
require separate qualification.

## AI assistance

Substantial implementation, tests and documentation were developed with
ChatGPT assistance. Human review and physical qualification are pending in
this draft and must be completed and accurately described before submission
as a validated hardware integration.
