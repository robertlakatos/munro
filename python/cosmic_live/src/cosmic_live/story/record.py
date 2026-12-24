"""Record the story mission once with the real emulator and mappers, for smooth replay in the browser (T14).

The recorder steps the emulator through the mission scenario like the live runner (T13): the analysis sees
only raw muon events, housekeeping and pod poses; ``sim/truth`` records are dropped unread. Every
``FRAME_PERIOD_S`` of simulated time it stores a snapshot of the maps, including the positions still being
measured. It also keeps a small sample of the detected muon events (their pixel offsets give the
directions the browser draws) and the rates of every housekeeping message.

The muon maps use every imaging position. The moisture map uses the neutron pod only, while it rides on the
carrier's deck (``SURVEY_MIN_Z_M``): that is the park survey. Each pod's exposure at a position is counted
from the pose stream, step by step (:meth:`StoryRun.histogram`).

**Output** (one directory, read by :mod:`cosmic_live.story.server` and ``web/app.js``):

- ``site.json``: the as-designed geometry, layers, grids, gold maps, defects and model paths;
- ``story.json``: the mission (carrier and pod keys, activities, rounds, park stops), frame times, the
  defect scores per frame, committed positions, rates and the event index;
- ``maps.bin``: per frame, for each layer the excess (int8, ``EXCESS_STEP``) and √weight (uint8,
  ``SQRT_WEIGHT_STEP``), then the moisture (uint8, ``THETA_STEP``) and its confidence (uint8, 1/255:
  1 − exp(−footprint-weighted exposure / ``MOISTURE_EXPOSURE_SCALE_S``), an absolute display scale);
  every plane row-major with x fastest (index iy·nx + ix);
- ``histograms.npz``: the telescope histograms of the finished positions, for offline analysis.
- ``events.bin``: sampled muon events, 8 bytes each (float32 real time, uint8 pod, int8 Δi, int8 Δj, pad).

Times in the output are real (exposure) seconds: simulated time × time acceleration.
"""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import numpy as np
import numpy.typing as npt

from cosmic_analysis.layers import DesignExpectation, LayeredDensityMapper
from cosmic_analysis.mapping import GridSpec, MoistureMapper
from cosmic_analysis.session import PlanarPose
from cosmic_analysis.telescope import SEPARATION_M, TransmissionHistogram, open_sky_rate_hz, pixel_offset
from cosmic_analysis.viewer import Viewer, yaw_rad
from cosmic_core.channels import BAR_WIDTH_M
from cosmic_emulator import records
from cosmic_emulator.backends import Backend
from cosmic_emulator.emulator import Emulator
from cosmic_emulator.loader import build_emulator
from cosmic_emulator.poses import Pose
from cosmic_live.run import NEUTRON_MODULE_HEIGHT_M, TELESCOPE_HEIGHT_M, _hits
from cosmic_live.story import gold
from cosmic_live.story.site import LAYER_PRIMS, StoryPlan
from cosmic_planner import mission as missions

FloatArray = npt.NDArray[np.float64]
IntArray = npt.NDArray[np.int64]

