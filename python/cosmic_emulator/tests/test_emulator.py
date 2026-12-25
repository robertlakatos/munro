"""End-to-end physics sanity tests of the emulator (T06 acceptance criteria)."""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Iterable
from pathlib import Path

import numpy as np
import pytest

from cosmic_core.channels import NUM_PLANES
from cosmic_core.config import EnvironmentConfig
from cosmic_emulator import detector, records, transport
from cosmic_emulator.emulator import TRUTH_ONLY_ID_BASE, Emulator
from cosmic_emulator.loader import Inputs, build_emulator, load_inputs
from cosmic_emulator.models import muon
from cosmic_emulator.poses import Pose

NS_PER_S = 1_000_000_000
STEP_NS = 100_000_000
#: Significance required for the void and the neutron comparisons.
SIGNIFICANCE = 3.0
Configure = Callable[[EnvironmentConfig], EnvironmentConfig]


@pytest.fixture(scope="module")
def inputs_for(repo_root: Path, tables_dir: Path) -> Callable[[str], Inputs]:
    cache: dict[str, Inputs] = {}

    def load(scene: str) -> Inputs:
        if scene not in cache:
            cache[scene] = load_inputs(repo_root / "scenes" / scene / "scene.usda", tables_root=tables_dir)
        return cache[scene]

    return load


def emulator_for(inputs: Inputs, configure: Configure | None = None, capsules: int | None = None) -> Emulator:
    config = inputs.config
    if capsules is not None:
        config = dataclasses.replace(config, capsules=config.capsules[:capsules])
    if configure is not None:
        config = configure(config)
    return build_emulator(dataclasses.replace(inputs, config=config))


def run(emulator: Emulator, poses: dict[str, Pose], duration_s: float, step_ns: int = STEP_NS) -> list[records.Message]:
    messages: list[records.Message] = []
    for stamp in range(0, round(duration_s * NS_PER_S) + 1, step_ns):
        messages += emulator.step(stamp, poses)
    return messages


def of_type[T](messages: Iterable[records.Message], kind: type[T], capsule: str = "c01") -> list[T]:
    return [m.record for m in messages if isinstance(m.record, kind) and m.topic.startswith(f"/{capsule}/")]


def accelerate(factor: float) -> Configure:
    def configure(config: EnvironmentConfig) -> EnvironmentConfig:
        return dataclasses.replace(config, simulation=dataclasses.replace(config.simulation, time_acceleration=factor))

    return configure


ORIGIN = {"c01": Pose((0.0, 0.0, 0.0))}


def expected_truth_rate_hz(emulator: Emulator) -> float:
    """Flux times geometric 3-plane acceptance, integrated on a deterministic grid (independent of sampling)."""
    theta_edges = np.linspace(0.0, emulator.theta_max_rad, 41)
    theta = 0.5 * (theta_edges[1:] + theta_edges[:-1])
    phi = (np.arange(16) + 0.5) * 2 * math.pi / 16
    half = detector.HALF_WIDTH_M + (detector.TOP_FACE_M - detector.TOP_PLANE_BOTTOM_M) * math.tan(
        emulator.theta_max_rad
    )
    grid = (np.arange(48) + 0.5) / 48 * 2 * half - half
    x, y = np.meshgrid(grid, grid)
    points = np.stack([x.ravel(), y.ravel(), np.full(x.size, detector.TOP_FACE_M)], axis=1)
    boxes = detector.bar_boxes()
    total = 0.0
    for t_lo, t_hi, t in zip(theta_edges[:-1], theta_edges[1:], theta, strict=True):
        intensity = muon.intensity_m2_s_sr(math.cos(t), emulator.source.energy_lo_gev, 1000.0, 512)
        accepted = 0.0
        for p in phi:
            direction = -np.array([math.sin(t) * math.cos(p), math.sin(t) * math.sin(p), math.cos(t)])
            lengths, _ = detector.bar_path_lengths(points, np.repeat(direction[np.newaxis], len(points), 0), boxes)
            accepted += float(np.mean(detector.in_acceptance(lengths, boxes))) * (2 * half) ** 2
        solid_angle = (math.cos(t_lo) - math.cos(t_hi)) * 2 * math.pi / len(phi)
        total += intensity * math.cos(t) * solid_angle * accepted
    return total


