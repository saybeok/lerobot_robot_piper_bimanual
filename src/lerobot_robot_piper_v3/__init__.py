"""Independent LeRobot PiPER plugin using the AgileX SDK V3.

Importing this module registers the four device types; it does not connect to
hardware, enable motors, or change robot roles.
"""

from .devices import (
    BiPiperV3Follower,
    BiPiperV3FollowerConfig,
    BiPiperV3Leader,
    BiPiperV3LeaderConfig,
    PiperV3Follower,
    PiperV3FollowerConfig,
    PiperV3Leader,
    PiperV3LeaderConfig,
)

__version__ = "0.1.0a1"

__all__ = [
    "BiPiperV3Follower",
    "BiPiperV3FollowerConfig",
    "BiPiperV3Leader",
    "BiPiperV3LeaderConfig",
    "PiperV3Follower",
    "PiperV3FollowerConfig",
    "PiperV3Leader",
    "PiperV3LeaderConfig",
]
