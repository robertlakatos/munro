"""Golden data (T10): the emulator's Monte Carlo agrees with the quadrature of ``tools/make_golden.py``.

For every scene with a ``tests/golden/<scene>.json`` the emulator runs one long step at the pods'
suggested positions. The ``MuonTruth`` messages whose straight line crosses all three planes give the
accepted lines and the reached muons per direction bin; the ``MuonEvent`` stream gives the event count
after scattering (T16); the neutron pulses give the pulse count. Each count must lie within
``SIGNIFICANCE`` standard deviations of the golden expectation, where the variance is the Poisson
(or, for the transmission, binomial) variance plus the square of the golden value's own uncertainty.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import numpy as np
import pytest

from cosmic_core.frames import CAPSULE_FOOTPRINT, MUON_DETECTOR_LINK, translation_m
from cosmic_emulator import MODEL_VERSION, detector, records
from cosmic_emulator.loader import build_emulator, load_inputs
from cosmic_emulator.poses import Pose

NS_PER_S: Final = 1_000_000_000
#: Physical exposure of the run per scene, s (about 10^4 accepted muons per pod).
EXPOSURE_S: Final = 2000.0
#: Allowed deviation in standard deviations.
SIGNIFICANCE: Final = 4.0
#: Bins with fewer accepted muons are not compared (the binomial variance is unreliable there).
MIN_BIN_COUNT: Final = 50
#: Relative agreement of the deterministic neutron truth with the golden value (ten digits are stored).
NEUTRON_TRUTH_RTOL: Final = 1.0e-9


def golden_directory() -> Path:
    """``tests/golden`` of the repository (searched upwards, so a mutmut copy finds it too)."""
    for directory in Path(__file__).resolve().parents:
        if (directory / "docs" / "spec.md").is_file():
            return directory / "tests" / "golden"
    msg = f"no repository root above {__file__}"
    raise FileNotFoundError(msg)


GOLDEN_FILES: Final = sorted(golden_directory().glob("*.json"))


@dataclass
class Counts:
    """Muon truth counts of one pod: totals and per (θ bin, φ bin)."""

    accepted: int = 0
    reached: int = 0
    accepted_bins: dict[tuple[int, int], int] = field(default_factory=dict)
    reached_bins: dict[tuple[int, int], int] = field(default_factory=dict)
    pulses: int = 0
    neutron_truth_rates: list[float] = field(default_factory=list)
    events: int = 0


def straight_line_accepted(truth: records.MuonTruth, pose: Pose) -> bool:
    """Whether the truth's unscattered line crosses a bar in every plane (Q33: truth also covers muons scattered in)."""
    offset = np.array(translation_m(MUON_DETECTOR_LINK, CAPSULE_FOOTPRINT))
    rotation = pose.rotation_matrix()
    entry = (np.array([truth.entry_point]) - np.asarray(pose.translation_m)) @ rotation - offset
    direction = np.array([truth.direction]) @ rotation
    boxes = detector.bar_boxes()
    lengths, _ = detector.bar_path_lengths(entry, direction, boxes)
    return bool(detector.in_acceptance(lengths, boxes)[0])


def bin_of(
    direction: tuple[float, float, float], theta_edges_deg: list[float], phi_edges_deg: list[float]
) -> tuple[int, int]:
    """Direction bin of a travel direction: zenith and azimuth of the arrival direction (towards the sky)."""
    arrival = 0.0 - np.asarray(direction)  # 0.0 - x keeps +0.0 where -x would give -0.0 (atan2 sign)
    theta_deg = math.degrees(math.acos(min(1.0, float(arrival[2]))))
    phi_deg = math.degrees(math.atan2(float(arrival[1]), float(arrival[0])))
    if phi_deg < phi_edges_deg[0]:
        phi_deg += 360.0
    i = min(int(np.searchsorted(theta_edges_deg, theta_deg, side="right")) - 1, len(theta_edges_deg) - 2)
    j = min(int(np.searchsorted(phi_edges_deg, phi_deg, side="right")) - 1, len(phi_edges_deg) - 2)
    return i, j


def deviation(observed: float, expected: float, variance: float) -> float:
    """Deviation in standard deviations (0 when both the expectation and the observation are 0)."""
    if variance <= 0.0:
        return 0.0 if observed == expected else math.inf
    return abs(observed - expected) / math.sqrt(variance)


