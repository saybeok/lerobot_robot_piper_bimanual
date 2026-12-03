"""Event-driven leader targets for masters which are silent while stationary.

A committed value is the last complete requested target, not a fresh position
measurement or proof that the leader is still connected. No packets during
idle and a silently disconnected leader cannot be distinguished here.
"""

from __future__ import annotations

import logging
import math
import numbers
from typing import Any

from .control import LeaderGroup
from .model import LEADER_IDS, ArmSample, DataUnavailable, SafetyFault

logger = logging.getLogger(__name__)


class EventLeaderGroup(LeaderGroup):
    """Commit complete per-side bursts and hold their unchanged target on silence.

    Every call still captures every backend, so observed transport failures are
    never hidden by the target cache. New bursts need four advanced timestamps,
    bounded receive age and bounded skew, including the gripper. A partial
    update can only hold the old target for ``limits.max_joint_skew_s``.

    The inherited 7D/14D action API remains unchanged. Follower command clocks,
    feedback checks, target-rate guards and explicit pause/resume are separate
    and must remain active; source silence does not reset any of them.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._committed: dict[str, ArmSample] = {}
        self._seen: dict[str, ArmSample] = {}
        self._sequences = dict.fromkeys(self.backends, 0)
        self._pending_since: dict[str, float] = {}

    def connect(self) -> None:
        logger.info(
            "Waiting up to %.1f s for one complete target burst from each leader; "
            "stationary masters may be silent. Followers are not moved by this input connection.",
            self.limits.connect_timeout_s,
        )
        super().connect()
        try:
            # Apply the existing physical-unit limits and declared gripper
            # calibration before a caller can arm its separate follower group.
            self.get_action()
        except BaseException:
            try:
                self.disconnect()
            except Exception:
                logger.exception("Failed to close invalid event-driven leader input")
            raise

    @staticmethod
    def _payloads(sample: ArmSample) -> dict[int, tuple]:
        # ArmSample exposes decoded command fields, not raw CAN bytes. Preserve
        # each field's owning frame when checking timestamp/payload consistency.
        return {
            0x155: sample.joints_deg[:2],
            0x156: sample.joints_deg[2:4],
            0x157: sample.joints_deg[4:6],
            0x159: (sample.gripper_mm, sample.gripper_enabled, sample.gripper_mode),
        }

    def _inspect(self, side: str, sample: ArmSample, now: float) -> dict[int, float]:
        label = side or "arm"
        if not isinstance(sample, ArmSample):
            raise SafetyFault(f"{label}: invalid event sample type")
        pairs = sample.frame_times
        ids = [frame_id for frame_id, _ in pairs]
        if len(ids) != len(set(ids)):
            raise SafetyFault(f"{label}: duplicate event receive timestamps for a CAN ID")
        if set(ids) - set(LEADER_IDS):
            raise SafetyFault(f"{label}: unexpected CAN ID in leader event sample")
        missing = set(LEADER_IDS) - set(ids)
        if missing:
            if side in self._committed:
                raise SafetyFault(f"{label}: required frames disappeared from the leader receive cache")
            raise DataUnavailable(
                f"{label}: waiting for leader frames {','.join(hex(i) for i in sorted(missing))}"
            )
        stamps = dict(pairs)
        if not math.isfinite(now):
            raise SafetyFault("Invalid host monotonic clock")
        for frame_id, stamp in stamps.items():
            if (
                isinstance(stamp, bool)
                or not isinstance(stamp, numbers.Real)
                or not math.isfinite(stamp)
                or stamp <= 0
                or stamp > now + 0.001
            ):
                raise SafetyFault(f"{label}: invalid receive time for event frame {frame_id:#x}")
        if len(sample.joints_deg) != 6 or any(
            isinstance(value, bool) or not isinstance(value, numbers.Real) or not math.isfinite(value)
            for value in sample.values
        ):
            raise SafetyFault(f"{label}: invalid event joint/gripper values")
        if sample.gripper_mode != "width":
            raise SafetyFault(f"{label}: event input requires a width-mode gripper")
        previous = self._seen.get(side)
        if previous is not None:
            prior_stamps = dict(previous.frame_times)
            prior_payloads, payloads = self._payloads(previous), self._payloads(sample)
            for frame_id, stamp in stamps.items():
                if stamp < prior_stamps[frame_id]:
                    raise SafetyFault(f"{label}: event receive time moved backwards for {frame_id:#x}")
                if stamp == prior_stamps[frame_id] and payloads[frame_id] != prior_payloads[frame_id]:
                    raise SafetyFault(
                        f"{label}: event payload changed without a new timestamp for {frame_id:#x}"
                    )
        self._seen[side] = sample
        return stamps

    def _consume(self, side: str, sample: ArmSample, now: float) -> None:
        stamps = self._inspect(side, sample, now)
        committed = self._committed.get(side)
        window = self.limits.max_joint_skew_s
        label = side or "arm"
        if committed is None:
            # Startup may collect left and right at different times. Keep each
            # validated initial burst while the other leader is still waiting.
            if now - min(stamps.values()) > self.limits.max_sample_age_s:
                return
            if max(stamps.values()) - min(stamps.values()) > window:
                return
        else:
            prior = dict(committed.frame_times)
            advanced = {frame_id: stamp for frame_id, stamp in stamps.items() if stamp > prior[frame_id]}
            if not advanced:
                return
            if any(now - stamp > self.limits.max_sample_age_s for stamp in advanced.values()):
                raise SafetyFault(f"{label}: newly observed leader event is stale; refusing queued targets")
            if len(advanced) != len(LEADER_IDS):
                first = self._pending_since.setdefault(side, min(advanced.values()))
                if now - first > window:
                    raise SafetyFault(f"{label}: incomplete leader event exceeded its {window:.3f}s window")
                return
            if max(stamps.values()) - min(stamps.values()) > window:
                raise SafetyFault(f"{label}: leader event burst receive skew exceeds limit")
            first = self._pending_since.get(side)
            if first is not None and max(stamps.values()) - first > window:
                raise SafetyFault(f"{label}: leader event completed after its partial-update deadline")
        self._committed[side] = sample
        self._sequences[side] += 1
        self._pending_since.pop(side, None)

    def _capture_all_locked(self) -> dict[str, ArmSample]:
        # This also supports the inherited connect loop and read-only diagnostic
        # polling before _connected becomes true. Capture every independent bus
        # even when another bus is still waiting for its first complete burst.
        captured: dict[str, ArmSample] = {}
        waiting: dict[str, str] = {}
        errors: list[Exception] = []
        for side, backend in self.backends.items():
            try:
                captured[side] = backend.capture()
            except DataUnavailable as exc:
                if side in self._committed:
                    errors.append(
                        SafetyFault(f"{side or 'arm'}: leader receive cache became unavailable: {exc}")
                    )
                else:
                    waiting[side] = str(exc)
            except Exception as exc:
                errors.append(exc)
        if errors:
            raise errors[0]
        now = self.clock()
        for side, sample in captured.items():
            try:
                self._consume(side, sample, now)
            except DataUnavailable as exc:
                waiting[side] = str(exc)
        for side in self.backends:
            if side not in self._committed:
                waiting.setdefault(side, f"{side or 'arm'}: waiting for one fresh coherent four-frame burst")
        if waiting:
            raise DataUnavailable("; ".join(waiting.values()))
        # The two leaders are independent event sources. Their last requested
        # targets need not have been emitted in the same receive-time window.
        return dict(self._committed)

    @property
    def input_status(self) -> dict[str, dict[str, Any]]:
        """Expose actual source ages without refreshing timestamps or claiming liveness."""
        with self._sample_lock:
            now = self.clock()
            result = {}
            for side in self.backends:
                sample = self._committed.get(side)
                seen = self._seen.get(side)
                seen_times = dict(seen.frame_times) if seen is not None else {}
                committed_times = dict(sample.frame_times) if sample is not None else {}
                event_age = now - max(seen_times.values()) if seen_times else None
                snapshot_age = now - max(committed_times.values()) if committed_times else None
                state = "waiting" if sample is None else "receiving"
                if sample is not None and event_age is not None and event_age > self.limits.max_sample_age_s:
                    state = "quiet_or_offline"
                pending = [
                    hex(frame_id)
                    for frame_id, stamp in seen_times.items()
                    if committed_times and stamp > committed_times[frame_id]
                ]
                first_pending = self._pending_since.get(side)
                result[side] = {
                    "state": state,
                    "snapshot_sequence": self._sequences[side],
                    "last_event_age_s": event_age,
                    "last_snapshot_age_s": snapshot_age,
                    "frame_ages_s": {
                        hex(frame_id): now - stamp for frame_id, stamp in committed_times.items()
                    },
                    "pending_frame_ids": sorted(pending),
                    "pending_age_s": now - first_pending if first_pending is not None else None,
                }
            return result
