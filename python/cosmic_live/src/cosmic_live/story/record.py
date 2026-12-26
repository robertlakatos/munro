"""Record the story mission once with the real emulator and mappers, for smooth replay in the browser (T14).

The recorder steps the emulator through the mission scenario like the live runner (T13): the analysis sees
only raw muon events, housekeeping and pod poses; the emulator does not even produce ``sim/truth``. Each
pod runs in its own process (:mod:`cosmic_live.story.pods`); the pods are then merged in step and pod
order, the order one emulator would have produced, so the recording does not depend on the number of
processes. Every ``FRAME_PERIOD_S`` of simulated time it stores a snapshot of the maps, including the
positions still being measured. It also keeps a small sample of the detected muon events (their pixel
offsets give the directions the browser draws) and the rates of every housekeeping message.

The muon maps use every imaging position. The moisture map uses the neutron pod only, while it rides on the
carrier's deck (``pods.SURVEY_MIN_Z_M``): that is the park survey (with one pod, also its stops under the
structures). Each pod's exposure at a position is counted from the pose stream, step by step
(:meth:`cosmic_live.story.pods.PodRun.histogram`). The moisture mapper corrects for the structures above
the soil with the shielding of the design (T15, ``docs/physics_models.md`` §4.8): the robot knows the
drawings, not the defects.

Every frame also stores how well each map agrees with the gold (:func:`cosmic_live.story.gold.map_overlap`,
:func:`cosmic_live.story.gold.moisture_error`): the recorder may read the truth for scoring, the mappers
never do.

**Output** (one directory, read by :mod:`cosmic_live.story.server` and ``web/app.js``):

- ``site.json``: the as-designed geometry, layers, grids, gold maps, defects and model paths;
- ``story.json``: the mission (carrier and pod keys, activities, rounds, park stops), frame times, the
  defect scores, layer overlaps and moisture errors per frame, the final moisture error of the best constant
  map, the coefficients of the layer mapper's shared fit, committed positions, rates and the event index;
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
import hashlib
import json
import math
import multiprocessing
import os
from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_EXCEPTION, Future, ProcessPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import numpy as np
import numpy.typing as npt

from cosmic_analysis.layers import DesignExpectation, LayeredDensityMapper, design_solids, shared_fit
from cosmic_analysis.mapping import GridSpec, MoistureMapper, cell_shielding
from cosmic_analysis.telescope import SEPARATION_M
from cosmic_analysis.viewer import DEFAULT_MIN_EXPECTED
from cosmic_core.channels import BAR_WIDTH_M
from cosmic_emulator import MODEL_VERSION
from cosmic_emulator.shielding import shielding_raster
from cosmic_live.story import gold, pods, site
from cosmic_live.story.pods import (
    DECIMALS,
    EVENT_BIN_S,
    EVENTS_PER_BIN,
    FinishedPosition,
    MoistureSample,
    PodJob,
    PodTrack,
    run_pod,
)
from cosmic_live.story.site import LAYER_PRIMS, StoryPlan
from cosmic_planner import mission as missions

FloatArray = npt.NDArray[np.float64]
IntArray = npt.NDArray[np.int64]

RECORDING_FORMAT: Final = 2
NS_PER_S: Final = 1_000_000_000
#: Simulated seconds between map snapshots (one hour and seven minutes of exposure at 1000×).
FRAME_PERIOD_S: Final = 4.0
#: Quantisation of the stored maps.
EXCESS_STEP: Final = 0.002
SQRT_WEIGHT_STEP: Final = 1.0
THETA_STEP: Final = 0.002
GOLD_STEP_KG_M2: Final = 8.0
INT8_LIMIT: Final = 127
UINT8_LIMIT: Final = 255
#: Telescope histograms of the finished positions: pose (x, y, z, yaw, exposure) and counts (25 × 25).
HISTOGRAM_FILE: Final = "histograms.npz"
#: Footprint-weighted exposure at which the moisture map is drawn at 63 % opacity (display scale only).
MOISTURE_EXPOSURE_SCALE_S: Final = 1800.0
EVENT_DTYPE: Final = np.dtype([("time_s", "<f4"), ("pod", "u1"), ("di", "i1"), ("dj", "i1"), ("pad", "u1")])
CARRIER_MODEL: Final = "assets/munro_carrier_v0/munro_carrier_v0.glb"
POD_MODEL: Final = "assets/cosmic_v0/cosmic_pod_v0.glb"
#: Share of the progress bar for the emulation; the rest is the merge of the pods into map frames.
EMULATION_SHARE: Final = 0.97
#: Seconds between progress reports while the pod processes run.
PROGRESS_POLL_S: Final = 1.0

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
        "pods": plan.pods,
        "skipped_m": [list(p) for p in plan.skipped_m],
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


def pod_jobs(plan: StoryPlan, backend: str) -> list[PodJob]:
    """One job per pod of the mission, in the environment file's order."""
    capsule_ids = plan.inputs.config.capsule_ids
    return [
        PodJob(
            plan.root,
            plan.time_acceleration,
            len(capsule_ids),
            plan.scenario,
            plan.step_ns,
            plan.duration_ns,
            round(FRAME_PERIOD_S * NS_PER_S),
            capsule_id,
            plan.mission.neutron_capsule,
            backend,
        )
        for capsule_id in capsule_ids
    ]


