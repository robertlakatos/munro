"""One pod of the story mission, emulated on its own: the part of a recording that can run in parallel (T14).

Every pod has its own random streams and every pod's geometry stays in the emulator's scene (ADR-0003), so
a pod's records do not depend on which process emulates it. :func:`run_pod` steps the emulator through the
whole mission for one pod, with every pod's pose but only that pod's records and no ``sim/truth``, and
keeps what the maps need, each item tagged with the index of the emulator step that produced it:

- at every map frame, the histogram of the position being measured (:class:`Snapshot`);
- every finished measurement position (:class:`FinishedPosition`);
- a sample of the detected muon events for the particle display, and the housekeeping rates;
- for the neutron pod, the moisture samples of the park survey (:class:`MoistureSample`).

:mod:`cosmic_live.story.record` merges the pods in step and pod order, which is the order a single
emulator would have produced, so the result does not depend on how many processes ran.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from cosmic_analysis.mapping import MIN_POSITION_EXPOSURE_S
from cosmic_analysis.session import PlanarPose
from cosmic_analysis.telescope import TransmissionHistogram, open_sky_rate_hz, pixel_offset
from cosmic_analysis.viewer import Viewer, yaw_rad
from cosmic_emulator import records
from cosmic_emulator.backends import Backend, make_backend
from cosmic_emulator.emulator import Emulator
from cosmic_emulator.loader import Inputs, build_emulator
from cosmic_emulator.poses import Pose
from cosmic_emulator.scenario import Scenario
from cosmic_live.run import NEUTRON_MODULE_HEIGHT_M, TELESCOPE_HEIGHT_M, _hits
from cosmic_live.story.site import story_inputs

NS_PER_S: Final = 1_000_000_000
#: Muon events kept per pod and bin of simulated time, for the particle display.
EVENT_BIN_S: Final = 0.5
EVENTS_PER_BIN: Final = 16
#: The neutron pod maps the park while it rides on the carrier's deck (deck top 0.474 m, Q55). The imaging
#: pods stand under concrete, which shields and disturbs their soil footprint, and the neutron pod parked at
#: the depot would weigh one spot with days of exposure; with a footprint of about 190 m either would swamp
#: the 2 h park stops in every cell (QUESTIONS.md Q57).
SURVEY_MIN_Z_M: Final = 0.25
#: Decimals of the times stored in the recording.
DECIMALS: Final = 3
#: Emulator backends a pod can run on (T09).
BACKENDS: Final = ("reference", "warp")

Progress = Callable[[float], None]


def make_story_backend(name: str) -> Backend:
    """The emulator backend by name: Warp on the CPU with host random streams, or the reference.

    Raises:
        ValueError: if the name is unknown.
    """
    if name not in BACKENDS:
        raise ValueError(f"unknown backend {name!r}; allowed {BACKENDS}")
    if name == "warp":
        return make_backend("warp", device="cpu", rng="host")
    return make_backend("reference")


@dataclass(frozen=True)
class PodJob:
    """What a process needs to emulate one pod; small and picklable (the inputs are loaded again)."""

    root: Path
    time_acceleration: float
    pods: int
    scenario: Scenario
    step_ns: int
    duration_ns: int
    frame_ns: int
    capsule_id: str
    neutron_capsule: str
    backend: str


@dataclass(frozen=True)
class Snapshot:
    """The position a pod is measuring at a map frame: telescope centre, heading and histogram."""

    telescope_xyz_m: tuple[float, float, float]
    yaw_rad: float
    histogram: TransmissionHistogram


@dataclass(frozen=True)
class FinishedPosition:
    """A measurement position the pod left after at least the minimum exposure."""

    step: int
    real_s: float
    x_m: float
    y_m: float
    telescope_xyz_m: tuple[float, float, float]
    yaw_rad: float
    histogram: TransmissionHistogram


@dataclass(frozen=True)
class MoistureSample:
    """Neutron counts of one housekeeping period of the park survey."""

    step: int
    x_m: float
    y_m: float
    counts: float
    exposure_s: float
    pressure_pa: float
    humidity_g_m3: float
    module_height_m: float


@dataclass
class PodTrack:
    """Everything :func:`run_pod` keeps of one pod (module docstring)."""

    capsule_id: str
    frame_steps: list[int] = field(default_factory=list)
    frames: list[Snapshot | None] = field(default_factory=list)
    finished: list[FinishedPosition] = field(default_factory=list)
    #: Sampled muon events: (step, real s, pod index, Δi, Δj).
    events: list[tuple[int, float, int, int, int]] = field(default_factory=list)
    rates: list[list[float]] = field(default_factory=list)
    moisture: list[MoistureSample] = field(default_factory=list)
    event_count: int = 0


def telescope_xyz(pose: Pose) -> tuple[float, float, float]:
    """Centre of the telescope of a pod."""
    x, y, z = pose.translation_m
    return (x, y, z + TELESCOPE_HEIGHT_M)


@dataclass
class PodRun:
    """The emulator and the onboard-style histogram of one pod, stepped in simulated time."""

    job: PodJob
    inputs: Inputs
    backend: Backend
    time_ns: int = 0
    steps: int = 0
    emulator: Emulator = field(init=False)
    viewer: Viewer = field(init=False)
    track: PodTrack = field(init=False)
    pose: Pose | None = field(init=False, default=None)
    exposure_s: float = field(init=False, default=0.0)
    _capsule_ids: tuple[str, ...] = field(init=False)
    _routes: dict[str, str] = field(init=False, default_factory=dict)
    _bins: dict[int, int] = field(init=False, default_factory=dict)
    _last_housekeeping_ns: int | None = field(init=False, default=None)
    _previous_step_ns: int | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        """Build the emulator for this pod only, without truth, and its viewer session."""
        config = self.inputs.config
        capsule_id = self.job.capsule_id
        self._capsule_ids = config.capsule_ids
        self.emulator = build_emulator(self.inputs, self.backend, active={capsule_id}, truth=False)
        energy = (config.cosmic_ray.muon_energy_min_gev, config.cosmic_ray.muon_energy_max_gev)
        self.viewer = Viewer((capsule_id,), open_sky_rate_hz(self.inputs.tables.energy_threshold, *energy))
        self.track = PodTrack(capsule_id)
        for suffix in (records.MUON_EVENTS, records.HOUSEKEEPING):
            self._routes[records.topic(capsule_id, suffix)] = suffix

    @property
    def finished(self) -> bool:
        """True once the mission has ended."""
        return self.time_ns > self.job.duration_ns

    def real_s(self, time_ns: int | None = None) -> float:
        """Real (exposure) seconds of a simulated time."""
        return (self.time_ns if time_ns is None else time_ns) / NS_PER_S * self.job.time_acceleration

    def histogram(self) -> TransmissionHistogram:
        """The pod's histogram at its current pose with the exposure counted from the pose stream.

        The viewer counts exposure between housekeeping messages (1 Hz of simulation time, QUESTIONS.md
        Q50), which at a time acceleration of 1000 is 1000 s: up to 3 % of a 10 h position. Here every
        emulator step at the pose adds its interval, so the exposure matches the events exactly (Q56).
        The counts are shared with the session: copy them to keep them.
        """
        histogram = self.viewer.sessions[self.job.capsule_id].histogram
        return dataclasses.replace(histogram, exposure_s=self.exposure_s)

    def _kept_histogram(self) -> TransmissionHistogram:
        histogram = self.histogram()
        return dataclasses.replace(histogram, counts=histogram.counts.copy())

    def snapshot(self) -> Snapshot | None:
        """The position being measured, if it has the minimum exposure for the maps."""
        session = self.viewer.sessions[self.job.capsule_id]
        if self.pose is None or session.pose is None or self.exposure_s < MIN_POSITION_EXPOSURE_S:
            return None
        return Snapshot(telescope_xyz(self.pose), session.pose.yaw_rad, self._kept_histogram())

    def _on_pose(self, pose: Pose) -> None:
        x, y, z = pose.translation_m
        planar = PlanarPose(x, y, z, yaw_rad(pose.rotation_xyzw))
        capsule_id = self.job.capsule_id
        session = self.viewer.sessions[capsule_id]
        previous = self.pose
        if previous is not None and session.pose is not None and planar.differs(session.pose):
            if self.exposure_s >= MIN_POSITION_EXPOSURE_S:
                px, py, _ = previous.translation_m
                self.track.finished.append(
                    FinishedPosition(
                        self.steps,
                        self.real_s(),
                        px,
                        py,
                        telescope_xyz(previous),
                        session.pose.yaw_rad,
                        self._kept_histogram(),
                    )
                )
            self.exposure_s = 0.0
        self.viewer.on_pose(capsule_id, planar)
        self.pose = pose

    def step(self) -> None:
        """Advance one emulator step."""
        scenario = self.job.scenario
        poses = {c: scenario.capsules[c].trajectory.at(self.time_ns) for c in self._capsule_ids}
        pose = poses[self.job.capsule_id]
        self._on_pose(pose)
        if self._previous_step_ns is not None:  # the emulator's first step starts its clock: no events
            self.exposure_s += self.real_s(self.time_ns - self._previous_step_ns)
        self._previous_step_ns = self.time_ns
        for message in self.emulator.step(self.time_ns, poses):
            suffix = self._routes.get(message.topic)
            if suffix == records.MUON_EVENTS:
                hits = _hits(message.record)
                self.viewer.on_event(self.job.capsule_id, hits)
                self.track.event_count += 1
                self._sample(int(message.record.header.stamp_ns), hits)
            elif suffix == records.HOUSEKEEPING:
                self._on_housekeeping(message.record, pose)
        self.time_ns += self.job.step_ns
        self.steps += 1

    def _sample(self, stamp_ns: int, hits: Any) -> None:
        key = int(stamp_ns / NS_PER_S / EVENT_BIN_S)
        if self._bins.get(key, 0) >= EVENTS_PER_BIN:
            return
        offset = pixel_offset(hits)
        if offset is None:
            return
        self._bins[key] = self._bins.get(key, 0) + 1
        pod = self._capsule_ids.index(self.job.capsule_id)
        self.track.events.append((self.steps, self.real_s(stamp_ns), pod, offset[0], offset[1]))

    def _on_housekeeping(self, housekeeping: Any, pose: Pose) -> None:
        stamp_ns = int(housekeeping.header.stamp_ns)
        acceleration = float(housekeeping.time_acceleration)
        neutron_rate = float(housekeeping.neutron_rate_hz)
        self.viewer.on_housekeeping(self.job.capsule_id, stamp_ns, acceleration, neutron_rate)
        real_s = round(self.real_s(stamp_ns), DECIMALS)
        self.track.rates.append([real_s, float(housekeeping.muon_rate_hz), neutron_rate])
        previous_ns = self._last_housekeeping_ns
        self._last_housekeeping_ns = stamp_ns
        if previous_ns is None or stamp_ns <= previous_ns:
            return
        x, y, z = pose.translation_m
        if self.job.capsule_id != self.job.neutron_capsule or z < SURVEY_MIN_Z_M:
            return  # only the neutron pod riding on the deck maps the park (module docstring)
        exposure_s = (stamp_ns - previous_ns) / NS_PER_S * acceleration
        self.track.moisture.append(
            MoistureSample(
                self.steps,
                x,
                y,
                counts=neutron_rate * exposure_s,
                exposure_s=exposure_s,
                pressure_pa=float(housekeeping.pressure_pa),
                humidity_g_m3=float(housekeeping.absolute_humidity_g_m3),
                module_height_m=z + NEUTRON_MODULE_HEIGHT_M,
            )
        )

    def run(self, progress: Progress | None = None) -> PodTrack:
        """Step through the whole mission, with a snapshot at every map frame and at the end."""
        next_frame_ns = 0
        while True:
            done = self.finished
            if self.time_ns >= next_frame_ns or done:
                self.track.frame_steps.append(self.steps)
                self.track.frames.append(self.snapshot())
                next_frame_ns += self.job.frame_ns
                if progress is not None:
                    progress(min(1.0, self.time_ns / self.job.duration_ns))
            if done:
                return self.track
            self.step()


def start_pod(job: PodJob) -> PodRun:
    """Load the inputs and build the emulator of one pod."""
    inputs = story_inputs(job.root, time_acceleration=job.time_acceleration, pods=job.pods)
    return PodRun(job, inputs, make_story_backend(job.backend))


def run_pod(job: PodJob, progress: Progress | None = None) -> PodTrack:
    """Emulate one pod through the whole mission (module docstring)."""
    return start_pod(job).run(progress)
