# Contribution package

## Prepared here

- Installable independent plugin with single/bimanual devices.
- Official V3 SDK writer with version-pinned transport checks.
- Mock controller and virtual-CAN tests.
- Native LeRobot discovery, teleoperation and single-episode dataset evidence.
- English README, Korean quick start, behavior/limitations, physical acceptance record.
- Local CI definition and a PR description draft.

Public source repository:
[saybeok/lerobot_robot_piper_bimanual](https://github.com/saybeok/lerobot_robot_piper_bimanual).
The repository name differs from the Python distribution and import name,
which remains `lerobot_robot_piper_v3`. No upstream issue or pull request, tagged
public release, or PyPI upload has been submitted as part of this work.
This remains an alpha preview without new-plugin physical validation. There is
no claim to be the first PiPER integration; LeRobot already lists several
community PiPER projects.

## Recommended contribution boundary

LeRobot's hardware guide directs new integrations toward independent plugins
and a subsequent documentation-listing PR. Keep robot-specific SDK and runtime
logic here. Submit a concise Third-Party Robots & Teleoperators documentation
PR using the repository URL above after reproducible installation, human review
and clearly labeled physical test results are available. A community-device
listing does not establish official LeRobot hardware support or manufacturer
certification.

Smaller SDK fixes discovered during inspection, such as malformed example
encoding cookies, should be separate narrowly scoped issues/PRs with a minimal
reproduction. This package does not claim those fixes have been submitted.

## Human review before submission

Review the runtime state machine, units and limits, SDK-specific transport
shim, cleanup behavior, source/license attribution and physical acceptance.
LeRobot's AI usage policy requests disclosure of significant AI assistance and
that a contributor understand and take responsibility for submitted changes.
The included draft discloses the assistance and leaves hardware evidence
explicitly pending; do not claim completed human review or hardware testing.

## Suggested initial public description

Independent AgileX PiPER SDK V3 integration for LeRobot: one-process bimanual
teleoperation, 14D action/state, explicit motion opt-in and per-CAN-frame
freshness checks. Development preview; check the validation matrix before
physical use. Not a manufacturer-endorsed integration.

## Official references

- https://huggingface.co/docs/lerobot/main/integrate_hardware
- https://huggingface.co/docs/lerobot/main/third_party_robots
- https://github.com/huggingface/lerobot/blob/v0.7.0/CONTRIBUTING.md
- https://github.com/huggingface/lerobot/blob/main/AI_POLICY.md