def default_workers(pods: int) -> int:
    """Processes for a recording: one per pod, at most one per CPU."""
    return max(1, min(pods, os.cpu_count() or 1))


_shared_progress: Any = None


def _init_worker(shared: Any) -> None:
    global _shared_progress  # noqa: PLW0603 - set once per worker process by the pool
    _shared_progress = shared


def _pod_worker(index: int, job: PodJob) -> PodTrack:
    def report(fraction: float) -> None:
        _shared_progress[index] = fraction

    return run_pod(job, report)


def run_pods(jobs: Sequence[PodJob], workers: int, progress: Progress | None = None) -> list[PodTrack]:
    """Emulate every pod, in ``workers`` processes (in this process if 1); progress is the mean fraction."""

    def report(fractions: Sequence[float]) -> None:
        if progress is not None:
            progress(EMULATION_SHARE * sum(fractions) / len(jobs))

    if workers <= 1:
        done: list[float] = [0.0] * len(jobs)
        tracks = []
        for index, job in enumerate(jobs):

            def each(fraction: float, index: int = index) -> None:
                done[index] = fraction
                report(done)

            tracks.append(run_pod(job, each))
        return tracks
    context = multiprocessing.get_context("spawn")  # no fork: Warp and NumPy may hold threads
    shared = context.Array("d", len(jobs), lock=False)
    with ProcessPoolExecutor(workers, mp_context=context, initializer=_init_worker, initargs=(shared,)) as pool:
        futures = [pool.submit(_pod_worker, index, job) for index, job in enumerate(jobs)]
        pending: set[Future[PodTrack]] = set(futures)
        while pending:
            _, pending = wait(pending, timeout=PROGRESS_POLL_S, return_when=FIRST_EXCEPTION)
            report(list(shared))
        return [future.result() for future in futures]


def design_shielding(plan: StoryPlan) -> FloatArray | None:
    """Mean shielding factor of the design's structures in every moisture-map cell (None: no structure)."""
    raster = shielding_raster(design_solids(plan.design), ground_z_m=plan.site.floor_z_m)
    return None if raster is None else cell_shielding(plan.moisture_grid, raster)


