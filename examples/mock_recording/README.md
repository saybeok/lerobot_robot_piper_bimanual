# Synthetic RGB dataset fixture

Generated with `piper-v3-workflow-smoke` and LeRobot 0.7.0 on 2026-11-29.
Two episodes were recorded, then a separate session appended a third episode.

- 3 episodes, 30 frames, 10 FPS.
- 14 action and 14 state channels: left/right six joints and one gripper.
- Joint positions are degrees; gripper opening is millimetres.
- Synthetic RGB camera `front`, 64 × 64 pixels, H.264 video.
- Local dataset identifier: `local/piper_workflow`.
- `meta/piper_v3_contract.json` preserves units, channel semantics and synthetic source.

This fixture exercises LeRobot storage, video decoding and append behavior.
Its static robot positions and synthetic images are for software verification.
Use actual task demonstrations when training a task policy.

```python
from lerobot.datasets.lerobot_dataset import LeRobotDataset

dataset = LeRobotDataset(
    repo_id="local/piper_workflow",
    root="examples/mock_recording",
    video_backend="pyav",
)
print(len(dataset), dataset[0]["action"].shape)
print(dataset[0]["observation.images.front"].shape)
```

The complete record/train/replay/rollout check can be repeated in a new folder:

```bash
piper-v3-workflow-smoke --output-dir ./test-output/workflow-check
```
