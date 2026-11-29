"""A deterministic RGB camera for dataset and policy integration tests.

Frames are generated locally. They do not represent a physical camera, camera
latency, exposure timing, or hardware synchronization.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from lerobot.cameras import CameraConfig
from lerobot.cameras.camera import Camera
from lerobot.utils.errors import DeviceAlreadyConnectedError, DeviceNotConnectedError


@CameraConfig.register_subclass("piper_mock")
@dataclass(kw_only=True)
class PiperMockCameraConfig(CameraConfig):
    fps: int = 30
    width: int = 64
    height: int = 48
    seed: int = 0
    color_mode: str = "rgb"

    def __post_init__(self) -> None:
        for name in ("fps", "width", "height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"Mock camera {name} must be a positive integer")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValueError("Mock camera seed must be an integer")
        if self.color_mode != "rgb":
            raise ValueError("The mock camera generates RGB frames only")


class PiperMockCamera(Camera):
    """Generate nonblocking RGB uint8 frames on a simulated frame clock."""

    def __init__(self, config: PiperMockCameraConfig, *, clock: Callable[[], float] = time.monotonic):
        super().__init__(config)
        self.config = config
        self._clock = clock
        self._connected = False
        self._started = 0.0
        self._frame_index = -1
        self._frame: np.ndarray | None = None

    @property
    def is_connected(self) -> bool:
        return self._connected

    @staticmethod
    def find_cameras() -> list[dict]:
        return []

    def connect(self, warmup: bool = True) -> None:
        if self.is_connected:
            raise DeviceAlreadyConnectedError("Mock camera is already connected")
        self._started = self._clock()
        self._frame_index = -1
        self._frame = None
        self._connected = True

    def read_latest(self, max_age_ms: int = 500) -> np.ndarray:
        if not self.is_connected:
            raise DeviceNotConnectedError("Mock camera is not connected")
        if isinstance(max_age_ms, bool) or not isinstance(max_age_ms, (float, int)):
            raise ValueError("max_age_ms must be a positive finite number")
        if not math.isfinite(max_age_ms) or max_age_ms <= 0:
            raise ValueError("max_age_ms must be a positive finite number")
        elapsed = max(0.0, self._clock() - self._started)
        frame_index = math.floor(elapsed * self.fps)
        age_ms = (elapsed - frame_index / self.fps) * 1000
        if age_ms > max_age_ms:
            raise TimeoutError(f"Mock camera frame age {age_ms:.1f} ms exceeds {max_age_ms} ms")
        if frame_index != self._frame_index:
            y, x = np.indices((self.height, self.width), dtype=np.uint16)
            phase = (frame_index + self.config.seed) % 256
            self._frame = np.stack(
                ((x * 3 + phase) % 256, (y * 5 + phase * 2) % 256, (x + y + phase * 3) % 256),
                axis=-1,
            ).astype(np.uint8)
            self._frame_index = frame_index
        return self._frame.copy()

    def read(self) -> np.ndarray:
        return self.read_latest()

    def async_read(self, timeout_ms: float = 200) -> np.ndarray:
        return self.read_latest()

    def disconnect(self) -> None:
        self._connected = False
        self._frame = None
