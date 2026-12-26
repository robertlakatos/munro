"""Scattering comes before the 3-plane test (T16).

Under a wide homogeneous slab, every muon that enters the top tracker plane is scattered, and only
then does the 3-plane coincidence decide whether it gives an event: scattering carries muons out of
the acceptance and others into it (``docs/physics_models.md`` section 2.4). The emulator's event rate
is compared with an independent calculation that does exactly that, muon by muon, on a generation
square larger than the emulator's.
"""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest

from cosmic_core.frames import CAPSULE_FOOTPRINT, MUON_DETECTOR_LINK, translation_m
from cosmic_emulator import detector, records, transport
from cosmic_emulator.emulator import Emulator
from cosmic_emulator.geometry import RayScene
from cosmic_emulator.loader import Inputs, build_emulator, load_inputs
from cosmic_emulator.models import muon
from cosmic_emulator.poses import Pose

NS_PER_S = 1_000_000_000
ORIGIN = {"c01": Pose((0.0, 0.0, 0.0))}
SLAB_PATH = "/World/structures/slab"
COLUMN_PREFIX = "/World/structures/column"
SLAB_BOTTOM_M = 2.6
#: Half-width of the wide slab: lines up to θ_max = 80° from the pod stay inside it (2.6 m · tan 80° ≈ 15 m).
WIDE_SLAB_HALF_M = 25.0
#: Half-width of the independent generation square on the top face of the tracker: larger than the
#: emulator's generation region (0.276 m), so it does not inherit that region's bounds.
GENERATION_HALF_M = 0.32
#: Rays start this far above the top face, as in the emulator (float32 vertices of the pod).
RAY_START_OFFSET_M = 1.0e-6
#: Exposure of the emulator run and number of independently generated muons: about 10⁵ events each,
#: so the rate ratio has a standard deviation of about 0.45 %.
EXPOSURE_S = 22_000.0
TIME_ACCELERATION = 20_000.0
STEPS = 22
HELPER_MUONS = 1_000_000
#: Allowed deviation of the rate ratio from one, in standard deviations.
SIGNIFICANCE = 3.0
SEED = 1606


def wide_slab(inputs: Inputs, thickness_m: float) -> Inputs:
    """The slab scene with the slab widened to ±25 m, set to the given thickness, and without columns."""
    geometry = []
    for prim in inputs.scene.geometry:
        if prim.path.startswith(COLUMN_PREFIX):
            continue
        if prim.path != SLAB_PATH:
            geometry.append(prim)
            continue
        vertices = prim.vertices_m.copy()
        top = vertices[:, 2] > float(np.mean(vertices[:, 2]))
        vertices[:, :2] = np.sign(vertices[:, :2]) * WIDE_SLAB_HALF_M
        vertices[:, 2] = np.where(top, SLAB_BOTTOM_M + thickness_m, SLAB_BOTTOM_M)
        geometry.append(dataclasses.replace(prim, vertices_m=vertices))
    return dataclasses.replace(inputs, scene=dataclasses.replace(inputs.scene, geometry=tuple(geometry)))


