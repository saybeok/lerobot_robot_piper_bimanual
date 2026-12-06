# Validation record

## 0.3.0 — 2026-12-06

The primary workflow now runs the installed, unmodified LeRobot console commands
and native JSON configurations. The `piper-v3` command facade has been removed.

| Check | Executed result |
| --- | --- |
| Full regression suite | **226 passed**, 0 failed, 0 skipped; 24.36 s |
| Native lifecycle tests | 25 passed; lease expiry, persistent faults, paired-write timeout, scalar actions, actual multi-episode storage/reset/resume/rerecord |
| Native config tests | 5 passed; upstream parsing, explicit motion opt-in, recorder pause policy, rollout return disabled |
| `lerobot-teleoperate` | Finite bimanual teleoperation with mock arms |
| `lerobot-record` and resume | 2 episodes with active reset, then 1 additional episode |
| Native dataset reload | 3 episodes, 15 frames, 14D state/action, RGB 64 × 64 video decoded with PyAV |
| `lerobot-train` | Actual ACT optimizer step and saved checkpoint |
| `lerobot-replay` | 5 bimanual action dispatches from the native dataset |
| `lerobot-rollout` | 5 bimanual action dispatches from the saved policy; automatic return disabled |
| Static/dependency/build checks | Ruff, formatting, `pip check`, shell syntax, wheel and source distribution passed |

The lifecycle/config counts are included in the full suite. Lifecycle tests
exercise save delays exceeding the command deadline and confirm that fresh
feedback, mode/enable and alignment checks remain effective. The explicit pause
policy applies to any between-call gap; it does not infer an episode boundary.
The standard reset phase remains active, unrecorded teleoperation.

Dataset, video, optimizer, checkpoint and policy code were actual LeRobot
executions. Device positions and camera images were synthetic; no hardware CAN
interface or physical camera was opened. The ACT step establishes integration,
not learned task performance. CI runs the same native CLI workflow as well as
the retained legacy compatibility workflow.

Evidence: [validation-0.3.0.json](validation-0.3.0.json),
[pytest-0.3.0.txt](pytest-0.3.0.txt),
[workflow-native-0.3.0.json](workflow-native-0.3.0.json).

To reproduce with `.[cli,training,dev]` installed, use a new output directory:

```bash
python -m pytest -q
python scripts/validate_native_workflow.py --output-dir ./test-output/native-new
```


## 0.2.2 — 2026-12-06

Saved installation profiles and the short `piper-v3` commands now wrap the
existing LeRobot/PiPER execution paths. The motion controller, recording
lifecycle and physical-unit contracts are unchanged.

| Check | Executed result |
| --- | --- |
| Full regression suite | **240 passed**, 0 failed, 0 skipped; 19.72 s |
| Profile CLI tests | 44 passed; profile validation, argv, opt-in, overwrite protection and command reporting |
| CAN/install tool tests | 12 passed; full USB paths, unique mapping, conflict preservation, staging and dry-run behavior |
| Short command integration | Configure, read-only check, finite bimanual teleop, record and resume passed with mock devices |
| Saved RGB dataset | 2 episodes, 18 frames, 30 FPS, 14D state/action, 64 × 64 RGB |
| Short training command | Actual LeRobot ACT training for 1 CPU optimizer step, then checkpoint contract preparation |
| Static/dependency checks | Ruff lint/format, Bash syntax and `pip check` passed |

The profile and CAN/install test counts are included in the full regression
suite. The integration used actual LeRobot dataset/video/training code with
mock arms and synthetic images. Training used `--num-workers 0` for the
validation host's process-communication restrictions. The generated CAN files
were checked in temporary directories; no host CAN or system service was changed.

Evidence: [validation-0.2.2.json](validation-0.2.2.json) and
[pytest-0.2.2.txt](pytest-0.2.2.txt). The CI workflow also exercises these short
commands and retains the existing complete recording/training/execution checks.

## 0.2.1 — 2026-12-03

The installation's master became silent while stationary, matching the SDK
collaborator's [explanation](https://github.com/agilexrobotics/piper_sdk/issues/112#issuecomment-4515586181).
Version 0.2.1 adds an explicit `event_hold` input contract while retaining
continuous input and all existing follower guards.

| Check | Executed result |
| --- | --- |
| Full regression suite | **184 passed**, 0 failed, 0 skipped; 23.73 s |
| Event controller tests | 28 passed; startup, 12-second silence, independent sides, partial/invalid events and follower guards |
| Actual SDK VirtualBus event tests | 2 passed; original timestamps preserved during silence, partial/full events and external CAN errors |
| Read-only diagnostic tests | 5 passed; all receive paths, quiet reporting, missing initial input, faults and cleanup |
| LeRobot device/recording tests | 31 passed; event mode, 14D targets, actual 600 ms quiet recording/reload and legacy contract resume |
| Complete workflow with `event_hold` | RGB record/resume/reload, ACT train/resume, checkpoint preparation, replay and saved-policy execution passed |
| Static and installed dependency checks | Ruff lint/format and `pip check` passed |

The per-area counts are included in the full regression suite. These
executions used mock devices and VirtualBus,
with actual SDK, LeRobot dataset/video and policy code. The operator's real
stationary-input observation identified the compatibility issue; the revised
plugin's physical tracking is evaluated on the installed system.