RECORDING_FORMAT: Final = 1
NS_PER_S: Final = 1_000_000_000
#: Simulated seconds between map snapshots (one hour and seven minutes of exposure at 1000×).
FRAME_PERIOD_S: Final = 4.0
#: Muon events kept per pod and bin of simulated time, for the particle display.
EVENT_BIN_S: Final = 0.5
EVENTS_PER_BIN: Final = 16
#: Quantisation of the stored maps.
EXCESS_STEP: Final = 0.002
SQRT_WEIGHT_STEP: Final = 1.0
THETA_STEP: Final = 0.002
GOLD_STEP_KG_M2: Final = 8.0
INT8_LIMIT: Final = 127
UINT8_LIMIT: Final = 255
#: The neutron pod maps the park while it rides on the carrier's deck (deck top 0.474 m, Q55). The imaging
#: pods stand under concrete, which shields and disturbs their soil footprint, and the neutron pod parked at
#: the depot would weigh one spot with days of exposure; with a footprint of about 190 m either would swamp
#: the 2 h park stops in every cell (QUESTIONS.md Q57).
SURVEY_MIN_Z_M: Final = 0.25
#: Telescope histograms of the finished positions: pose (x, y, z, yaw, exposure) and counts (25 × 25).
HISTOGRAM_FILE: Final = "histograms.npz"
#: Footprint-weighted exposure at which the moisture map is drawn at 63 % opacity (display scale only).
MOISTURE_EXPOSURE_SCALE_S: Final = 1800.0
EVENT_DTYPE: Final = np.dtype([("time_s", "<f4"), ("pod", "u1"), ("di", "i1"), ("dj", "i1"), ("pad", "u1")])
CARRIER_MODEL: Final = "assets/munro_carrier_v0/munro_carrier_v0.glb"
POD_MODEL: Final = "assets/cosmic_v0/cosmic_pod_v0.glb"
DECIMALS: Final = 3

Progress = Callable[[float], None]


def _grid_document(grid: GridSpec) -> dict[str, Any]:
    return {"origin_m": [grid.origin_x_m, grid.origin_y_m], "cell_m": grid.cell_m, "nx": grid.nx, "ny": grid.ny}


def _plane(values: FloatArray) -> FloatArray:
    """[ix, iy] array as row-major [iy, ix] (x fastest)."""
    result: FloatArray = np.ascontiguousarray(values.T)
    return result


def _int8(values: FloatArray, step: float) -> bytes:
    return np.clip(np.rint(np.nan_to_num(values) / step), -INT8_LIMIT, INT8_LIMIT).astype(np.int8).tobytes()


def _uint8(values: FloatArray, step: float) -> bytes:
    return np.clip(np.rint(np.nan_to_num(values) / step), 0, UINT8_LIMIT).astype(np.uint8).tobytes()


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


