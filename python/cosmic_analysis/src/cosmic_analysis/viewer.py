"""The viewer core without ROS: per-pod sessions, heat-map frames and the neutron trail.

``ros2/cosmic_viewer`` feeds it the raw messages of every pod (muon events, housekeeping) and the pod
poses from ``/tf``, and publishes what it returns. The open-sky expectation comes from the flux model
and the energy-threshold table named by the environment file: the same model inputs an onboard system
would carry, not simulation truth (CLAUDE.md section 5 rule 8).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np

from cosmic_analysis.render import RgbImage, auto_scale, colors, heatmap
from cosmic_analysis.session import PlanarPose, PodSession, TrailPoint
from cosmic_analysis.telescope import FloatArray, Hit, open_sky_rate_hz
from cosmic_core.config import load_config
from cosmic_emulator.loader import resolve_table
from cosmic_emulator.tables import read_energy_threshold_tables
from cosmic_scene.usd import load_scene

#: Cells with fewer expected counts than this are masked (relative Poisson error above ~22 %).
DEFAULT_MIN_EXPECTED: Final = 20.0
#: Pixels per histogram cell of the published image.
DEFAULT_CELL_PX: Final = 16


def environment_file_of(scene: Path) -> Path:
    """The environment file a USD scene names (``cosmic:environmentConfig``).

    Raises:
        ValueError: if the scene names none.
    """
    resolved = load_scene(scene).environment_config_resolved
    if resolved is None:
        raise ValueError(f"{scene} names no environment file (cosmic:environmentConfig)")
    return resolved


def load_expectation(environment_file: Path, tables_root: Path) -> FloatArray:
    """Open-sky rate per pixel offset for the flux energy range and threshold table of an environment file."""
    config = load_config(environment_file)
    table = resolve_table(config.muon_detector.energy_threshold_table, environment_file, tables_root)
    return open_sky_rate_hz(
        read_energy_threshold_tables(table),
        config.cosmic_ray.muon_energy_min_gev,
        config.cosmic_ray.muon_energy_max_gev,
    )


def yaw_rad(quaternion_xyzw: Sequence[float]) -> float:
    """Heading (rotation about Z) of a unit quaternion (x, y, z, w)."""
    x, y, z, w = quaternion_xyzw
    return math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))


@dataclass(frozen=True, slots=True)
class Frame:
    """What the viewer publishes for one pod at one moment."""

    image: RgbImage
    summary: dict[str, float | int]


@dataclass(frozen=True, slots=True)
class TrailMarker:
    """Neutron trail points of one pod with their colours (RGB 0..1) on a scale shared by all pods."""

    points: tuple[TrailPoint, ...]
    rgb: FloatArray


class Viewer:
    """One :class:`PodSession` per pod and the rendering of their state."""

    def __init__(
        self,
        capsule_ids: Iterable[str],
        expected_rate_hz: FloatArray,
        *,
        min_expected: float = DEFAULT_MIN_EXPECTED,
        cell_px: int = DEFAULT_CELL_PX,
    ) -> None:
        """Create empty sessions for the pods."""
        self.sessions = {capsule_id: PodSession.create(expected_rate_hz) for capsule_id in capsule_ids}
        self.min_expected = min_expected
        self.cell_px = cell_px

    def on_pose(self, capsule_id: str, pose: PlanarPose) -> bool:
        """Record a pod pose; True if the pod reached a new measurement position."""
        return self.sessions[capsule_id].on_pose(pose)

    def on_event(self, capsule_id: str, hits: Iterable[Hit]) -> None:
        """Count a muon event of a pod."""
        self.sessions[capsule_id].on_event(hits)

    def on_housekeeping(self, capsule_id: str, stamp_ns: int, time_acceleration: float, neutron_rate_hz: float) -> None:
        """Add exposure and a neutron trail point of a pod."""
        self.sessions[capsule_id].on_housekeeping(stamp_ns, time_acceleration, neutron_rate_hz)

    def frame(self, capsule_id: str) -> Frame:
        """The transmission heat map of a pod's current position and its summary numbers."""
        session = self.sessions[capsule_id]
        ratio, _, valid = session.histogram.transmission(self.min_expected)
        low, high = auto_scale(ratio, valid)
        image = heatmap(ratio, valid, low=low, high=high, cell_px=self.cell_px)
        return Frame(image, session.summary(self.min_expected, (low, high)))

    def trails(self) -> dict[str, TrailMarker]:
        """The neutron trail of every pod, coloured on one scale over all pods."""
        rates = np.array(
            [point.neutron_rate_hz for session in self.sessions.values() for point in session.trail], dtype=np.float64
        )
        low, high = auto_scale(rates, np.ones(rates.shape, dtype=np.bool_))
        markers = {}
        for capsule_id, session in self.sessions.items():
            points = tuple(session.trail)
            values = np.array([point.neutron_rate_hz for point in points], dtype=np.float64)
            markers[capsule_id] = TrailMarker(points, colors(values, low, high).reshape(len(points), 3))
        return markers
