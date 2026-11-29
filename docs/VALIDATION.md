# Validation record

Prepared 2026-11-29. These results concern this source package, not the user's
physical arms. No real CAN interface, robot or physical camera was opened.

This report records local validation before the initial repository publication.
The publication flags in `validation-results.json` describe that original session.
For checks of current commits, see [GitHub Actions](https://github.com/saybeok/lerobot_robot_piper_bimanual/actions/workflows/test.yml).

## Reproducible versions

- Python 3.12.14 (Linux x86_64 validation host).
- PiPER SDK 0.7.0a1, official tag/commit
  `b847e5393a7ce6ff8508d713eca7bdd3a42421b4`.
- LeRobot 0.7.0, official tag/commit
  `410c095eacc0011d998a73383eb94abed2715af0`.
- python-can 4.6.1; CPU PyTorch 2.15.0+cpu.
- Exact installed environment snapshot: `validation-environment.txt`.

The SDK is an alpha release. The package pins it because the bounded transport
adapter and thread cleanup depend on that version's behavior.

## Evidence

| Test | Result |
| --- | --- |
| Controller/SDK/LeRobot automated tests | 86 passed; see `validation-results.json` and `pytest.txt` |
| Ruff static checks and format | Passed |
| Installed dependency consistency (`pip check`) | No broken requirements |
| Official SDK on python-can VirtualBus | Connect/read/actual command encoding/close passed |
| Native `lerobot-teleoperate --help` | Four device types auto-discovered, exit 0 |
| Native mock bimanual teleoperate | 2 seconds at 30 FPS, 60 loop ticks, exit 0 |
| Native mock bimanual record | 1 episode, 60 frames, local-only, exit 0 |
| Stored `action` | Shape (60, 14), finite |
| Stored `observation.state` | Shape (60, 14), finite |
| Saved dataset reload with `LeRobotDataset` | Passed |
| Physical arms/cameras/training | Not performed |

`record-validation.json` records the exact feature order and results. The
sample in `examples/mock_recording/` is synthetic static data, not a robot
demonstration or a useful policy-training dataset. It is included to inspect
the real LeRobot storage schema.

`torchcodec` could not load a compatible shared library on the validation host;
the upstream code reported a PyAV fallback. State-only recording/reloading
succeeded. This does not establish camera video encoding/decoding compatibility.

## Failure paths covered

- Missing/stale individual joint, gripper or motor-status frame.
- Frame receive skew, future/invalid/reversed timestamps and kernel queue age.
- Gripper angle-mode rejection; local TX echo excluded from live leader input.
- Duplicate port, process lock collision and partial connection cleanup.
- Explicit motion permission, complete keys, finite values and physical-unit bounds.
- Both-arm startup alignment before any target write.
- Teaching-recording rejection; optional standby-to-CAN transition and fresh acknowledgements.
- Bounded enable/mode/transport failures and one-side transmit failure.
- Command-timeout watchdog, rate guards and tracking mismatch.
- No automatic rearm, torque drop, role/zero changes or parking.
- Concurrent shutdown while a write is pending.
- LeRobot device construction/discovery, 14D feature and dataset contract,
  camera contract/cleanup and disconnect exception handling.

## Not established

These tests do not prove physical tracking latency, actuator speed, collision
avoidance, mechanical limits, stopping distance, gravitational support, safe
behavior after a host crash, camera synchronization, physical policy replay or
safe deployment. `HARDWARE_ACCEPTANCE.md` remains pending. The user's previous
official SDK tests are not relabeled as tests of this new package.
