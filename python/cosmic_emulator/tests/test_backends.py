"""Equivalence of the Warp backend with the reference (T09 acceptance criteria).

* Ray queries and bar crossings: the same segments and lengths for the same rays (float64, same
  formulas; tolerance 1e-12 m for operation-order differences).
* ``rng="host"``: the same event stream as the reference for the same seed.
* ``rng="device"``: the same distributions (two-sample Kolmogorov-Smirnov and chi-square tests at fixed
  thresholds, with fixed seeds so the outcome is reproducible).
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import trimesh

from cosmic_emulator import detector, records
from cosmic_emulator.backends import BACKENDS, ReferenceBackend, make_backend
from cosmic_emulator.detector import HitModel
from cosmic_emulator.geometry import RayScene, Segments, make_solid
from cosmic_emulator.loader import Inputs, build_emulator, load_inputs
from cosmic_emulator.muon_source import EnvelopeError, MuonSource
from cosmic_emulator.poses import Pose
from cosmic_scene.materials import LIBRARY

warp = pytest.importorskip("warp")

from cosmic_emulator.backends.warp_backend import WarpBackend  # noqa: E402

NS_PER_S = 1_000_000_000
STEP_NS = 100_000_000
#: Allowed difference of hit parameters from operation order (compiled code may fuse multiply-adds).
LENGTH_TOLERANCE_M = 1.0e-12
TRUTH_TOLERANCE = 1.0e-12
SCENES = ("open_sky", "slab", "slab_void", "bridge_underpass", "crowd", "person_near_detector", "soil_patchy")
#: Kolmogorov-Smirnov: c(α) = sqrt(−ln(α/2)/2) for α = 0.001 (two-sample critical value D·sqrt(nm/(n+m))).
KS_ALPHA = 0.001
#: Chi-square 0.999 quantiles by degrees of freedom (NIST/SEMATECH e-Handbook of Statistical Methods,
#: section 1.3.6.7.4, upper critical values of the chi-square distribution).
CHI2_999 = {9: 27.877, 19: 43.820}
#: Two Poisson counts agree if they differ by less than this many standard deviations.
COUNT_SIGMAS = 4.0


@pytest.fixture(scope="module")
def cpu() -> WarpBackend:
    return WarpBackend(device="cpu")


@pytest.fixture(scope="module")
def cpu_device_rng() -> WarpBackend:
    return WarpBackend(device="cpu", rng="device")


@pytest.fixture(scope="module")
def inputs_for(repo_root: Path, tables_dir: Path) -> Callable[[str], Inputs]:
    cache: dict[str, Inputs] = {}

    def load(scene: str) -> Inputs:
        if scene not in cache:
            cache[scene] = load_inputs(repo_root / "scenes" / scene / "scene.usda", tables_root=tables_dir)
        return cache[scene]

    return load


def assert_same_segments(actual: Segments, expected: Segments) -> None:
    assert actual.solid.shape == expected.solid.shape
    np.testing.assert_array_equal(actual.solid, expected.solid)
    np.testing.assert_allclose(actual.t_in_m, expected.t_in_m, rtol=0.0, atol=LENGTH_TOLERANCE_M)
    np.testing.assert_allclose(actual.t_out_m, expected.t_out_m, rtol=0.0, atol=LENGTH_TOLERANCE_M)
    np.testing.assert_array_equal(actual.t_top_m, expected.t_top_m)


def random_rays(rng: np.random.Generator, count: int, low: np.ndarray, high: np.ndarray) -> tuple[Any, Any]:
    origins = low + rng.random((count, 3)) * (high - low)
    directions = rng.normal(size=(count, 3))
    directions[: count // 2, 2] = np.abs(directions[: count // 2, 2])  # half of them upward, like muon rays
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)
    return origins, directions


# --- selection ---------------------------------------------------------------------------------------------
def test_make_backend() -> None:
    assert BACKENDS == ("reference", "warp")
    assert isinstance(make_backend(), ReferenceBackend)
    backend = make_backend("warp", device="cpu", rng="device")
    assert isinstance(backend, WarpBackend)
    assert (backend.device, backend.rng) == ("cpu", "device")
    with pytest.raises(ValueError, match="unknown backend"):
        make_backend("gpu")
    with pytest.raises(ValueError, match="unknown rng mode"):
        make_backend("warp", rng="cosmic")
    with pytest.raises(ValueError, match="unknown rng mode"):
        WarpBackend(rng="cosmic")
    with pytest.raises(ValueError, match="unknown device"):
        WarpBackend(device="tpu")


def test_cuda_requested_without_cuda(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(warp, "is_cuda_available", lambda: False)
    with pytest.raises(ValueError, match="no CUDA device"):
        WarpBackend(device="cuda")
    assert WarpBackend(device="auto").device == "cpu"


# --- deterministic kernels ----------------------------------------------------------------------------------
@pytest.mark.parametrize("scene_name", SCENES)
def test_ray_queries_match_the_reference(
    scene_name: str, inputs_for: Callable[[str], Inputs], cpu: WarpBackend
) -> None:
    scene = RayScene.from_prims(inputs_for(scene_name).scene.geometry)
    rng = np.random.default_rng(20261224)
    margin = np.array([1.0, 1.0, 1.0])
    origins, directions = random_rays(rng, 2000, scene.low_m - margin, scene.high_m + margin)
    assert_same_segments(cpu.segments(scene, origins, directions), scene.segments(origins, directions))


def stack_of_plates(plates: int) -> RayScene:
    """Thin plates on top of each other: a vertical ray crosses 2 triangles per plate face pair."""
    solids = []
    for index in range(plates):
        mesh = trimesh.creation.box(extents=(1.0, 1.0, 0.01))
        mesh.apply_translation((0.0, 0.0, 0.1 * index + 0.05))
        solids.append(
            make_solid(
                f"/plate{index}",
                "concrete",
                density_kg_m3=LIBRARY["concrete"].density_kg_m3,
                radiation_length_m=LIBRARY["concrete"].radiation_length_m,
                shell_thickness_m=0.002 if index % 2 else None,
                triangles_m=np.asarray(mesh.triangles),
            )
        )
    return RayScene(solids)


def test_many_hits_per_ray_and_shells(cpu: WarpBackend) -> None:
    """More hits than the first capacity make the trace run again; open shells keep their thickness."""
    scene = stack_of_plates(12)
    origins = np.array([[0.1, 0.2, 0.0], [0.3, -0.2, 0.0], [2.0, 2.0, 0.0]])
    directions = np.array([[0.0, 0.0, 1.0], [0.05, 0.0, 1.0], [0.0, 0.0, 1.0]])
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)
    actual = cpu.segments(scene, origins, directions)
    assert_same_segments(actual, scene.segments(origins, directions))
    assert np.sum(actual.solid[0] >= 0) == 6 + 2 * 6  # closed plates once, open shells per crossing


def test_ray_queries_of_empty_inputs(cpu: WarpBackend) -> None:
    scene = stack_of_plates(1)
    empty = cpu.segments(scene, np.zeros((0, 3)), np.zeros((0, 3)))
    assert empty.solid.shape == (0, 0)
    nothing = cpu.segments(RayScene([]), np.zeros((2, 3)), np.array([[0.0, 0.0, 1.0]] * 2))
    assert nothing.solid.shape == (2, 0)
    missed = cpu.segments(scene, np.array([[5.0, 5.0, 0.0]]), np.array([[0.0, 0.0, 1.0]]))
    assert missed.solid.shape == (1, 0)


def test_bar_crossings_match_the_reference(cpu: WarpBackend) -> None:
    boxes = detector.bar_boxes()
    rng = np.random.default_rng(7)
    origins = rng.uniform(-0.3, 0.3, size=(3000, 3)) + np.array([0.0, 0.0, 0.3])
    directions = rng.normal(size=(3000, 3))
    directions[:10] = [[0.0, 0.0, 1.0]] * 10  # parallel to two axes
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)
    length, middle = cpu.bar_path_lengths(origins, directions, boxes)
    expected_length, expected_middle = detector.bar_path_lengths(origins, directions, boxes)
    np.testing.assert_allclose(length, expected_length, rtol=0.0, atol=LENGTH_TOLERANCE_M)
    np.testing.assert_allclose(middle, expected_middle, rtol=0.0, atol=LENGTH_TOLERANCE_M)
    assert cpu.bar_path_lengths(np.zeros((0, 3)), np.zeros((0, 3)), boxes)[0].shape == (0, 78)


# --- whole emulator ---------------------------------------------------------------------------------------
def run(inputs: Inputs, backend: Any, poses: dict[str, Pose], duration_s: float) -> list[records.Message]:
    emulator = build_emulator(inputs, backend)
    messages: list[records.Message] = []
    for stamp in range(0, round(duration_s * NS_PER_S) + 1, STEP_NS):
        messages += emulator.step(stamp, poses)
    return messages


def test_host_random_numbers_give_the_reference_stream(inputs_for: Callable[[str], Inputs], cpu: WarpBackend) -> None:
    inputs = inputs_for("slab_void")
    poses = {"c01": Pose((0.0, 0.0, 0.0)), "c02": Pose((1.0, 0.0, 0.0), (0.0, 0.0, 0.38268343, 0.92387953))}
    expected = run(inputs, None, poses, 3.0)
    actual = run(inputs, cpu, poses, 3.0)
    assert len([m for m in expected if isinstance(m.record, records.MuonEvent)]) > 100
    assert len(actual) == len(expected)
    for got, want in zip(actual, expected, strict=True):
        if isinstance(want.record, records.MuonTruth):
            # Truth carries path lengths: equal to the last bits up to fused multiply-adds.
            assert isinstance(got.record, records.MuonTruth)
            assert dataclasses.replace(got.record, opacity_kg_m2=0.0, path_lengths_m=()) == dataclasses.replace(
                want.record, opacity_kg_m2=0.0, path_lengths_m=()
            )
            assert got.record.opacity_kg_m2 == pytest.approx(want.record.opacity_kg_m2, rel=TRUTH_TOLERANCE)
            assert got.record.path_lengths_m == pytest.approx(want.record.path_lengths_m, rel=TRUTH_TOLERANCE)
        else:
            assert got == want  # events, pulses, housekeeping: identical


def ks_statistic(a: np.ndarray, b: np.ndarray) -> float:
    """Two-sample Kolmogorov-Smirnov statistic sup |F_a − F_b|."""
    points = np.concatenate([a, b])
    fa = np.searchsorted(np.sort(a), points, side="right") / len(a)
    fb = np.searchsorted(np.sort(b), points, side="right") / len(b)
    return float(np.max(np.abs(fa - fb)))


def ks_critical(n: int, m: int) -> float:
    return math.sqrt(-math.log(KS_ALPHA / 2.0) / 2.0) * math.sqrt((n + m) / (n * m))


def chi_square_two_samples(a: np.ndarray, b: np.ndarray) -> float:
    """Chi-square of two histograms of samples of possibly different size (bins with entries only)."""
    scale_a = math.sqrt(b.sum() / a.sum())
    scale_b = 1.0 / scale_a
    used = (a + b) > 0
    return float(np.sum((scale_a * a[used] - scale_b * b[used]) ** 2 / (a[used] + b[used])))


def test_device_sampling_has_the_reference_distribution(cpu_device_rng: WarpBackend) -> None:
    source = MuonSource(math.radians(80.0), 0.0, 1.0e4)
    count = 60_000
    expected = source.sample(count, np.random.default_rng(1))
    actual = cpu_device_rng.sample_muons(source, count, np.random.default_rng(2))
    assert len(actual.theta_rad) == count
    for name, transform in (("theta_rad", np.cos), ("energy_gev", np.log), ("phi_rad", lambda x: x)):
        a, b = transform(getattr(actual, name)), transform(getattr(expected, name))
        assert ks_statistic(a, b) < ks_critical(len(a), len(b)), name
    fraction = float(np.mean(actual.positive))
    sigma = math.sqrt(fraction * (1.0 - fraction) / count)
    assert abs(fraction - float(np.mean(expected.positive))) < COUNT_SIGMAS * math.sqrt(2.0) * sigma
    again = cpu_device_rng.sample_muons(source, count, np.random.default_rng(2))
    np.testing.assert_array_equal(again.energy_gev, actual.energy_gev)


def test_device_sampling_checks_the_envelope(cpu_device_rng: WarpBackend) -> None:
    source = MuonSource(math.radians(60.0), 0.0, 100.0)
    source.envelope = source.envelope * 1.0e-3
    with pytest.raises(EnvelopeError):
        cpu_device_rng.sample_muons(source, 100, np.random.default_rng(3))


def test_device_hits_have_the_reference_distribution(cpu_device_rng: WarpBackend) -> None:
    boxes = detector.bar_boxes()
    model = HitModel(light_yield_pe_per_mm=1.0, threshold_pe=8.0, time_jitter_ps=300.0)
    rng = np.random.default_rng(11)
    count = 4000
    origins = np.column_stack([rng.uniform(-0.1, 0.1, count), rng.uniform(-0.1, 0.1, count), np.zeros(count)])
    directions = np.column_stack([rng.normal(0, 0.2, count), rng.normal(0, 0.2, count), np.ones(count)])
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)
    length, middle = detector.bar_path_lengths(origins, directions, boxes)
    speed = np.full(count, detector.SPEED_OF_LIGHT_M_S)
    expected = detector.fire(length, middle, speed, boxes, model=model, rng=np.random.default_rng(5))
    actual = cpu_device_rng.fire(length, middle, speed, boxes, model=model, rng=np.random.default_rng(6))
    for name, pick in (("multiplicity", lambda f: [len(f[0])]), ("amplitude", lambda f: list(f[1]))):
        a = np.concatenate([pick(f) for f in actual if f is not None]).astype(float)
        b = np.concatenate([pick(f) for f in expected if f is not None]).astype(float)
        assert ks_statistic(a, b) < ks_critical(len(a), len(b)) + 2.0 / min(len(a), len(b)), name
    coincidences = [sum(f is not None for f in fired) for fired in (actual, expected)]
    assert abs(coincidences[0] - coincidences[1]) < COUNT_SIGMAS * math.sqrt(sum(coincidences))
    times = np.concatenate([f[2] - np.rint(middle[i, f[0]] / speed[i] * 1e12) for i, f in enumerate(actual) if f])
    assert abs(np.std(times) - model.time_jitter_ps) < 0.05 * model.time_jitter_ps
    assert cpu_device_rng.fire(length[:0], middle[:0], speed[:0], boxes, model=model, rng=rng) == []


def test_device_random_numbers_give_the_reference_rates(
    inputs_for: Callable[[str], Inputs], cpu_device_rng: WarpBackend
) -> None:
    inputs = inputs_for("open_sky")
    config = dataclasses.replace(
        inputs.config, simulation=dataclasses.replace(inputs.config.simulation, time_acceleration=500.0)
    )
    inputs = dataclasses.replace(inputs, config=dataclasses.replace(config, capsules=config.capsules[:1]))
    poses = {"c01": Pose((0.0, 0.0, 0.0))}
    events = []
    for backend in (None, cpu_device_rng):
        messages = run(inputs, backend, poses, 6.0)
        events.append([m.record for m in messages if isinstance(m.record, records.MuonEvent)])
    counts = [len(e) for e in events]
    assert min(counts) > 5000
    assert abs(counts[0] - counts[1]) < COUNT_SIGMAS * math.sqrt(sum(counts))
    histograms = [np.bincount([len(event.hits) for event in e], minlength=40)[:10] for e in events]
    assert chi_square_two_samples(histograms[1], histograms[0]) < CHI2_999[9]