Evidence: [validation-0.2.1.json](validation-0.2.1.json),
[pytest-0.2.1.txt](pytest-0.2.1.txt),
[workflow-0.2.1.json](workflow-0.2.1.json).
The new validation host uses Linux x86_64, Python 3.12.16, LeRobot 0.7.0,
PiPER SDK 0.7.0a1, python-can 4.6.1 and CPU PyTorch 2.15.0+cpu.
[GitHub Actions](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/workflows/test.yml)
repeats the complete software checks and package build.

## 0.2.0 — 2026-11-29

Executed on 2026-11-29. The software checks use mock arms, synthetic RGB images,
and the official PiPER SDK on python-can VirtualBus. Dataset storage, H.264
encoding/decoding, LeRobot training, checkpoint loading and policy inference
are real library executions. Physical robots and cameras were not connected
to this validation host.

## Results

| Check | Executed result |
| --- | --- |
| Automated regression suite | **142 passed**, 0 failed, 0 skipped; 17.58 s |
| Python lint and formatting | Ruff checks passed |
| Installed dependency consistency | `pip check` passed |
| Official SDK transport integration | V3 connect/read, command encoding, bounded transmit and close on VirtualBus |
| RGB multi-episode recording | 2 episodes, 20 frames, H.264 video |
| Dataset resume in a new CLI process | 1 additional episode; total **3 episodes / 30 frames / 10 FPS** |
| Actual `LeRobotDataset` reload | 14D action/state, RGB tensor `(3, 64, 64)`, PyAV video decoding |
| Native `lerobot-train` | ACT trained for 3 CPU optimizer steps |
| Native training resume | Training state restored at step 3 and advanced to step 4 |
| Checkpoint preparation | Dataset feature/unit contract and checkpoint file hashes saved |
| Stored episode replay | 3 actions dispatched to both mock followers |
| Saved ACT policy execution | Saved processors and model loaded; 3 actions dispatched to both mock followers |
| Additional policy integration | State-only GaussianActor checkpoint executed in the regression suite |

The ACT run is deliberately small: it verifies the complete software path,
not task performance. The dataset uses static mock positions and synthetic
RGB images. Train a task policy from representative demonstrations.

## Reproduce

From the repository, after installing `.[cli,training,dev]`:

```bash
ruff check src tests
ruff format --check src tests
python -m pip check
python -m pytest -q
piper-v3-workflow-smoke --output-dir ./test-output/workflow-check
python -m build
```

Use a new workflow output directory. The check runs the actual installed CLIs
in separate processes, with local-only model/dataset access and bounded
command timeouts. It saves a JSON report and individual command logs.

[GitHub Actions](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/workflows/test.yml)
repeats the regression suite, synthetic workflow and package build on pushes
and pull requests. Each run retains its workflow report and command logs as
an artifact.

## Evidence files

- [validation-results.json](validation-results.json): environment and aggregate results.
- [pytest.txt](pytest.txt): complete concise regression output.
- [workflow-report.json](workflow-report.json): record, resume, train, resume,
  replay and rollout results from the executed workflow.
- [record-validation.json](record-validation.json): stored tensor shapes,
  channel order, source and camera encoding.
- [validation-environment.txt](validation-environment.txt): installed dependency snapshot.
- [Synthetic RGB dataset](../examples/mock_recording/README.md): the stored
  three-episode fixture, including its Parquet metadata and MP4 files.

## Execution environment

- Linux x86_64, Python 3.12.14.
- LeRobot 0.7.0; upstream tag/commit
  `410c095eacc0011d998a73383eb94abed2715af0`.
- PiPER SDK 0.7.0a1; upstream tag/commit
  `b847e5393a7ce6ff8508d713eca7bdd3a42421b4`.
- python-can 4.6.1, CPU PyTorch 2.15.0+cpu, PyAV 15.1.0.

The SDK is pinned because the transport adapter depends on that version's
thread, frame and command APIs. PyAV is explicitly selected for the tested
video paths. The environment snapshot describes this host; installation on
a GPU workstation uses the appropriate PyTorch build.

## Failure paths exercised

- Missing, stale, future, reversed or excessively skewed CAN feedback;
  old frames queued in the kernel and local transmit echo.
- Duplicate ports, ownership lock conflicts and partial connection failures.
- Missing motion permission, incomplete/non-finite targets, joint/gripper
  bounds, startup mismatch, tracking error and excessive target rate.
- Teaching-mode restrictions, checked mode transition, fresh enable feedback,
  bounded transport failures, one-side write failure and command timeout.
- Pause during a pending write, stale feedback while paused, expired commands,
  repeated resume, first-action alignment/deadline after resume and shutdown races.
- RGB camera contract, frame age, cleanup, multiple episodes, append schema
  validation, interrupted recording and dataset finalization after a device error.
- Invalid episode timing, frame indices, channel order, units and later corrupt
  actions caught before connecting; model/preprocessor file modification rejected.
- Slow first enable, slow active inference, KeyboardInterrupt and device cleanup.

## Installation records

[HARDWARE_ACCEPTANCE.md](HARDWARE_ACCEPTANCE.md) is the procedure and record form
for each installed robot system. It captures actual CAN mapping, mode, motor
feedback, physical tracking, stopping behavior and camera timing. These are
properties of the installed robot and computer; the software results above
are not substituted for those measurements.
