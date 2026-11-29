# PiPER Bimanual LeRobot Roadmap

## Goal

Provide a complete PiPER workflow through LeRobot: teleoperation, dataset
collection, policy training, dataset replay, and learned-policy execution.
The integration uses standard LeRobot interfaces and dataset formats. LeRobot
provides the training and policy infrastructure; this project provides PiPER
device support, configuration, examples, and integration tests.

## Workflow milestones

| Area | Current implementation | Completion evidence |
| --- | --- | --- |
| Device setup | Four named CAN ports, read-only inspection, single and bimanual device types | Reproducible setup on the target Ubuntu PC, verified physical port mapping and firmware |
| Teleoperation | One-process bimanual control, degree/mm units, startup alignment and feedback checks | Physical single-pair and dual-pair tracking, gripper mapping, measured latency and documented stop behavior |
| Data collection | Native LeRobot recording and reload verified with one synthetic 14D episode | Multi-episode capture, pause/reset/restart lifecycle, episode review and repeatable dataset resume |
| Cameras | Optional RGB camera interfaces and software contract tests | Camera-enabled recording and reload, frame-age handling, consistent feature metadata and documented timing |
| Policy training | Standard 14D state/action dataset schema | Documented policy configuration, bounded training smoke test and checkpoint reload on a declared compute environment |
| Dataset replay | Robot interface and motion validation available | Explicit replay procedure, timestamp/feature mapping, startup checks and bounded physical replay |
| Policy execution | Robot observation/action interface available | Policy processor integration, a complete inference loop, timing/fault tests and controlled physical evaluation |
| Distribution | Installable package, English/Korean guides and GitHub Actions | Reproducible install from a versioned release and documented compatibility matrix |

These milestones describe the target workflow. A milestone is complete only
when its listed evidence is recorded. Current results are in
[VALIDATION.md](docs/VALIDATION.md); physical checks are tracked in
[HARDWARE_ACCEPTANCE.md](docs/HARDWARE_ACCEPTANCE.md).

## Implementation order

1. Complete multi-episode recording lifecycle and camera-backed dataset tests.
2. Add reproducible dataset replay and policy-training examples with smoke tests.
3. Integrate policy execution with timing, startup and failure-path tests.
4. Validate the complete workflow on the target PiPER system and record results.
5. Publish a versioned release and submit the LeRobot community-plugin listing.

## Shared behavior

- Keep joint angles in degrees and gripper opening in millimetres throughout
  recording, replay and policy execution.
- Preserve the ordering of all 14 action/state features across tools.
- Make session pause, reset and restart explicit; a command-stream interruption
  must not silently rearm the robot.
- Document motor activation and stopping behavior at the corresponding command.
- Record software tests and physical tests separately with their tested versions.