def run_scene(golden: dict[str, Any], repo_root: Path, tables_dir: Path) -> tuple[dict[str, Counts], float]:
    """Run the emulator for ``EXPOSURE_S`` at the golden poses; return counts per capsule and the exposure."""
    inputs = load_inputs(repo_root / "scenes" / golden["scene"] / "scene.usda", tables_root=tables_dir)
    emulator = build_emulator(inputs)
    poses = {capsule_id: Pose(tuple(record["position_m"])) for capsule_id, record in golden["capsules"].items()}
    acceleration = float(inputs.config.simulation.time_acceleration)
    emulator.step(0, poses)
    stamp_ns = round(EXPOSURE_S / acceleration * NS_PER_S)
    messages = emulator.step(stamp_ns, poses)
    exposure_s = emulator.exposure_ns(stamp_ns) / NS_PER_S
    counts = {capsule_id: Counts() for capsule_id in poses}
    topics = {
        records.topic(capsule_id, suffix): (capsule_id, suffix)
        for capsule_id in poses
        for suffix in (records.MUON_EVENTS, records.MUON_TRUTH, records.NEUTRON_PULSES, records.NEUTRON_TRUTH)
    }
    for message in messages:
        if message.topic not in topics:
            continue
        capsule_id, suffix = topics[message.topic]
        count = counts[capsule_id]
        payload = message.record
        if isinstance(payload, records.MuonEvent):
            count.events += 1
        elif isinstance(payload, records.MuonTruth):
            if not straight_line_accepted(payload, poses[capsule_id]):
                continue
            key = bin_of(payload.direction, golden["theta_edges_deg"], golden["phi_edges_deg"])
            count.accepted += 1
            count.accepted_bins[key] = count.accepted_bins.get(key, 0) + 1
            if payload.reached_detector:
                count.reached += 1
                count.reached_bins[key] = count.reached_bins.get(key, 0) + 1
        elif isinstance(payload, records.NeutronTruth):
            count.neutron_truth_rates.append(payload.expected_rate_hz)
        elif suffix == records.NEUTRON_PULSES:
            count.pulses += 1
    return counts, exposure_s


def compare(golden: dict[str, Any], counts: dict[str, Counts], exposure_s: float) -> list[str]:
    """Return every disagreement of the counts with the golden expectations."""
    problems: list[str] = []
    for capsule_id, record in golden["capsules"].items():
        count = counts[capsule_id]
        muon = record["muon"]
        for name, observed in (("accepted", count.accepted), ("reached", count.reached), ("event", count.events)):
            expected = muon[f"{name}_rate_hz"] * exposure_s
            variance = expected + (muon[f"{name}_rate_unc_hz"] * exposure_s) ** 2
            if deviation(observed, expected, variance) > SIGNIFICANCE:
                problems.append(f"{capsule_id} {name}: {observed} muons, expected {expected:.1f}")
        for entry in muon["bins"]:
            key = (entry["theta_bin"], entry["phi_bin"])
            accepted = count.accepted_bins.get(key, 0)
            expected_accepted = entry["accepted_rate_hz"] * exposure_s
            variance = expected_accepted + (entry["accepted_rate_unc_hz"] * exposure_s) ** 2
            if deviation(accepted, expected_accepted, variance) > SIGNIFICANCE:
                problems.append(f"{capsule_id} bin {key} accepted: {accepted}, expected {expected_accepted:.1f}")
            if accepted < MIN_BIN_COUNT:
                continue
            transmission = count.reached_bins.get(key, 0) / accepted
            expected_t = entry["transmission"]
            variance_t = expected_t * (1.0 - expected_t) / accepted + entry["transmission_unc"] ** 2
            if deviation(transmission, expected_t, variance_t) > SIGNIFICANCE:
                problems.append(f"{capsule_id} bin {key} transmission: {transmission:.4f}, expected {expected_t:.4f}")
        neutron = record["neutron"]
        if neutron is None:
            if count.pulses or count.neutron_truth_rates:
                problems.append(f"{capsule_id}: neutron output without a terrain")
            continue
        expected_rate = neutron["expected_rate_hz"]
        problems.extend(
            f"{capsule_id} neutron truth: {rate} Hz, expected {expected_rate} Hz"
            for rate in count.neutron_truth_rates
            if not math.isclose(rate, expected_rate, rel_tol=NEUTRON_TRUTH_RTOL)
        )
        expected_pulses = neutron["pulse_rate_hz"] * exposure_s
        if deviation(count.pulses, expected_pulses, expected_pulses) > SIGNIFICANCE:
            problems.append(f"{capsule_id} neutron pulses: {count.pulses}, expected {expected_pulses:.1f}")
    return problems