@dataclass
class StoryRun:
    """The emulator and the onboard-style analysis of the mission, stepped in simulated time."""

    plan: StoryPlan
    backend: Backend
    time_ns: int = 0
    emulator: Emulator = field(init=False)
    viewer: Viewer = field(init=False)
    density: LayeredDensityMapper = field(init=False)
    moisture: MoistureMapper = field(init=False)
    poses: dict[str, Pose] = field(init=False, default_factory=dict)
    positions: list[list[Any]] = field(init=False, default_factory=list)
    rates: dict[str, list[list[float]]] = field(init=False, default_factory=dict)
    events: list[tuple[float, int, int, int]] = field(init=False, default_factory=list)
    histograms: list[tuple[float, float, float, float, float, IntArray]] = field(init=False, default_factory=list)
    event_count: int = field(init=False, default=0)
    _bins: dict[tuple[str, int], int] = field(init=False, default_factory=dict)
    _routes: dict[str, tuple[str, str]] = field(init=False, default_factory=dict)
    _last_housekeeping_ns: dict[str, int] = field(init=False, default_factory=dict)
    _exposure_s: dict[str, float] = field(init=False, default_factory=dict)
    _previous_step_ns: int | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        """Build the emulator, the viewer sessions (histograms) and the mappers."""
        inputs = self.plan.inputs
        config = inputs.config
        self.emulator = build_emulator(inputs, self.backend)
        energy = (config.cosmic_ray.muon_energy_min_gev, config.cosmic_ray.muon_energy_max_gev)
        self.viewer = Viewer(config.capsule_ids, open_sky_rate_hz(inputs.tables.energy_threshold, *energy))
        expectation = DesignExpectation(self.plan.design, inputs.tables.energy_threshold, *energy)
        self.density = LayeredDensityMapper(
            self.plan.density_grid, self.plan.layers, expectation, self.viewer.min_expected
        )
        self.moisture = MoistureMapper(self.plan.moisture_grid, self.plan.soil)
        for capsule_id in config.capsule_ids:
            self.rates[capsule_id] = []
            for suffix in (records.MUON_EVENTS, records.HOUSEKEEPING):
                self._routes[records.topic(capsule_id, suffix)] = (capsule_id, suffix)

    @property
    def capsule_ids(self) -> tuple[str, ...]:
        """The pods of the mission."""
        return tuple(self.viewer.sessions)

    @property
    def finished(self) -> bool:
        """True once the mission has ended."""
        return self.time_ns > self.plan.duration_ns

    def real_s(self, time_ns: int | None = None) -> float:
        """Real (exposure) seconds of a simulated time."""
        return (self.time_ns if time_ns is None else time_ns) / NS_PER_S * self.plan.time_acceleration

    @staticmethod
    def telescope_xyz(pose: Pose) -> tuple[float, float, float]:
        """Centre of the telescope of a pod."""
        x, y, z = pose.translation_m
        return (x, y, z + TELESCOPE_HEIGHT_M)

    def _on_pose(self, capsule_id: str, pose: Pose) -> None:
        x, y, z = pose.translation_m
        planar = PlanarPose(x, y, z, yaw_rad(pose.rotation_xyzw))
        session = self.viewer.sessions[capsule_id]
        previous = self.poses.get(capsule_id)
        if previous is not None and session.pose is not None and planar.differs(session.pose):
            exposure = self._exposure_s.get(capsule_id, 0.0)
            histogram = self.histogram(capsule_id)
            added = self.density.add(self.telescope_xyz(previous), session.pose.yaw_rad, histogram)
            if added:
                self.histograms.append(
                    (*self.telescope_xyz(previous), session.pose.yaw_rad, exposure, histogram.counts.copy())
                )
            self._exposure_s[capsule_id] = 0.0
            if exposure >= self.density.min_exposure_s:
                px, py, _ = previous.translation_m
                self.positions.append([round(self.real_s(), DECIMALS), capsule_id, px, py, added])
        self.viewer.on_pose(capsule_id, planar)
        self.poses[capsule_id] = pose

    def histogram(self, capsule_id: str) -> TransmissionHistogram:
        """The pod's histogram at its current pose with the exposure counted from the pose stream.

        The viewer counts exposure between housekeeping messages (1 Hz of simulation time, QUESTIONS.md
        Q50), which at a time acceleration of 1000 is 1000 s: up to 3 % of a 10 h position. Here every
        emulator step at the pose adds its interval, so the exposure matches the events exactly (Q56).
        """
        histogram = self.viewer.sessions[capsule_id].histogram
        return dataclasses.replace(histogram, exposure_s=self._exposure_s.get(capsule_id, 0.0))

    def step(self) -> None:
        """Advance one emulator step."""
        scenario = self.plan.scenario
        poses = {c: scenario.capsules[c].trajectory.at(self.time_ns) for c in self.capsule_ids}
        for capsule_id, pose in poses.items():
            self._on_pose(capsule_id, pose)
        if self._previous_step_ns is not None:  # the emulator's first step starts its clock: no events
            interval_s = self.real_s(self.time_ns - self._previous_step_ns)
            for capsule_id in self.capsule_ids:
                self._exposure_s[capsule_id] = self._exposure_s.get(capsule_id, 0.0) + interval_s
        self._previous_step_ns = self.time_ns
        for message in self.emulator.step(self.time_ns, poses):
            route = self._routes.get(message.topic)
            if route is None:
                continue  # neutron pulses (counted by the housekeeping), IMU and sim/truth: not used
            capsule_id, suffix = route
            if suffix == records.MUON_EVENTS:
                hits = _hits(message.record)
                self.viewer.on_event(capsule_id, hits)
                self.event_count += 1
                self._sample(capsule_id, int(message.record.header.stamp_ns), hits)
            else:
                self._on_housekeeping(capsule_id, message.record, poses[capsule_id])
        self.time_ns += self.plan.step_ns

    def _sample(self, capsule_id: str, stamp_ns: int, hits: Any) -> None:
        key = (capsule_id, int(stamp_ns / NS_PER_S / EVENT_BIN_S))
        if self._bins.get(key, 0) >= EVENTS_PER_BIN:
            return
        offset = pixel_offset(hits)
        if offset is None:
            return
        self._bins[key] = self._bins.get(key, 0) + 1
        self.events.append((self.real_s(stamp_ns), self.capsule_ids.index(capsule_id), offset[0], offset[1]))

    def _on_housekeeping(self, capsule_id: str, housekeeping: Any, pose: Pose) -> None:
        stamp_ns = int(housekeeping.header.stamp_ns)
        acceleration = float(housekeeping.time_acceleration)
        neutron_rate = float(housekeeping.neutron_rate_hz)
        self.viewer.on_housekeeping(capsule_id, stamp_ns, acceleration, neutron_rate)
        self.rates[capsule_id].append(
            [round(self.real_s(stamp_ns), DECIMALS), float(housekeeping.muon_rate_hz), neutron_rate]
        )
        previous_ns = self._last_housekeeping_ns.get(capsule_id)
        self._last_housekeeping_ns[capsule_id] = stamp_ns
        if previous_ns is None or stamp_ns <= previous_ns:
            return
        x, y, z = pose.translation_m
        if capsule_id != self.plan.mission.neutron_capsule or z < SURVEY_MIN_Z_M:
            return  # only the neutron pod riding on the deck maps the park (module docstring)
        exposure_s = (stamp_ns - previous_ns) / NS_PER_S * acceleration
        self.moisture.add(
            x,
            y,
            counts=neutron_rate * exposure_s,
            exposure_s=exposure_s,
            pressure_pa=float(housekeeping.pressure_pa),
            humidity_g_m3=float(housekeeping.absolute_humidity_g_m3),
            module_height_m=z + NEUTRON_MODULE_HEIGHT_M,
        )

    def density_parts(self) -> tuple[FloatArray, FloatArray]:
        """(Σ weight·residual, Σ weight) per layer, with the positions still being measured."""
        extra = []
        for capsule_id, session in self.viewer.sessions.items():
            pose = self.poses.get(capsule_id)
            histogram = self.histogram(capsule_id)
            if pose is None or session.pose is None or histogram.exposure_s < self.density.min_exposure_s:
                continue
            data = self.density.measure(self.telescope_xyz(pose), session.pose.yaw_rad, histogram)
            if data is not None:
                extra.append(data)
        return self.density.parts(extra)