@dataclass
class PodMerge:
    """The pods' tracks merged in step and pod order into the maps (module docstring)."""

    plan: StoryPlan
    tracks: list[PodTrack]
    density: LayeredDensityMapper = field(init=False)
    moisture: MoistureMapper = field(init=False)
    positions: list[list[Any]] = field(init=False, default_factory=list)
    histograms: list[tuple[float, float, float, float, float, IntArray]] = field(init=False, default_factory=list)
    _finished: list[tuple[int, int, FinishedPosition]] = field(init=False)
    _samples: list[tuple[int, MoistureSample]] = field(init=False)

    def __post_init__(self) -> None:
        """Build the mappers and order the finished positions and moisture samples by step, then pod."""
        inputs = self.plan.inputs
        config = inputs.config
        energy = (config.cosmic_ray.muon_energy_min_gev, config.cosmic_ray.muon_energy_max_gev)
        expectation = DesignExpectation(self.plan.design, inputs.tables.energy_threshold, *energy)
        self.density = LayeredDensityMapper(self.plan.density_grid, self.plan.layers, expectation, DEFAULT_MIN_EXPECTED)
        self.moisture = MoistureMapper(self.plan.moisture_grid, self.plan.soil, design_shielding(self.plan))
        # stable ascending sort, then reversed into stacks popped from the end: the track order is kept
        self._finished = sorted(
            ((f.step, pod, f) for pod, track in enumerate(self.tracks) for f in track.finished),
            key=lambda item: item[:2],
        )
        self._finished.reverse()
        self._samples = sorted(((m.step, m) for track in self.tracks for m in track.moisture), key=lambda item: item[0])
        self._samples.reverse()
        if any(track.frame_steps != self.frame_steps for track in self.tracks):
            raise RuntimeError("the pods disagree on the map frames")  # same scenario and steps: cannot happen

    @property
    def frame_steps(self) -> list[int]:
        """Emulator steps done before each map frame."""
        return self.tracks[0].frame_steps

    def advance(self, step: int) -> None:
        """Add every finished position and moisture sample of the steps before ``step``."""
        capsule_ids = self.plan.inputs.config.capsule_ids
        while self._finished and self._finished[-1][0] < step:
            _, pod, position = self._finished.pop()
            histogram = position.histogram
            added = self.density.add(position.telescope_xyz_m, position.yaw_rad, histogram)
            if added:
                xyz = position.telescope_xyz_m
                self.histograms.append((*xyz, position.yaw_rad, histogram.exposure_s, histogram.counts))
            real_s = round(position.real_s, DECIMALS)
            self.positions.append([real_s, capsule_ids[pod], position.x_m, position.y_m, added])
        while self._samples and self._samples[-1][0] < step:
            sample = self._samples.pop()[1]
            self.moisture.add(
                sample.x_m,
                sample.y_m,
                counts=sample.counts,
                exposure_s=sample.exposure_s,
                pressure_pa=sample.pressure_pa,
                humidity_g_m3=sample.humidity_g_m3,
                module_height_m=sample.module_height_m,
            )

    def density_parts(self, frame: int) -> tuple[FloatArray, FloatArray]:
        """(Σ weight·residual, Σ weight) per layer at a frame, with the positions still being measured."""
        extra = []
        for track in self.tracks:
            snapshot = track.frames[frame]
            if snapshot is not None:
                data = self.density.measure(snapshot.telescope_xyz_m, snapshot.yaw_rad, snapshot.histogram)
                if data is not None:
                    extra.append(data)
        return self.density.parts(extra)

    def events(self) -> npt.NDArray[np.void]:
        """The sampled events of every pod in step and pod order, packed as ``EVENT_DTYPE``."""
        merged = sorted((e for track in self.tracks for e in track.events), key=lambda e: (e[0], e[2]))
        packed = np.zeros(len(merged), dtype=EVENT_DTYPE)
        for column, name in enumerate(("time_s", "pod", "di", "dj"), start=1):
            packed[name] = [e[column] for e in merged]
        return packed