def test_golden_files_exist() -> None:
    assert GOLDEN_FILES, "tests/golden has no golden data (run tools/make_golden.py)"


@pytest.mark.parametrize("path", GOLDEN_FILES, ids=[path.stem for path in GOLDEN_FILES])
def test_emulator_matches_golden(path: Path, repo_root: Path, tables_dir: Path) -> None:
    golden = json.loads(path.read_text(encoding="utf-8"))
    scene_dir = repo_root / "scenes" / golden["scene"]
    stale = [
        name
        for name, file in (
            ("scene_sha256", scene_dir / "scene.usda"),
            ("environment_sha256", scene_dir / "cosmic_environment.yaml"),
        )
        if hashlib.sha256(file.read_bytes()).hexdigest() != golden[name]
    ]
    assert not stale, f"{path.name} is stale ({', '.join(stale)}); regenerate it with tools/make_golden.py"
    assert golden["model_version"] == MODEL_VERSION, f"{path.name} was made for model {golden['model_version']}"
    counts, exposure_s = run_scene(golden, repo_root, tables_dir)
    assert math.isclose(exposure_s, EXPOSURE_S)
    problems = compare(golden, counts, exposure_s)
    assert not problems, "\n".join(problems)


def test_compare_reports_disagreements() -> None:
    golden = {
        "capsules": {
            "c01": {
                "muon": {
                    "accepted_rate_hz": 1.0,
                    "accepted_rate_unc_hz": 0.0,
                    "reached_rate_hz": 0.5,
                    "reached_rate_unc_hz": 0.0,
                    "event_rate_hz": 0.4,
                    "event_rate_unc_hz": 0.0,
                    "bins": [
                        {
                            "theta_bin": 0,
                            "phi_bin": 0,
                            "accepted_rate_hz": 1.0,
                            "accepted_rate_unc_hz": 0.0,
                            "transmission": 0.5,
                            "transmission_unc": 0.0,
                        }
                    ],
                },
                "neutron": {"expected_rate_hz": 0.1, "pulse_rate_hz": 0.1},
            }
        }
    }
    good = Counts(1000, 500, {(0, 0): 1000}, {(0, 0): 500}, 100, [0.1], 400)
    assert compare(golden, {"c01": good}, 1000.0) == []
    bad = Counts(1300, 900, {(0, 0): 1300}, {(0, 0): 900}, 200, [0.2], 500)
    problems = compare(golden, {"c01": bad}, 1000.0)
    assert len(problems) == 7
    golden["capsules"]["c01"]["neutron"] = None
    assert compare(golden, {"c01": Counts(1000, 500, {(0, 0): 1000}, {(0, 0): 500}, 3, [], 400)}, 1000.0)[-1].endswith(
        "without a terrain"
    )


def test_bin_of_uses_the_arrival_direction() -> None:
    theta = [0.0, 20.0, 40.0, 60.0, 80.0]
    phi = [-45.0, 45.0, 135.0, 225.0, 315.0]
    assert bin_of((0.0, 0.0, -1.0), theta, phi) == (0, 0)
    tilt = math.sin(math.radians(30.0))
    down = -math.cos(math.radians(30.0))
    assert bin_of((-tilt, 0.0, down), theta, phi) == (1, 0)  # arrives from +x
    assert bin_of((0.0, -tilt, down), theta, phi) == (1, 1)  # from +y
    assert bin_of((tilt, 0.0, down), theta, phi) == (1, 2)  # from -x
    assert bin_of((0.0, tilt, down), theta, phi) == (1, 3)  # from -y
    assert deviation(0.0, 0.0, 0.0) == 0.0
    assert deviation(1.0, 0.0, 0.0) == math.inf