def site_document(plan: StoryPlan, gold_layers: FloatArray) -> dict[str, Any]:
    """``site.json``: everything static the browser draws."""
    raster = plan.inputs.raster
    labels = dict(LAYER_PRIMS)
    structures = {b.path for b in plan.design if b.low_m[2] > 0.0}
    defects = gold.defects()
    return {
        "format": RECORDING_FORMAT,
        "title": "Munro story demo: bridge, garage and park",
        "terrain_half_m": plan.moisture_grid.nx * plan.moisture_grid.cell_m / 2,
        "boxes": [
            {
                "path": b.path,
                "low_m": b.low_m,
                "high_m": b.high_m,
                "material": b.material_id,
                "kind": "structure" if b.path in structures else "obstacle",
            }
            for b in plan.design
        ],
        "layers": [
            {
                "name": layer.name,
                "label": labels.get(layer.name, layer.name),
                "low_m": layer.survey.low_m,
                "high_m": layer.survey.high_m,
                "height_m": layer.survey.height_m,
            }
            for layer in plan.layers
        ],
        "density_grid": _grid_document(plan.density_grid),
        "moisture_grid": _grid_document(plan.moisture_grid),
        "gold": {
            "layers": [_b64(_int8(_plane(g), GOLD_STEP_KG_M2)) for g in gold_layers],
            "step_kg_m2": GOLD_STEP_KG_M2,
            "moisture": None
            if raster is None
            else {
                "data": _b64(_uint8(raster.vwc_m3_m3, THETA_STEP)),  # [iy, ix] already, x fastest
                "step": THETA_STEP,
                "origin_m": list(raster.origin_m),
                "cell_m": raster.resolution_m,
                "nx": int(raster.vwc_m3_m3.shape[1]),
                "ny": int(raster.vwc_m3_m3.shape[0]),
            },
        },
        "defects": [
            {
                "name": d.name,
                "kind": d.kind,
                "structure": d.structure,
                "centre_m": d.centre_m,
                "size_m": d.size_m,
                "fill": d.fill_material,
            }
            for d in defects
        ],
        "capsules": {"imaging": list(plan.mission.imaging_capsules), "neutron": plan.mission.neutron_capsule},
        "all_capsules": list(plan.inputs.config.capsule_ids),
        "depot_m": list(plan.plan.depot_m),
        "positions_m": [list(p) for p in plan.plan.positions_m],
        "models": {"carrier": "/" + CARRIER_MODEL, "pod": "/" + POD_MODEL},
        "telescope": {"bar_width_m": BAR_WIDTH_M, "separation_m": SEPARATION_M},
        "carrier": {
            "radius_m": missions.CARRIER_RADIUS_M,
            "deck_top_m": missions.DECK_TOP_M,
            "pod_on_deck_x_m": missions.POD_ON_DECK_X_M,
            "place_reach_m": missions.PLACE_REACH_M,
        },
        "time_acceleration": plan.time_acceleration,
        "excess_step": EXCESS_STEP,
        "sqrt_weight_step": SQRT_WEIGHT_STEP,
        "theta_step": THETA_STEP,
        "detection_sigma": gold.DETECTION_SIGMA,
    }


