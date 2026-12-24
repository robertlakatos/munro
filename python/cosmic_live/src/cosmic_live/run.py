"""A live run: the emulator steps through the demo's scripted poses, the onboard-style analysis follows.

The analysis sees only the raw topics (muon events, housekeeping) and the pod poses, as onboard software
on the carrier would (CLAUDE.md section 5 rule 8): the ``sim/truth`` records the emulator also produces are
dropped here, unread. Everything is driven by simulation time, so the maps of a run depend only on the
seed, the scene and the scripted poses, never on how fast the wall clock lets the run go.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Final

from cosmic_analysis.mapping import DensityMapper, MoistureMapper
from cosmic_analysis.session import PlanarPose
from cosmic_analysis.telescope import BOTTOM_PLANE, TOP_PLANE, FloatArray, Hit, open_sky_rate_hz, plane_height_m
from cosmic_analysis.viewer import Frame, TrailMarker, Viewer, yaw_rad
from cosmic_core.frames import CAPSULE_FOOTPRINT, MUON_DETECTOR_LINK, NEUTRON_DETECTOR_LINK, translation_m
from cosmic_emulator import records
from cosmic_emulator.backends import Backend
from cosmic_emulator.emulator import Emulator
from cosmic_emulator.loader import build_emulator
from cosmic_emulator.poses import Pose
from cosmic_live.presets import Demo

NS_PER_S: Final = 1_000_000_000
#: A pod whose footprint is this far above the floor rides on the carrier deck (placeholder carrier, ADR-0004).
CARRIED_HEIGHT_M: Final = 0.2
#: Height of the telescope centre above the footprint: detector link plus the middle of planes 0 and 2.
TELESCOPE_HEIGHT_M: Final = translation_m(MUON_DETECTOR_LINK, CAPSULE_FOOTPRINT)[2] + 0.5 * (
    plane_height_m(TOP_PLANE) + plane_height_m(BOTTOM_PLANE)
)
NEUTRON_MODULE_HEIGHT_M: Final = translation_m(NEUTRON_DETECTOR_LINK, CAPSULE_FOOTPRINT)[2]


@dataclass(frozen=True, slots=True)
class Rates:
    """The rates of a pod's latest housekeeping message."""

    time_s: float
    muon_rate_hz: float
    neutron_rate_hz: float


