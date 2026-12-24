"""Per-pod state of the viewer: a transmission histogram per pod position and a neutron rate trail.

The histogram is meaningful only while the pod stands still: when its pose changes by more than the
tolerances, the counts and the exposure start again (a new measurement position). The exposure is the
physical exposure of the housekeeping messages: simulation time between two messages times the time
acceleration they report (spec section 5), so it is exact for real hardware too (acceleration 1).
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_analysis.telescope import Hit, TransmissionHistogram, pixel_offset

NS_PER_S: Final = 1_000_000_000
#: A pod that moved less than this is at the same measurement position.
MOVE_TOLERANCE_M: Final = 0.05
TURN_TOLERANCE_RAD: Final = math.radians(2.0)
#: Neutron trail points kept per pod.
TRAIL_LENGTH: Final = 3600
#: Significant digits of the numbers in the summary.
SUMMARY_DIGITS: Final = 6


def _significant(value: float) -> float:
    return float(f"{value:.{SUMMARY_DIGITS}g}")


@dataclass(frozen=True, slots=True)
class PlanarPose:
    """Position and heading of a pod's ``capsule_footprint`` in ``map``."""

    x_m: float
    y_m: float
    z_m: float
    yaw_rad: float

    def differs(self, other: PlanarPose) -> bool:
        """True if the poses are more than the tolerances apart."""
        distance = math.dist((self.x_m, self.y_m, self.z_m), (other.x_m, other.y_m, other.z_m))
        turn = abs(math.remainder(self.yaw_rad - other.yaw_rad, math.tau))
        return distance > MOVE_TOLERANCE_M or turn > TURN_TOLERANCE_RAD


@dataclass(frozen=True, slots=True)
class TrailPoint:
    """Neutron rate reported by one housekeeping message at the pod's position."""

    x_m: float
    y_m: float
    neutron_rate_hz: float


@dataclass
class PodSession:
    """What the viewer accumulates for one pod."""

    histogram: TransmissionHistogram
    pose: PlanarPose | None = None
    positions: int = 0
    events: int = 0
    events_without_offset: int = 0
    last_housekeeping_ns: int | None = None
    trail: deque[TrailPoint] = field(default_factory=lambda: deque(maxlen=TRAIL_LENGTH))

    @classmethod
    def create(cls, expected_rate_hz: npt.ArrayLike) -> PodSession:
        """A session with an empty histogram."""
        return cls(TransmissionHistogram.empty(np.asarray(expected_rate_hz, dtype=np.float64)))

    def on_pose(self, pose: PlanarPose) -> bool:
        """Record the pod's pose; True if it starts a new measurement position (the histogram restarts)."""
        if self.pose is not None and not pose.differs(self.pose):
            return False
        self.pose = pose
        self.histogram.reset()
        self.positions += 1
        return True

    def on_event(self, hits: Iterable[Hit]) -> None:
        """Count a muon event in the histogram if it gives a pixel offset."""
        self.events += 1
        offset = pixel_offset(hits)
        if offset is None:
            self.events_without_offset += 1
            return
        self.histogram.add(offset)

    # QUESTION(Q50): exposure between housekeeping messages; a restart may misattribute one period.
    def on_housekeeping(self, stamp_ns: int, time_acceleration: float, neutron_rate_hz: float) -> None:
        """Add the exposure since the previous housekeeping message and a trail point at the current pose."""
        if self.last_housekeeping_ns is not None and stamp_ns > self.last_housekeeping_ns:
            self.histogram.exposure_s += (stamp_ns - self.last_housekeeping_ns) / NS_PER_S * time_acceleration
        self.last_housekeeping_ns = stamp_ns
        if self.pose is not None:
            self.trail.append(TrailPoint(self.pose.x_m, self.pose.y_m, neutron_rate_hz))

    def summary(self, min_expected: float, scale: tuple[float, float]) -> dict[str, float | int]:
        """Numbers shown beside the histogram image."""
        _, _, valid = self.histogram.transmission(min_expected)
        return {
            "position_index": self.positions,
            "exposure_s": _significant(self.histogram.exposure_s),
            "events_in_histogram": int(np.sum(self.histogram.counts)),
            "events_without_offset": self.events_without_offset,
            "cells_shown": int(np.sum(valid)),
            "overall_transmission": _significant(self.histogram.overall()),
            "scale_low": _significant(scale[0]),
            "scale_high": _significant(scale[1]),
        }
