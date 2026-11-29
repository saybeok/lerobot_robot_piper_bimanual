# Contributing

This repository is a development preview. Keep pull requests small, explain
the hardware/software scenario, and distinguish physical tests from mock tests.

1. Use Python 3.12 and the pinned SDK/LeRobot versions in a separate environment.
2. Install with `python -m pip install -e ".[cli,dev]"`.
3. Run `ruff check src tests`, `ruff format --check src tests`, and `python -m pytest -q`.
4. Exercise native LeRobot CLI mock teleoperation and single-episode recording
   for changes affecting data or discovery.
5. Add failure-path tests for changes involving transport, modes, timing,
   range validation or cleanup. No real robot moves in automated CI.
6. Document changed behavior and remaining physical-test requirements.

Do not add silent role/zero/reset/parking commands to connection or error paths.
Do not replace fault reporting with unconditional retries. Do not claim
hardware-synchronous recording from a shared software frame index.

Disclose substantial AI assistance and review generated changes. No credentials,
private dataset contents or customer identifiers belong in public test fixtures.
