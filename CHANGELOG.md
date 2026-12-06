# Changelog

## 0.3.0 - 2026-12-06

Use the native LeRobot commands throughout the public workflow:
`lerobot-teleoperate`, `lerobot-record`, `lerobot-train`, `lerobot-replay` and
`lerobot-rollout`. Remove the recently introduced `piper-v3` facade and profile
format. Existing scoped diagnostic/execution tools remain for compatibility.

- Add ready-to-edit native JSON configs for four CAN interfaces, RGB recording,
  ACT training, episode replay and bounded policy rollout. Default live motion
  stays disabled until explicitly requested. Rollout automatic return is disabled.
- Integrate unmodified native recording through the explicit
  `command_timeout_action=pause` option: expired leases stop new writes, preserve
  feedback/mode/enable monitoring and require fresh startup alignment on a new
  action. Real faults and slow paired writes still latch; default behavior is
  `fault`. Standard reset intervals continue teleoperation without recording.
- Accept native zero-dimensional Torch replay scalars while rejecting vectors,
  arrays, boolean/complex/non-finite targets and preserving physical-unit limits.
- Replace facade examples and CI with actual native CLI record/resume/train/
  replay/rollout checks. Keep first-time Linux/CAN setup helpers.
- Simplify Korean installation and usage documentation around the standard
  commands; retain official manufacturer and LeRobot references.

## 0.2.2 - 2026-12-06

Added Ubuntu installation/CAN assignment helpers and a saved-profile command
facade. Version 0.3.0 keeps the installation helpers and replaces the facade with
standard LeRobot configuration files and executables.

## 0.2.1 - 2026-12-03

Corrects the assumption that every PiPER master publishes periodic targets
while stationary. Installation logs and the SDK collaborator's explanation in
[issue #112](https://github.com/agilexrobotics/piper_sdk/issues/112#issuecomment-4515586181)
show that master input can become silent between movements.

- Add explicit `leader_input_mode=event_hold`: accept complete fresh per-arm
  target events and retain the last requested target during silence. Preserve
  original receive timestamps and report `quiet_or_offline` without claiming
  a silent source is connected. The original `continuous` mode remains available
  and is the configuration default.
- Validate complete four-frame updates, bounded partial bursts, per-ID time
  order and payload integrity. Independent leaders need not publish at the
  same time. Follower freshness, tracking, mode/enable, command deadlines and
  per-command target-rate guards are unchanged.
- Open all read-only diagnostic receive paths before waiting, show progress,
  report event input state, and close paths on interruption.
- Record input semantics in the dataset sidecar and reject mode-changing
  append sessions while preserving legacy 0.2.0 continuous datasets.
- Add regression tests for silent leaders, independent updates, partial and
  invalid bursts, transport faults, unchanged follower guards, real LeRobot
  recording and actual SDK VirtualBus reception. Exercise event-hold data in
  the complete RGB record/train/replay/rollout workflow.
- Update installation commands with an explicit input mode and a bounded
  60-second wait for both initial leader targets.

## 0.2.0 - 2026-11-29

Adds a complete local demonstration-to-policy workflow for the single-arm and
bimanual PiPER V3 LeRobot devices.

### Added

- `piper-v3-record`: multiple episodes, RGB video, and appending episodes to a
  finalized local LeRobotDataset in a new session.
- Explicit recording pause/resume. Saving and reset intervals pause target
  delivery while feedback monitoring continues; the next episode checks pose
  alignment again.
- Native `lerobot-train` ACT training and training-checkpoint resume examples.
- `piper-v3-prepare-policy`: binds the finalized training dataset's channel
  schema, units and fps to the saved model and processor files with SHA-256
  checks. Native ACT does not store named action channels, so this contract is
  required before execution.
- `piper-v3-replay`: validates the entire selected episode before opening
  hardware, then replays it with explicit frame and duration bounds. It checks
  channel order, timestamps, finite values, physical-unit ranges and target
  changes without decoding recorded video during playback.
- `piper-v3-rollout`: loads the actual pretrained LeRobot policy and its saved
  pre/postprocessors, validates the dataset/checkpoint contract, and dispatches
  physical-unit actions through the existing controller guards.
- A deterministic RGB mock camera and `piper-v3-workflow-smoke`, which exercises
  recording, dataset resume, video reload, ACT training, training resume,
  checkpoint preparation, replay and policy execution using local files.

### Changed

- Dataset-specific units, absolute-target semantics and source labels are kept
  in `meta/piper_v3_contract.json`, preserving them across upstream metadata
  loading and dataset resume.
- Recording pause/resume cannot clear an existing fault or silently change
  control mode, motor torque or robot roles. Active policy inference retains
  the command deadline; slow inference fails instead of extending it.
- Replay and rollout begin their regular cadence after the first accepted
  target, allowing the separately bounded initial enable sequence to complete.
- English/Korean workflow documentation and contribution materials cover the
  complete 0.2.0 command path.

### Verification

- Automated tests cover controller/SDK failures, dataset lifecycle, episode
  preflight, checkpoint integrity, real policy inference and device cleanup.
- The complete workflow smoke test recorded two RGB-video episodes, appended a
  third, decoded the stored video with PyAV, trained ACT for three optimizer
  steps, resumed to step four, and ran both replay and policy execution for
  three 14D dispatches on mock devices.
- Additional integration tests train a tiny ACT checkpoint and exercise its
  saved normalization processors through mock dispatch. A real LeRobot
  state-only policy is also loaded and executed in the tests.
- No physical robot, CAN interface or camera was connected for these checks.
  Results establish the software workflow, not physical tracking, stopping,
  camera synchronization or learned-task performance. See
  [Validation](docs/VALIDATION.md) for the environment and recorded gates.

## 0.1.0a1 - 2026-11-29

Introduced the independent PiPER V3 single-arm and bimanual LeRobot devices,
official SDK command encoding, per-CAN-frame telemetry validation, checked SDK
transport, explicit motion/mode controls and startup pose checks. Included
one-process bimanual teleoperation, the 14D degree/mm action/state contract,
initial mock/VirtualBus/LeRobot tests, and English/Korean setup documentation.