def test_open_sky_rate_is_consistent_with_the_source_model(inputs_for: Callable[[str], Inputs]) -> None:
    emulator = emulator_for(inputs_for("open_sky"), accelerate(1000.0))
    messages = run(emulator, ORIGIN, 2.0)
    exposure_s = emulator.exposure_ns(2 * NS_PER_S) / NS_PER_S
    truths = of_type(messages, records.MuonTruth)
    events = of_type(messages, records.MuonEvent)
    expected = expected_truth_rate_hz(emulator) * exposure_s
    assert abs(len(truths) - expected) < 4.0 * math.sqrt(expected) + 0.02 * expected
    event_rate_hz = len(events) / exposure_s
    assert 3.0 <= event_rate_hz <= 6.0, "spec section 4: open-sky 3-plane rate of about 3-6 Hz"
    assert len(events) > 0.97 * len(truths)
    assert all(truth.reached_detector for truth in truths if truth.event_id < TRUTH_ONLY_ID_BASE)


def test_events_follow_the_data_contract(inputs_for: Callable[[str], Inputs]) -> None:
    emulator = emulator_for(inputs_for("slab"))
    poses = {"c01": Pose((0.0, 0.0, 0.0)), "c02": Pose((1.0, 0.0, 0.0), (0.0, 0.0, math.sin(0.3), math.cos(0.3)))}
    messages = run(emulator, poses, 2.0)
    topics = {message.topic for message in messages}
    for capsule in ("c01", "c02"):
        for suffix in (records.MUON_EVENTS, records.MUON_TRUTH, records.HOUSEKEEPING, records.NEUTRON_TRUTH):
            assert records.topic(capsule, suffix) in topics
        events = of_type(messages, records.MuonEvent, capsule)
        assert [event.event_id for event in events] == list(range(len(events)))
        assert all(event.header.frame_id == f"{capsule}/muon_detector_link" for event in events)
        exposures = [event.exposure_time_ns for event in events]
        assert exposures == sorted(exposures)
        for event in events:
            assert {hit.plane for hit in event.hits} == set(range(NUM_PLANES))
            for hit in event.hits:
                assert hit.channel_id == 26 * hit.plane + 13 * hit.layer + hit.bar
                assert hit.amplitude_pe >= 2.5
        truths = of_type(messages, records.MuonTruth, capsule)
        assert {t.event_id for t in truths} >= {e.event_id for e in events}
        assert all(t.header.frame_id == "map" for t in truths)
        assert any(not t.reached_detector for t in truths)
        assert all(t.event_id >= TRUTH_ONLY_ID_BASE for t in truths if not t.reached_detector)
        concrete = [t for t in truths if "concrete" in t.material_ids]
        assert concrete
        assert all(
            math.isclose(sum(t.path_lengths_m), t.path_lengths_m[0] + sum(t.path_lengths_m[1:])) for t in concrete
        )
        housekeeping = of_type(messages, records.DetectorHousekeeping, capsule)
        assert [h.header.stamp_ns for h in housekeeping] == [0, NS_PER_S, 2 * NS_PER_S]
        assert housekeeping[0].capsule_id == capsule
        assert housekeeping[-1].muon_rate_hz > 0.0
        assert math.isnan(housekeeping[-1].relative_humidity)


def test_slab_lowers_the_rate(inputs_for: Callable[[str], Inputs]) -> None:
    open_sky = run(emulator_for(inputs_for("open_sky"), accelerate(1000.0)), ORIGIN, 1.0)
    slab = run(emulator_for(inputs_for("slab"), accelerate(1000.0), capsules=1), ORIGIN, 1.0)
    n_open, n_slab = len(of_type(open_sky, records.MuonEvent)), len(of_type(slab, records.MuonEvent))
    assert n_slab < n_open - SIGNIFICANCE * math.sqrt(n_open)


