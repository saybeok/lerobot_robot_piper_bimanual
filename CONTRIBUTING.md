# Contributing

Keep pull requests focused, explain the hardware/software scenario, and
identify the device backend and software versions used for each test.

1. Use Python 3.12 and the pinned SDK/LeRobot versions in a separate environment.
2. Install with `python -m pip install -e ".[cli,training,dev]"`.
3. Run `ruff check src tests scripts`, `ruff format --check src tests scripts`, and `python -m pytest -q`.
4. Run `python scripts/validate_native_workflow.py --output-dir /tmp/piper-native-<unique-name>`
   for changes affecting the public workflow. It runs the actual standard LeRobot
   teleop, record/resume, train, replay and rollout commands with mock hardware.
   The retained `piper-v3-workflow-smoke` additionally checks the legacy scoped
   dataset/checkpoint contract tools. CI runs both workflows.
5. Add failure-path tests for changes involving transport, modes, timing,
   range validation or cleanup. No real robot moves in automated CI.
6. Document changed behavior and remaining physical-test requirements.

Do not add silent role/zero/reset/parking commands to connection or error paths.
Do not replace fault reporting with unconditional retries. Do not claim
hardware-synchronous recording from a shared software frame index.

Disclose substantial AI assistance and review generated changes. No credentials,
private dataset contents or customer identifiers belong in public test fixtures.