def emulator_events(inputs: Inputs) -> tuple[int, float, Emulator]:
    """Events of one pod at the origin, the exposure and the emulator."""
    config = dataclasses.replace(
        inputs.config,
        capsules=inputs.config.capsules[:1],
        simulation=dataclasses.replace(inputs.config.simulation, time_acceleration=TIME_ACCELERATION),
    )
    emulator = build_emulator(dataclasses.replace(inputs, config=config), truth=False)
    end_ns = round(EXPOSURE_S / TIME_ACCELERATION * NS_PER_S)
    events = 0
    for step in range(STEPS + 1):
        messages = emulator.step(step * end_ns // STEPS, ORIGIN)
        events += sum(isinstance(message.record, records.MuonEvent) for message in messages)
    return events, emulator.exposure_ns(end_ns) / NS_PER_S, emulator


def scatter_first_events(inputs: Inputs, emulator: Emulator, count: int) -> tuple[int, float]:
    """Detected muons out of ``count`` crossing the top face, and the event rate (Hz).

    Every muon is traced up through the scene, slowed down to the top face, scattered there
    (Highland, section 3.4) and only then tested for the 3-plane coincidence and fired.
    """
    rng = np.random.default_rng(SEED)
    tables = inputs.tables.energy_threshold
    offset = np.array(translation_m(MUON_DETECTOR_LINK, CAPSULE_FOOTPRINT))
    scene = RayScene.from_prims([*inputs.scene.geometry, *inputs.pod_prims])
    boxes = detector.bar_boxes()
    local_entry = np.column_stack(
        [rng.uniform(-GENERATION_HALF_M, GENERATION_HALF_M, (count, 2)), np.full(count, detector.TOP_FACE_M)]
    )
    sampled = emulator.source.sample(count, rng)
    travel = sampled.travel_direction
    upward = -travel
    column = transport.build_column(
        scene.segments(local_entry + offset + RAY_START_OFFSET_M * upward, upward), scene.solids
    )
    at_face = transport.arrival(column, tables, sampled.kinetic_energy_mev)
    width = transport.scattering_width_rad(column, at_face)
    angles = rng.standard_normal((count, 2)) * width[:, np.newaxis]
    scattered = transport.rotate_directions(travel, angles[:, 0], angles[:, 1])
    alive = np.isfinite(at_face.kinetic_energy_mev)
    energy_mev = np.where(alive, at_face.kinetic_energy_mev, 0.0)
    reached = alive & (energy_mev >= transport.detector_threshold_mev(tables, scattered[:, 2]))
    lengths, t_mid = detector.bar_path_lengths(local_entry, scattered, boxes)
    rows = np.flatnonzero(reached & detector.in_acceptance(lengths, boxes))
    _, beta = muon.momentum_beta(energy_mev[rows])
    speed_m_s = np.asarray(beta) * detector.SPEED_OF_LIGHT_M_S
    fired = detector.fire(lengths[rows], t_mid[rows], speed_m_s, boxes, model=emulator.hit_model, rng=rng)
    detected = sum(hits is not None for hits in fired)
    area_m2 = (2 * GENERATION_HALF_M) ** 2
    return detected, emulator.source.rate_m2_s * area_m2 * detected / count


@pytest.mark.parametrize("thickness_m", [0.3, 0.4, 0.8])
def test_event_rate_under_a_wide_slab_counts_muons_scattered_in(
    repo_root: Path, tables_dir: Path, thickness_m: float
) -> None:
    inputs = wide_slab(load_inputs(repo_root / "scenes" / "slab" / "scene.usda", tables_root=tables_dir), thickness_m)
    events, exposure_s, emulator = emulator_events(inputs)
    detected, expected_hz = scatter_first_events(inputs, emulator, HELPER_MUONS)
    ratio = events / exposure_s / expected_hz
    sigma = math.sqrt(1.0 / events + 1.0 / detected)
    assert abs(ratio - 1.0) < SIGNIFICANCE * sigma, f"rate ratio {ratio:.4f} ± {sigma:.4f} under {thickness_m} m"


def tilted(angle_deg: float, yaw_deg: float) -> Pose:
    """A pose tilted about its x axis after a yaw, 1 m off the origin."""
    half_tilt, half_yaw = math.radians(angle_deg) / 2, math.radians(yaw_deg) / 2
    # q = q_yaw(z) · q_tilt(x), components (x, y, z, w).
    x = math.cos(half_yaw) * math.sin(half_tilt)
    y = math.sin(half_yaw) * math.sin(half_tilt)
    z = math.sin(half_yaw) * math.cos(half_tilt)
    w = math.cos(half_yaw) * math.cos(half_tilt)
    return Pose((1.0, -0.5, 0.2), (x, y, z, w))


@pytest.mark.parametrize("pose", [ORIGIN["c01"], tilted(10.0, 30.0), tilted(35.0, 120.0)])
def test_generation_region_holds_every_line_the_acceptance_can_take(
    repo_root: Path, tables_dir: Path, pose: Pose
) -> None:
    """Every line through the top and bottom planes crosses the generation plane inside the region.

    Scattering turns a muon's line about its point on the generation plane, so the region must hold
    that point for every line that can pass the 3-plane test, whatever its zenith angle. Such a line
    runs through a point a of the top plane's box and a point b of the bottom plane's box. Its slope
    (a_h − b_h) / (a_z − b_z) is a linear-fractional map of (a, b), so the slopes of all these lines
    form the convex hull of the slopes of the 64 corner pairs. The pivot p + (z_src − p_z) · slope of a
    line through a point p of the top box is linear in p and in the slope, so it is extreme at a top
    corner and a corner-pair slope: checking those 8 × 64 lines covers every line.
    """
    inputs = load_inputs(repo_root / "scenes" / "open_sky" / "scene.usda", tables_root=tables_dir)
    emulator = build_emulator(inputs, truth=False)
    axis_u, axis_v, low, high, z_src = emulator._region(pose)
    offset = np.array(translation_m(MUON_DETECTOR_LINK, CAPSULE_FOOTPRINT))
    top = pose.apply(detector.plane_corners(detector.PLANES - 1) + offset)
    bottom = pose.apply(detector.plane_corners(0) + offset)
    a = np.repeat(top, len(bottom), axis=0)
    b = np.tile(bottom, (len(top), 1))
    for start in top:
        pivot = start + (z_src - start[2]) / (a[:, 2] - b[:, 2])[:, np.newaxis] * (a - b)
        u, v = pivot @ axis_u, pivot @ axis_v
        assert np.all((u >= low[0]) & (u <= high[0]) & (v >= low[1]) & (v <= high[1]))
    assert np.allclose(pivot[:, 2], z_src)


def test_scattered_in_muons_have_truth(repo_root: Path, tables_dir: Path) -> None:
    """Under a slab, some events come from muons whose straight line misses a plane (QUESTIONS.md Q33).

    Their truth carries the event id, ``reached_detector`` and the direction through the scene,
    before scattering.
    """
    inputs = wide_slab(load_inputs(repo_root / "scenes" / "slab" / "scene.usda", tables_root=tables_dir), 0.8)
    config = dataclasses.replace(
        inputs.config,
        capsules=inputs.config.capsules[:1],
        simulation=dataclasses.replace(inputs.config.simulation, time_acceleration=1000.0),
    )
    emulator = build_emulator(dataclasses.replace(inputs, config=config))
    messages: list[records.Message] = []
    for stamp in range(0, 21 * NS_PER_S // 10, NS_PER_S // 10):
        messages += emulator.step(stamp, ORIGIN)
    events = {m.record.event_id for m in messages if isinstance(m.record, records.MuonEvent)}
    truths = [m.record for m in messages if isinstance(m.record, records.MuonTruth)]
    detected = [t for t in truths if t.event_id in events]
    assert {t.event_id for t in detected} == events
    assert all(t.reached_detector for t in detected)
    offset = np.array(translation_m(MUON_DETECTOR_LINK, CAPSULE_FOOTPRINT))
    entry = np.array([t.entry_point for t in detected]) - offset
    direction = np.array([t.direction for t in detected])
    lengths, _ = detector.bar_path_lengths(entry, direction, detector.bar_boxes())
    straight = detector.in_acceptance(lengths, detector.bar_boxes())
    assert 0 < np.count_nonzero(~straight) < 0.2 * len(detected)