def test_slab_void_shows_the_void(inputs_for: Callable[[str], Inputs]) -> None:
    """Events whose track points at the void (truth used by the test only) exceed the slab's.

    Both runs use the same seed, so they see the same muons; the excess counts the muons that only the
    void lets through, compared with the Poisson fluctuation of the slab count.
    """
    below_void = {"c01": Pose((0.5, 0.25, 0.0))}
    counts = {}
    for scene in ("slab", "slab_void"):
        emulator = emulator_for(inputs_for(scene), accelerate(10_000.0), capsules=1)
        messages = run(emulator, below_void, 2.0)
        detected = {event.event_id for event in of_type(messages, records.MuonEvent)}
        truths = [t for t in of_type(messages, records.MuonTruth) if t.event_id in detected]
        direction = np.array([t.direction for t in truths])
        entry = np.array([t.entry_point for t in truths])
        reach = (2.8 - entry[:, 2]) / -direction[:, 2]
        at_void = entry - direction * reach[:, np.newaxis]
        counts[scene] = int(np.sum((np.abs(at_void[:, 0] - 0.5) < 0.5) & (np.abs(at_void[:, 1] - 0.25) < 0.25)))
    assert counts["slab_void"] - counts["slab"] > SIGNIFICANCE * math.sqrt(counts["slab"])


def neutron_counts(inputs: Inputs, configure: Configure | None, duration_s: float = 1.0) -> tuple[int, float]:
    emulator = emulator_for(inputs, configure)
    messages = run(emulator, ORIGIN, duration_s, step_ns=NS_PER_S)
    truth = of_type(messages, records.NeutronTruth)[-1]
    return len(of_type(messages, records.NeutronPulse)), truth.expected_rate_hz


def test_wet_soil_gives_fewer_neutrons_than_dry(inputs_for: Callable[[str], Inputs]) -> None:
    n_dry, rate_dry = neutron_counts(inputs_for("soil_dry"), accelerate(1000.0))
    n_wet, rate_wet = neutron_counts(inputs_for("soil_wet"), accelerate(1000.0))
    assert rate_wet < rate_dry
    assert n_wet < n_dry - SIGNIFICANCE * math.sqrt(n_dry + n_wet)


def with_pressure(pressure_pa: float) -> Configure:
    def configure(config: EnvironmentConfig) -> EnvironmentConfig:
        config = accelerate(1000.0)(config)
        return dataclasses.replace(config, atmosphere=dataclasses.replace(config.atmosphere, pressure_pa=pressure_pa))

    return configure


def test_higher_pressure_gives_fewer_neutrons(inputs_for: Callable[[str], Inputs]) -> None:
    n_low, rate_low = neutron_counts(inputs_for("soil_dry"), with_pressure(95_000.0))
    n_high, rate_high = neutron_counts(inputs_for("soil_dry"), with_pressure(105_000.0))
    assert rate_high < rate_low
    assert rate_low / rate_high == pytest.approx(math.exp(10_000.0 / 13238.9775), rel=1e-6)
    assert n_high < n_low - SIGNIFICANCE * math.sqrt(n_low + n_high)


def test_driving_over_patchy_soil_changes_the_footprint(inputs_for: Callable[[str], Inputs]) -> None:
    emulator = emulator_for(inputs_for("soil_patchy"))
    moisture = []
    for stamp, x in zip(range(0, 4 * NS_PER_S, NS_PER_S), (-150.0, -50.0, 50.0, 150.0), strict=True):
        messages = emulator.step(stamp, {"c01": Pose((x, 0.0, 0.5))})
        moisture.append(of_type(messages, records.NeutronTruth)[0].footprint_soil_moisture)
    assert moisture[0] < moisture[-1]
    assert all(0.03 <= value <= 0.45 for value in moisture)


def test_determinism_and_stream_independence(inputs_for: Callable[[str], Inputs]) -> None:
    poses = {"c01": Pose((0.0, 0.0, 0.0)), "c02": Pose((1.0, 0.0, 0.0))}
    first = run(emulator_for(inputs_for("slab_void")), poses, 1.0)
    second = run(emulator_for(inputs_for("slab_void")), poses, 1.0)
    assert first == second
    alone = run(emulator_for(inputs_for("slab_void"), capsules=1), {"c01": poses["c01"]}, 1.0)

    def sampled(
        messages: list[records.Message], capsule: str = "c01"
    ) -> list[tuple[tuple[float, float, float], float]]:
        return [(t.direction, t.energy_gev) for t in of_type(messages, records.MuonTruth, capsule)]

    # c01's streams do not depend on c02 (spec section 3); c02's pod may still shadow some tracks.
    assert sampled(first) == sampled(alone)
    assert sampled(first)[:10] != sampled(first, "c02")[:10]


