"""Bounded, local replay and policy execution configuration."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from lerobot.robots.config import RobotConfig


def positive_number(value: float, name: str) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError(f"{name} must be a finite positive number")


@dataclass
class ExecutionDatasetConfig:
    """Local LeRobotDataset metadata is also the policy's named channel contract."""

    repo_id: str
    root: Path
    episode: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.repo_id, str) or not self.repo_id.strip():
            raise ValueError("dataset.repo_id must be nonempty")
        if isinstance(self.episode, bool) or not isinstance(self.episode, int) or self.episode < 0:
            raise ValueError("dataset.episode must be a nonnegative integer")
        self.root = Path(self.root).expanduser()


def _validate_bounds(fps: float | None, max_steps: int, max_duration_s: float) -> None:
    if fps is not None:
        positive_number(fps, "fps")
    if isinstance(max_steps, bool) or not isinstance(max_steps, int) or max_steps < 1:
        raise ValueError("max_steps must be a positive integer")
    positive_number(max_duration_s, "max_duration_s")


@dataclass
class ReplayConfig:
    robot: RobotConfig
    dataset: ExecutionDatasetConfig
    fps: float | None = None
    max_steps: int = 300
    max_duration_s: float = 10.0

    def __post_init__(self) -> None:
        _validate_bounds(self.fps, self.max_steps, self.max_duration_s)


@dataclass
class RolloutConfig:
    robot: RobotConfig
    dataset: ExecutionDatasetConfig
    policy_path: Path
    task: str = ""
    device: str = "cpu"
    fps: float | None = None
    max_steps: int = 300
    max_duration_s: float = 10.0
    cpu_threads: int = 1

    def __post_init__(self) -> None:
        _validate_bounds(self.fps, self.max_steps, self.max_duration_s)
        self.policy_path = Path(self.policy_path).expanduser()
        if not isinstance(self.device, str) or not self.device:
            raise ValueError("device must be nonempty")
        if not isinstance(self.task, str):
            raise ValueError("task must be a string")
        if (
            isinstance(self.cpu_threads, bool)
            or not isinstance(self.cpu_threads, int)
            or self.cpu_threads < 1
        ):
            raise ValueError("cpu_threads must be a positive integer")


@dataclass
class PreparePolicyConfig:
    dataset: ExecutionDatasetConfig
    policy_path: Path

    def __post_init__(self) -> None:
        self.policy_path = Path(self.policy_path).expanduser()