def record(
    plan: StoryPlan,
    out_dir: Path,
    progress: Progress | None = None,
    *,
    backend: str = "warp",
    workers: int = 1,
) -> None:
    """Run the mission with the emulator and write the recording (module docstring) into ``out_dir``.

    The pods are emulated in ``workers`` processes and merged in step and pod order, so the recording
    does not depend on ``workers`` (:mod:`cosmic_live.story.pods`).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "story.json").unlink(missing_ok=True)  # an interrupted recording must not look finished
    merge = PodMerge(plan, run_pods(pod_jobs(plan, backend), workers, progress))
    gold_layers = gold.layer_gold(plan.inputs.scene, plan.design, plan.layers, plan.density_grid)
    defects = gold.defects()
    masks = [gold.layer_mask(layer, plan.density_grid, gold.EDGE_INSET_M) for layer in plan.layers]
    raster = plan.inputs.raster
    moisture_gold = None if raster is None else gold.moisture_gold(raster, plan.moisture_grid)
    frame_times: list[float] = []
    scores: list[list[float]] = []
    found: list[list[bool]] = []
    overlaps: list[list[float]] = []
    moisture_errors: list[list[float] | None] = []
    with (out_dir / "maps.bin").open("wb") as maps:
        for frame, step in enumerate(merge.frame_steps):
            merge.advance(step)
            sums, weights = merge.density_parts(frame)
            values = np.divide(sums, weights, out=np.zeros_like(sums), where=weights > 0.0)
            for index in range(len(plan.layers)):
                maps.write(_int8(_plane(values[index]), EXCESS_STEP))
                maps.write(_uint8(_plane(np.sqrt(weights[index])), SQRT_WEIGHT_STEP))
            theta = merge.moisture.moisture_m3_m3()
            maps.write(_uint8(_plane(theta), THETA_STEP))
            shown = 1.0 - np.exp(-merge.moisture.exposure_s / MOISTURE_EXPOSURE_SCALE_S)
            maps.write(_uint8(_plane(shown), 1.0 / UINT8_LIMIT))
            frame_times.append(round(step * plan.step_ns / NS_PER_S * plan.time_acceleration, DECIMALS))
            frame_scores = [
                gold.score(d, plan.layers, plan.density_grid, sums=sums, weights=weights, gold=gold_layers)
                for d in defects
            ]
            scores.append([round(s.significance, 2) for s in frame_scores])
            found.append([s.found for s in frame_scores])
            overlaps.append(
                [round(gold.map_overlap(sums[i], weights[i], gold_layers[i], masks[i]), 4) for i in range(len(masks))]
            )
            error = None if moisture_gold is None else gold.moisture_error(theta, moisture_gold)
            moisture_errors.append(None if error is None else [round(error[0], 4), round(error[1], 4)])
            if progress is not None:
                progress(EMULATION_SHARE + (1.0 - EMULATION_SHARE) * (frame + 1) / len(merge.frame_steps))
    packed = merge.events()
    packed.tofile(out_dir / "events.bin")
    if merge.histograms:  # finished positions, for offline analysis of the maps (not served)
        np.savez_compressed(
            out_dir / HISTOGRAM_FILE,
            pose=np.array([h[:5] for h in merge.histograms]),
            counts=np.stack([h[5] for h in merge.histograms]),
        )
    detected = sum(track.event_count for track in merge.tracks)
    final_theta = merge.moisture.moisture_m3_m3()
    constant = None if moisture_gold is None else gold.constant_moisture_error(final_theta, moisture_gold)
    coefficients = shared_fit(merge.density.finished) if merge.density.finished else np.zeros(0)
    story = {
        "format": RECORDING_FORMAT,
        **mission_document(plan.mission),
        "frames": {"times_s": frame_times, "layers": len(plan.layers)},
        "scores": {"names": [d.name for d in defects], "significance": scores, "found": found},
        "accuracy": {"layer_overlap": overlaps, "moisture_rms": moisture_errors,
                     "moisture_rms_constant": None if constant is None else round(constant, 4)},
        "fit": {"model": "ln(N/N_design) = a + b (sec theta - 1) + c ln T_design",
                "coefficients": [round(float(v), 5) for v in coefficients]},
        "positions": merge.positions,
        "rates": {track.capsule_id: track.rates for track in merge.tracks},
        "events": {"count": len(packed), "detected": detected, "bin_s": EVENT_BIN_S * plan.time_acceleration,
                   "per_bin": EVENTS_PER_BIN, "pods": list(plan.inputs.config.capsule_ids)},
    }  # fmt: skip
    (out_dir / "site.json").write_text(json.dumps(site_document(plan, gold_layers)), encoding="utf-8")
    (out_dir / "story.json").write_text(json.dumps(story), encoding="utf-8")


def cache_key(root: Path, settings: dict[str, Any]) -> str:
    """Hash of everything a recording depends on: scene files, tables, settings and the planner and recorder.

    It needs no plan, so a cached recording is served without planning the mission.
    """
    digest = hashlib.sha256()
    scene_dir = (root / "scenes" / "bridge_garage_park").resolve()
    for path in sorted(scene_dir.iterdir()):
        if path.is_file():
            digest.update(path.name.encode())
            digest.update(path.read_bytes())
    for path in sorted((root / "tables").glob("*.h5")):
        digest.update(path.name.encode())
        digest.update(str(path.stat().st_size).encode())
    digest.update(json.dumps({**settings, "format": RECORDING_FORMAT, "model": MODEL_VERSION}, sort_keys=True).encode())
    for module in (missions.__file__, site.__file__, gold.__file__, pods.__file__, __file__):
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