def test_truth_off_and_split_capsules_keep_the_records(inputs_for: Callable[[str], Inputs]) -> None:
    """Without truth, and with the capsules split over two emulators, every other record is unchanged (T14)."""
    inputs = inputs_for("slab_void")
    config = dataclasses.replace(inputs.config, capsules=inputs.config.capsules[:2])
    inputs = dataclasses.replace(inputs, config=config)
    poses = {"c01": Pose((0.0, 0.0, 0.0)), "c02": Pose((1.0, 0.0, 0.0))}
    full = run(build_emulator(inputs), poses, 1.0)
    split = [run(build_emulator(inputs, active={capsule}, truth=False), poses, 1.0) for capsule in poses]

    def kept(messages: list[records.Message], capsule: str) -> list[records.Message]:
        return [m for m in messages if m.topic.startswith(f"/{capsule}/") and "/sim/truth/" not in m.topic]

    assert any("/sim/truth/" in m.topic for m in full)
    for capsule, messages in zip(poses, split, strict=True):
        assert kept(messages, capsule)
        assert messages == kept(messages, capsule)  # only its own records, and no truth
        assert messages == kept(full, capsule)
    with pytest.raises(ValueError, match="active capsules"):
        build_emulator(inputs, active={"c09"})


def test_moving_scene_objects(inputs_for: Callable[[str], Inputs]) -> None:
    """Moving the slab and its columns away (object_poses) restores the open-sky rate under the slab."""
    inputs = inputs_for("slab")
    away = Pose((100.0, 0.0, 0.0))
    moved = {prim.path: away for prim in inputs.scene.geometry if prim.path.startswith("/World/structures")}
    assert moved
    counts = []
    for object_poses in ({}, moved):
        emulator = emulator_for(inputs, accelerate(1000.0), capsules=1)
        messages: list[records.Message] = []
        for stamp in range(0, NS_PER_S + 1, STEP_NS):
            messages += emulator.step(stamp, ORIGIN, object_poses)
        counts.append(len(of_type(messages, records.MuonEvent)))
    assert counts[1] > counts[0] + SIGNIFICANCE * math.sqrt(counts[0])


def test_step_errors(inputs_for: Callable[[str], Inputs]) -> None:
    emulator = emulator_for(inputs_for("open_sky"))
    with pytest.raises(ValueError, match="no pose"):
        emulator.step(0, {})
    with pytest.raises(ValueError, match="unknown scene prims"):
        emulator.step(0, ORIGIN, {"/World/nothing": Pose((0.0, 0.0, 0.0))})
    emulator.step(NS_PER_S, ORIGIN)
    with pytest.raises(ValueError, match="backwards"):
        emulator.step(0, ORIGIN)
    assert emulator.step(NS_PER_S, ORIGIN) == []

    def unknown(config: EnvironmentConfig) -> EnvironmentConfig:
        return dataclasses.replace(config, cosmic_ray=dataclasses.replace(config.cosmic_ray, muon_generator="other"))

    with pytest.raises(ValueError, match="muon_generator"):
        emulator_for(inputs_for("open_sky"), unknown)


def test_pods_far_from_terrain_and_heights_outside_the_range(
    inputs_for: Callable[[str], Inputs], caplog: pytest.LogCaptureFixture
) -> None:
    emulator = emulator_for(inputs_for("open_sky"))
    high = emulator.step(0, {"c01": Pose((0.0, 0.0, 3.0))})
    assert of_type(high, records.NeutronTruth)
    outside = emulator_for(inputs_for("open_sky"))
    outside.step(0, {"c01": Pose((500.0, 0.0, 0.0))})
    messages = " ".join(record.getMessage() for record in caplog.records)
    assert "clamped" in messages
    assert "no terrain below" in messages


def test_long_paths_warn(
    inputs_for: Callable[[str], Inputs], caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(transport, "OPACITY_LIMIT_KG_M2", 100.0)
    emulator = emulator_for(inputs_for("slab"), accelerate(1000.0), capsules=1)
    run(emulator, ORIGIN, 0.2)
    assert any("opacity above" in record.getMessage() for record in caplog.records)