def mission_document(mission: missions.Mission) -> dict[str, Any]:
    """The mission part of ``story.json``."""
    return {
        "duration_s": mission.duration_s,
        "carrier": [[round(k.time_s, DECIMALS), k.x_m, k.y_m, k.yaw_rad] for k in mission.carrier],
        "pods": {
            c: [[round(k.time_s, DECIMALS), k.x_m, k.y_m, k.z_m] for k in keys] for c, keys in mission.pods.items()
        },
        "activities": [[a.start_s, a.end_s, a.kind, a.label, a.capsule] for a in mission.activities],
        "rounds": [list(r) for r in mission.rounds],
        "park_stops": [[s.start_s, s.end_s, s.x_m, s.y_m] for s in mission.park_stops],
    }


def record(plan: StoryPlan, backend: Backend, out_dir: Path, progress: Progress | None = None) -> None:
    """Run the mission with the emulator and write the recording (module docstring) into ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "story.json").unlink(missing_ok=True)  # an interrupted recording must not look finished
    run = StoryRun(plan, backend)
    gold_layers = gold.layer_gold(plan.inputs.scene, plan.design, plan.layers, plan.density_grid)
    defects = gold.defects()
    frame_ns = round(FRAME_PERIOD_S * NS_PER_S)
    next_frame_ns = 0
    frame_times: list[float] = []
    scores: list[list[float]] = []
    found: list[list[bool]] = []
    duration_ns = plan.duration_ns
    with (out_dir / "maps.bin").open("wb") as maps:
        while True:
            done = run.finished
            if run.time_ns >= next_frame_ns or done:
                sums, weights = run.density_parts()
                values = np.divide(sums, weights, out=np.zeros_like(sums), where=weights > 0.0)
                for index in range(len(plan.layers)):
                    maps.write(_int8(_plane(values[index]), EXCESS_STEP))
                    maps.write(_uint8(_plane(np.sqrt(weights[index])), SQRT_WEIGHT_STEP))
                maps.write(_uint8(_plane(run.moisture.moisture_m3_m3()), THETA_STEP))
                shown = 1.0 - np.exp(-run.moisture.exposure_s / MOISTURE_EXPOSURE_SCALE_S)
                maps.write(_uint8(_plane(shown), 1.0 / UINT8_LIMIT))
                frame_times.append(round(run.real_s(), DECIMALS))
                frame_scores = [
                    gold.score(d, plan.layers, plan.density_grid, sums=sums, weights=weights, gold=gold_layers)
                    for d in defects
                ]
                scores.append([round(s.significance, 2) for s in frame_scores])
                found.append([s.found for s in frame_scores])
                next_frame_ns += frame_ns
                if progress is not None:
                    progress(min(1.0, run.time_ns / duration_ns))
            if done:
                break
            run.step()
    events = np.array(run.events, dtype=[("time_s", "<f8"), ("pod", "u1"), ("di", "i1"), ("dj", "i1")])
    packed = np.zeros(len(events), dtype=EVENT_DTYPE)
    for name in ("time_s", "pod", "di", "dj"):
        packed[name] = events[name]
    packed.tofile(out_dir / "events.bin")
    if run.histograms:  # finished positions, for offline analysis of the maps (not served)
        np.savez_compressed(
            out_dir / HISTOGRAM_FILE,
            pose=np.array([h[:5] for h in run.histograms]),
            counts=np.stack([h[5] for h in run.histograms]),
        )
    story = {
        "format": RECORDING_FORMAT,
        **mission_document(plan.mission),
        "frames": {"times_s": frame_times, "layers": len(plan.layers)},
        "scores": {"names": [d.name for d in defects], "significance": scores, "found": found},
        "positions": run.positions,
        "rates": run.rates,
        "events": {"count": len(packed), "detected": run.event_count, "bin_s": EVENT_BIN_S * plan.time_acceleration,
                   "per_bin": EVENTS_PER_BIN, "pods": list(run.capsule_ids)},
    }  # fmt: skip
    (out_dir / "site.json").write_text(json.dumps(site_document(plan, gold_layers)), encoding="utf-8")
    (out_dir / "story.json").write_text(json.dumps(story), encoding="utf-8")


def cache_key(plan: StoryPlan, settings: dict[str, Any]) -> str:
    """Hash of everything a recording depends on: scene files, tables, settings and the recorder version."""
    digest = hashlib.sha256()
    scene_dir = (plan.root / "scenes" / "bridge_garage_park").resolve()
    for path in sorted(scene_dir.iterdir()):
        if path.is_file():
            digest.update(path.name.encode())
            digest.update(path.read_bytes())
    for path in sorted((plan.root / "tables").glob("*.h5")):
        digest.update(path.name.encode())
        digest.update(str(path.stat().st_size).encode())
    digest.update(json.dumps({**settings, "format": RECORDING_FORMAT}, sort_keys=True).encode())
    for module in (missions.__file__, gold.__file__, __file__):
        if module is not None:
            digest.update(Path(module).read_bytes())
    return digest.hexdigest()[:16]


def finished(out_dir: Path) -> bool:
    """Whether a complete recording exists in ``out_dir``."""
    return all((out_dir / name).is_file() for name in ("site.json", "story.json", "maps.bin", "events.bin"))


def frame_bytes(plan: StoryPlan) -> int:
    """Size of one map frame in ``maps.bin``."""
    density = plan.density_grid.nx * plan.density_grid.ny
    moisture = plan.moisture_grid.nx * plan.moisture_grid.ny
    return 2 * density * len(plan.layers) + 2 * moisture


def frames_expected(plan: StoryPlan) -> int:
    """Number of frames a full recording holds."""
    return math.floor(plan.duration_ns / (FRAME_PERIOD_S * NS_PER_S)) + 2