@dataclass
class LiveRun:
    """The emulator and the analysis of one demo, stepped in simulation time."""

    demo: Demo
    backend: Backend
    time_ns: int = 0
    emulator: Emulator = field(init=False)
    viewer: Viewer = field(init=False)
    density: DensityMapper | None = field(init=False)
    moisture: MoistureMapper | None = field(init=False)
    rates: dict[str, Rates] = field(init=False, default_factory=dict)
    poses: dict[str, Pose] = field(init=False, default_factory=dict)
    carrier_xy_m: tuple[float, float] | None = field(init=False, default=None)
    events: int = field(init=False, default=0)
    _routes: dict[str, tuple[str, str]] = field(init=False, default_factory=dict)
    _last_housekeeping_ns: dict[str, int] = field(init=False, default_factory=dict)

    def __post_init__(self) -> None:
        """Build the emulator, the viewer sessions and the mappers."""
        inputs = self.demo.inputs
        self.emulator = build_emulator(inputs, self.backend)
        config = inputs.config
        expected = open_sky_rate_hz(
            inputs.tables.energy_threshold,
            config.cosmic_ray.muon_energy_min_gev,
            config.cosmic_ray.muon_energy_max_gev,
        )
        self.viewer = Viewer(config.capsule_ids, expected)
        self.density = (
            DensityMapper(self.demo.density_grid, self.demo.structure, self.viewer.min_expected)
            if self.demo.density_grid is not None and self.demo.structure is not None
            else None
        )
        self.moisture = (
            MoistureMapper(self.demo.moisture_grid, self.demo.soil)
            if self.demo.moisture_grid is not None and self.demo.soil is not None
            else None
        )
        for capsule_id in config.capsule_ids:
            for suffix in (records.MUON_EVENTS, records.HOUSEKEEPING):
                self._routes[records.topic(capsule_id, suffix)] = (capsule_id, suffix)

    @property
    def capsule_ids(self) -> tuple[str, ...]:
        """The pods of the run."""
        return tuple(self.viewer.sessions)

    @property
    def finished(self) -> bool:
        """True once the scripted poses have ended."""
        return self.time_ns > self.demo.duration_ns

    def _telescope_xyz(self, pose: Pose) -> tuple[float, float, float]:
        x, y, z = pose.translation_m
        return (x, y, z + TELESCOPE_HEIGHT_M)

    def _on_pose(self, capsule_id: str, pose: Pose) -> None:
        x, y, z = pose.translation_m
        planar = PlanarPose(x, y, z, yaw_rad(pose.rotation_xyzw))
        session = self.viewer.sessions[capsule_id]
        previous = self.poses.get(capsule_id)
        ends = session.pose is not None and planar.differs(session.pose)
        if self.density is not None and previous is not None and session.pose is not None and ends:
            # The position ends: its histogram goes into the map before the session restarts.
            self.density.add(self._telescope_xyz(previous), session.pose.yaw_rad, session.histogram)
        self.viewer.on_pose(capsule_id, planar)
        self.poses[capsule_id] = pose
        # The demo scenes have their floor at z = 0.
        if z > CARRIED_HEIGHT_M:
            self.carrier_xy_m = (x, y)

    def step(self) -> int:
        """Advance one emulator step; return the number of muon events it produced."""
        poses = {c: self.demo.scenario.capsules[c].trajectory.at(self.time_ns) for c in self.capsule_ids}
        for capsule_id, pose in poses.items():
            self._on_pose(capsule_id, pose)
        events = 0
        for message in self.emulator.step(self.time_ns, poses):
            route = self._routes.get(message.topic)
            if route is None:
                continue  # neutron pulses (counted by the housekeeping), IMU and sim/truth: not used
            capsule_id, suffix = route
            if suffix == records.MUON_EVENTS:
                self.viewer.on_event(capsule_id, _hits(message.record))
                events += 1
            else:
                self._on_housekeeping(capsule_id, message.record, poses[capsule_id])
        self.events += events
        self.time_ns += self.demo.step_ns
        return events

    def _on_housekeeping(self, capsule_id: str, housekeeping: Any, pose: Pose) -> None:
        stamp_ns = int(housekeeping.header.stamp_ns)
        acceleration = float(housekeeping.time_acceleration)
        self.viewer.on_housekeeping(capsule_id, stamp_ns, acceleration, float(housekeeping.neutron_rate_hz))
        self.rates[capsule_id] = Rates(
            stamp_ns / NS_PER_S, float(housekeeping.muon_rate_hz), float(housekeeping.neutron_rate_hz)
        )
        previous_ns = self._last_housekeeping_ns.get(capsule_id)
        self._last_housekeeping_ns[capsule_id] = stamp_ns
        if self.moisture is None or previous_ns is None or stamp_ns <= previous_ns:
            return
        exposure_s = (stamp_ns - previous_ns) / NS_PER_S * acceleration
        x, y, z = pose.translation_m
        self.moisture.add(
            x,
            y,
            counts=float(housekeeping.neutron_rate_hz) * exposure_s,
            exposure_s=exposure_s,
            pressure_pa=float(housekeeping.pressure_pa),
            humidity_g_m3=float(housekeeping.absolute_humidity_g_m3),
            module_height_m=z + NEUTRON_MODULE_HEIGHT_M,
        )

    def density_map(self) -> tuple[FloatArray, FloatArray] | None:
        """The muon map with the pods' current, unfinished positions included (None without imaging)."""
        if self.density is None:
            return None
        extra: tuple[FloatArray, FloatArray] | None = None
        for capsule_id, session in self.viewer.sessions.items():
            pose = self.poses.get(capsule_id)
            if pose is None or session.pose is None or session.histogram.exposure_s < self.density.min_exposure_s:
                continue
            sums, weights = self.density.project(self._telescope_xyz(pose), session.pose.yaw_rad, session.histogram)
            extra = (sums, weights) if extra is None else (extra[0] + sums, extra[1] + weights)
        return self.density.relative_map(extra)

    def frames(self) -> dict[str, Frame]:
        """Heat map and summary of every pod."""
        return {capsule_id: self.viewer.frame(capsule_id) for capsule_id in self.capsule_ids}

    def trails(self) -> dict[str, TrailMarker]:
        """Neutron trail of every pod."""
        return self.viewer.trails()

    def heading_rad(self, capsule_id: str) -> float:
        """Heading of a pod (0 before its first pose)."""
        pose = self.poses.get(capsule_id)
        return yaw_rad(pose.rotation_xyzw) if pose is not None else 0.0

    def time_s(self) -> float:
        """Simulation time of the next step."""
        return self.time_ns / NS_PER_S


def _hits(event: Any) -> list[Hit]:
    return [Hit(hit.plane, hit.layer, hit.bar, hit.amplitude_pe) for hit in event.hits]
