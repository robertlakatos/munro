#!/usr/bin/env python3
"""Write the golden data of the test scenes (T10): ``tests/golden/<scene>.json``.

Example (from ``python/``)::

    uv run python ../tools/make_golden.py --tables-root .. --out ../tests/golden

The golden values are expected rates, not a Monte Carlo run. For every pod at its suggested position
(``scenes/README.md``, yaw 0) the tool integrates the validated models (``docs/physics_models.md``) by
deterministic quadrature:

* **muons** (sections 2-3): over arrival directions (Gauss-Legendre nodes in cos θ and midpoint nodes in
  φ inside each direction bin) and over entry points on the generation plane (a Fibonacci lattice
  covering the projection of the tracker). A line counts as *accepted* if it crosses a bar in
  every plane, and as *reached* if the muon's kinetic energy is at least the energy needed for the
  material above the plane plus the detector threshold. With the integral flux
  J(E, θ) = ∫_E^{E_max} dI/(dE dΩ) dE the rates are

      R_accepted = Σ w_Ω cos θ · Σ_cells A_cell · J(E_lo, θ)
      R_reached  = Σ w_Ω cos θ · Σ_cells A_cell · J(max(E_lo, m_μ + T_needed), θ),

  the expectation of what the emulator counts in its ``MuonTruth`` stream among the truths whose
  straight line is accepted (``reached_detector`` marks the reached ones). Transmission per bin is
  their ratio.
* **muon events after scattering** (sections 2.4, 3.4, 5.1; T16): every muon crossing the generation
  plane is slowed down to the top face of the tracker, scattered there (Highland), and counts with the
  probability that its scattered line fires a bar in every plane:

      R_event = Σ w_Ω cos θ · J(E_lo, θ) · A · ⟨1[E_face ≥ T_threshold(scattered)] · P_fire⟩,

  where A is the emulator's generation area and ⟨·⟩ averages over the entry point, the energy (drawn by
  inverting J) and the two projected scattering angles (Box-Muller). The average uses a deterministic
  Kronecker sequence (QMC_POINTS per direction node, see ``kronecker``), not random numbers. P_fire is
  exact: a bar crossed over a length L fires with probability P(N ≥ threshold), N Poisson with mean
  light yield × L, and the event needs a fired bar in every plane.
* **neutrons** (section 4): the expected neutron rate at the module and the gamma background rate of
  the response table; their sum is the expected pulse rate.

The muon quadrature runs twice, at a fine and a coarse resolution; the stated uncertainty of each value
is the difference of the two (the coarse error bounds the fine one). The scene, the pod geometry, the
generation plane and the energy thresholds are the emulator's own (its scene placement and plane are
reused), so the golden test checks the Monte Carlo chain - source sampling, generation area, Poisson
counts, acceptance and absorption - against an independent integration.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np
import numpy.typing as npt

from cosmic_core.frames import CAPSULE_FOOTPRINT, MUON_DETECTOR_LINK, translation_m
from cosmic_emulator import MODEL_VERSION, detector, transport
from cosmic_emulator.emulator import RAY_START_OFFSET_M, Emulator
from cosmic_emulator.geometry import RayScene
from cosmic_emulator.loader import build_emulator, load_inputs
from cosmic_emulator.models import muon
from cosmic_emulator.poses import Pose

FloatArray = npt.NDArray[np.float64]

FORMAT_VERSION: Final = 2
#: Suggested pod positions (x, y) in metres of ``capsule_footprint`` (scenes/README.md); z = 0, yaw 0.
SCENE_PODS: Final[dict[str, dict[str, tuple[float, float]]]] = {
    "open_sky": {"c01": (0.0, 0.0)},
    "slab": {"c01": (0.0, 0.0), "c02": (1.0, 0.0)},
    "slab_void": {"c01": (0.0, 0.0), "c02": (1.0, 0.0)},
    "bridge_underpass": {"c01": (-2.0, 0.0), "c02": (0.0, 0.0), "c03": (2.0, 0.0)},
    "soil_dry": {"c01": (0.0, 0.0)},
    "soil_wet": {"c01": (0.0, 0.0)},
    "soil_patchy": {"c01": (0.0, 0.0)},
    "person_near_detector": {"c01": (0.0, 0.0)},
    "crowd": {"c01": (0.0, 0.0)},
}
#: Zenith bin edges below θ_max of the environment file, degrees.
THETA_EDGES_DEG: Final = (0.0, 20.0, 40.0, 60.0)
#: Azimuth bin edges of the arrival direction in ``map``, degrees: quadrants around +x, +y, -x, -y.
PHI_EDGES_DEG: Final = (-45.0, 45.0, 135.0, 225.0, 315.0)
#: Energy nodes of the integral flux J(E, θ) on [ln E_lo, ln E_max].
FLUX_ENERGY_NODES: Final = 4097


@dataclass(frozen=True)
class Resolution:
    """Quadrature resolution.

    Nodes per direction bin, the Fibonacci lattice (points, generator) per direction, and the number of
    Kronecker points per direction node for the event rate after scattering.
    """

    cos_nodes: int
    phi_nodes: int
    lattice: tuple[int, int]
    event_points: int


#: Consecutive Fibonacci numbers F18 = 2584, F17 = 1597 and F16 = 987, F15 = 610.
FINE: Final = Resolution(cos_nodes=6, phi_nodes=8, lattice=(2584, 1597), event_points=2048)
COARSE: Final = Resolution(cos_nodes=3, phi_nodes=4, lattice=(987, 610), event_points=512)
#: Dimensions of the event-rate average: entry point (2), energy (1), scattering angles (2).
EVENT_DIMENSIONS: Final = 5
#: Fixed-point iterations for the generalised golden ratio (converges to double precision long before).
GOLDEN_RATIO_ITERATIONS: Final = 64


@dataclass
class BinRates:
    """Accepted and reached muon rates of one direction bin, Hz."""

    accepted_hz: float = 0.0
    reached_hz: float = 0.0


class IntegralFlux:
    """J(E, θ) = ∫_E^{E_max} dI/(dE dΩ)(E', θ) dE' in m⁻² s⁻¹ sr⁻¹, cumulative trapezoid rule in ln E."""

    def __init__(self, energy_lo_gev: float, energy_max_gev: float) -> None:
        """Prepare the ln E grid of the source's energy range."""
        self.u = np.linspace(math.log(energy_lo_gev), math.log(energy_max_gev), FLUX_ENERGY_NODES)
        self.energy_lo_gev = energy_lo_gev
        self._cache: dict[float, FloatArray] = {}

    def cumulative(self, cos_theta: float) -> FloatArray:
        """Return J at every grid node for one zenith angle."""
        cached = self._cache.get(cos_theta)
        if cached is not None:
            return cached
        energy = np.exp(self.u)
        integrand = muon.flux_m2_s_sr_gev(energy, cos_theta) * energy
        pieces = 0.5 * (integrand[1:] + integrand[:-1]) * np.diff(self.u)
        result: FloatArray = np.concatenate([np.cumsum(pieces[::-1])[::-1], [0.0]])
        self._cache[cos_theta] = result
        return result

    def above(self, energy_gev: FloatArray, cos_theta: float) -> FloatArray:
        """J(max(E, E_lo), θ); 0 above E_max and for infinite E."""
        u = np.log(np.maximum(energy_gev, self.energy_lo_gev))
        result: FloatArray = np.interp(u, self.u, self.cumulative(cos_theta), right=0.0)
        return np.where(np.isfinite(energy_gev), result, 0.0)


def direction_nodes(
    theta_lo_rad: float, theta_hi_rad: float, phi_lo_rad: float, phi_hi_rad: float, resolution: Resolution
) -> Iterator[tuple[float, float, float]]:
    """Yield (cos θ, φ, solid-angle weight) of the nodes of one bin; the weights sum to its solid angle."""
    nodes, weights = np.polynomial.legendre.leggauss(resolution.cos_nodes)
    cos_lo, cos_hi = math.cos(theta_hi_rad), math.cos(theta_lo_rad)
    half = 0.5 * (cos_hi - cos_lo)
    d_phi = (phi_hi_rad - phi_lo_rad) / resolution.phi_nodes
    for node, weight in zip(nodes, weights, strict=True):
        cos_theta = float(cos_lo + half * (node + 1.0))
        for k in range(resolution.phi_nodes):
            yield cos_theta, phi_lo_rad + (k + 0.5) * d_phi, float(weight * half * d_phi)


def entry_points(
    corners_map: FloatArray, arrival: FloatArray, z_plane_m: float, lattice: tuple[int, int]
) -> tuple[FloatArray, float]:
    """Fibonacci-lattice points on the plane z = z_plane covering every line along ``arrival`` through the corners.

    The points fill the bounding box of the corners' projection along ``arrival``. A rank-1 Fibonacci
    lattice (n points, generator g) is used instead of a square grid: the bar edges are parallel to
    the axes, and a square grid would cut them coherently (an O(h) error); the lattice does not.
    Returns the points and the area each one represents in m².
    """
    count, generator = lattice
    shift = (z_plane_m - corners_map[:, 2]) / arrival[2]
    projected = corners_map[:, :2] + shift[:, np.newaxis] * arrival[:2]
    low = projected.min(axis=0)
    width = projected.max(axis=0) - low
    k = np.arange(count)
    fractions = np.stack([(k + 0.5) / count, np.mod((k * generator + 0.5) / count, 1.0)], axis=1)
    points = low + fractions * width
    centres = np.column_stack([points, np.full(count, z_plane_m)])
    return centres, float(width[0] * width[1]) / count


def muon_rates(
    emulator: Emulator, scene: RayScene, pose: Pose, resolution: Resolution
) -> dict[tuple[int, int], BinRates]:
    """Accepted and reached rates per (θ bin, φ bin) of one pod."""
    boxes = emulator.boxes
    backend = emulator.backend
    tables = emulator.tables.energy_threshold
    source = emulator.source
    flux = IntegralFlux(source.energy_lo_gev, source.energy_max_gev)
    _, _, _, _, z_plane = emulator._region(pose)
    offset = np.array(translation_m(MUON_DETECTOR_LINK, CAPSULE_FOOTPRINT))
    rotation = pose.rotation_matrix()
    low, high = boxes.low_m.min(axis=0), boxes.high_m.max(axis=0)
    corners = np.array([[x, y, z] for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])])
    corners_map = pose.apply(corners + offset)
    theta_edges = [math.radians(edge) for edge in THETA_EDGES_DEG] + [emulator.theta_max_rad]
    phi_edges = [math.radians(edge) for edge in PHI_EDGES_DEG]
    result: dict[tuple[int, int], BinRates] = {}
    for i in range(len(theta_edges) - 1):
        for j in range(len(phi_edges) - 1):
            rates = BinRates()
            for cos_theta, phi, weight in direction_nodes(
                theta_edges[i], theta_edges[i + 1], phi_edges[j], phi_edges[j + 1], resolution
            ):
                sin_theta = math.sqrt(1.0 - cos_theta * cos_theta)
                arrival = np.array([sin_theta * math.cos(phi), sin_theta * math.sin(phi), cos_theta])
                entry, cell_area_m2 = entry_points(corners_map, arrival, z_plane, resolution.lattice)
                local_entry = (entry - np.asarray(pose.translation_m)) @ rotation - offset
                local_travel = np.broadcast_to(-arrival @ rotation, local_entry.shape).copy()
                lengths, _ = backend.bar_path_lengths(local_entry, local_travel, boxes)
                accepted = np.flatnonzero(detector.in_acceptance(lengths, boxes))
                if len(accepted) == 0:
                    continue
                upward = np.broadcast_to(arrival, (len(accepted), 3)).copy()
                segments = backend.segments(scene, entry[accepted] + RAY_START_OFFSET_M * upward, upward)
                column = transport.build_column(segments, scene.solids)
                threshold = transport.detector_threshold_mev(tables, local_travel[accepted, 2])
                needed_mev = transport.energy_needed_mev(column, tables, threshold)
                needed_total_gev = (needed_mev + muon.MUON_MASS_MEV) / muon.MEV_PER_GEV
                factor = weight * cos_theta * cell_area_m2
                rates.accepted_hz += factor * len(accepted) * float(flux.cumulative(cos_theta)[0])
                rates.reached_hz += factor * float(np.sum(flux.above(needed_total_gev, cos_theta)))
            result[(i, j)] = rates
    return result


def kronecker(count: int, dimensions: int) -> FloatArray:
    """Points frac(1/2 + n α) of the Kronecker sequence with α_i = φ_d^-i, n = 0 … count - 1.

    φ_d is the real root of x^(d+1) = x + 1 (the generalised golden ratio): the additive recurrence
    with these α fills [0, 1)^d with low discrepancy (M. Roberts, "The unreasonable effectiveness of
    quasirandom sequences", 2018). No coordinate is ever 0 or 1, since the α_i are irrational.
    """
    phi = 2.0
    for _ in range(GOLDEN_RATIO_ITERATIONS):
        phi = (1.0 + phi) ** (1.0 / (dimensions + 1))
    alpha = np.power(1.0 / phi, np.arange(1, dimensions + 1))
    result: FloatArray = np.mod(0.5 + np.arange(count)[:, np.newaxis] * alpha[np.newaxis, :], 1.0)
    return result


def fire_probability(length_m: FloatArray, boxes: detector.BarBoxes, model: detector.HitModel) -> FloatArray:
    """Probability of a fired bar in every plane (section 5.1), exactly, for each row of bar path lengths."""
    mean_pe = model.light_yield_pe_per_mm * length_m * detector.MM_PER_M
    below = np.zeros_like(mean_pe)
    term = np.exp(-mean_pe)
    for k in range(math.ceil(model.threshold_pe)):
        below += term
        term = term * mean_pe / (k + 1)
    fires = np.clip(1.0 - below, 0.0, 1.0)
    result = np.ones(len(length_m))
    for plane in range(detector.PLANES):
        result *= 1.0 - np.prod(1.0 - fires[:, boxes.plane == plane], axis=1)
    return result


def event_rate(emulator: Emulator, scene: RayScene, pose: Pose, resolution: Resolution) -> float:
    """Expected ``MuonEvent`` rate of one pod after scattering, Hz (T16)."""
    boxes = emulator.boxes
    backend = emulator.backend
    tables = emulator.tables.energy_threshold
    source = emulator.source
    flux = IntegralFlux(source.energy_lo_gev, source.energy_max_gev)
    axis_u, axis_v, low, high, z_plane = emulator._region(pose)
    area_m2 = float(np.prod(high - low))
    offset = np.array(translation_m(MUON_DETECTOR_LINK, CAPSULE_FOOTPRINT))
    rotation = pose.rotation_matrix()
    points = kronecker(resolution.event_points, EVENT_DIMENSIONS)
    uv = low + points[:, :2] * (high - low)
    entry = uv[:, :1] * axis_u + uv[:, 1:2] * axis_v
    entry[:, 2] = z_plane
    local_entry = (entry - np.asarray(pose.translation_m)) @ rotation - offset
    radius = np.sqrt(-2.0 * np.log(points[:, 3]))
    gauss = radius[:, np.newaxis] * np.column_stack(
        [np.cos(2 * math.pi * points[:, 4]), np.sin(2 * math.pi * points[:, 4])]
    )
    total = 0.0
    theta_edges = [math.radians(edge) for edge in THETA_EDGES_DEG] + [emulator.theta_max_rad]
    phi_edges = [math.radians(edge) for edge in PHI_EDGES_DEG]
    for i in range(len(theta_edges) - 1):
        for j in range(len(phi_edges) - 1):
            for cos_theta, phi, weight in direction_nodes(
                theta_edges[i], theta_edges[i + 1], phi_edges[j], phi_edges[j + 1], resolution
            ):
                sin_theta = math.sqrt(1.0 - cos_theta * cos_theta)
                arrival = np.array([sin_theta * math.cos(phi), sin_theta * math.sin(phi), cos_theta])
                cumulative = flux.cumulative(cos_theta)
                # E = J⁻¹(u · J(E_lo)): J falls along the ln E grid, so interpolate on the reversed arrays.
                u_of_e = np.interp(points[:, 2] * cumulative[0], cumulative[::-1], flux.u[::-1])
                kinetic_mev = np.exp(u_of_e) * muon.MEV_PER_GEV - muon.MUON_MASS_MEV
                upward = np.broadcast_to(arrival, entry.shape).copy()
                segments = backend.segments(scene, entry + RAY_START_OFFSET_M * upward, upward)
                column = transport.build_column(segments, scene.solids)
                at_face = transport.arrival(column, tables, kinetic_mev)
                width = transport.scattering_width_rad(column, at_face)
                travel = -upward
                scattered = transport.rotate_directions(travel, width * gauss[:, 0], width * gauss[:, 1]) @ rotation
                alive = np.isfinite(at_face.kinetic_energy_mev)
                face_mev = np.where(alive, at_face.kinetic_energy_mev, 0.0)
                reached = alive & (face_mev >= transport.detector_threshold_mev(tables, scattered[:, 2]))
                lengths, _ = backend.bar_path_lengths(local_entry, scattered, boxes)
                probability = np.where(reached, fire_probability(lengths, boxes, emulator.hit_model), 0.0)
                total += weight * cos_theta * float(cumulative[0]) * area_m2 * float(np.mean(probability))
    return total


def sha256_of(path: Path) -> str:
    """Hex SHA-256 of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rounded(value: float) -> float:
    """Ten significant digits: enough for the test, stable across platforms in the last digits."""
    return float(f"{value:.10g}")


def golden_for_scene(scene_dir: Path, pods: dict[str, tuple[float, float]], tables_root: Path) -> dict[str, Any]:
    """Compute the golden record of one scene."""
    scene_path = scene_dir / "scene.usda"
    inputs = load_inputs(scene_path, tables_root=tables_root)
    emulator = build_emulator(inputs)
    if set(pods) != set(inputs.config.capsule_ids):
        raise ValueError(f"{scene_dir.name}: pods {sorted(pods)} differ from capsules {inputs.config.capsule_ids}")
    poses = {capsule_id: Pose((x, y, 0.0)) for capsule_id, (x, y) in pods.items()}
    scene = emulator._ray_scene(poses, {})
    capsules: dict[str, Any] = {}
    for capsule_id, pose in poses.items():
        fine = muon_rates(emulator, scene, pose, FINE)
        coarse = muon_rates(emulator, scene, pose, COARSE)
        events = event_rate(emulator, scene, pose, FINE)
        events_coarse = event_rate(emulator, scene, pose, COARSE)
        bins = []
        for (i, j), rates in sorted(fine.items()):
            other = coarse[(i, j)]
            transmission = rates.reached_hz / rates.accepted_hz if rates.accepted_hz > 0.0 else 0.0
            transmission_coarse = other.reached_hz / other.accepted_hz if other.accepted_hz > 0.0 else 0.0
            bins.append(
                {
                    "theta_bin": i,
                    "phi_bin": j,
                    "accepted_rate_hz": rounded(rates.accepted_hz),
                    "accepted_rate_unc_hz": rounded(abs(rates.accepted_hz - other.accepted_hz)),
                    "reached_rate_hz": rounded(rates.reached_hz),
                    "reached_rate_unc_hz": rounded(abs(rates.reached_hz - other.reached_hz)),
                    "transmission": rounded(transmission),
                    "transmission_unc": rounded(abs(transmission - transmission_coarse)),
                }
            )
        accepted = sum(rates.accepted_hz for rates in fine.values())
        reached = sum(rates.reached_hz for rates in fine.values())
        accepted_coarse = sum(rates.accepted_hz for rates in coarse.values())
        reached_coarse = sum(rates.reached_hz for rates in coarse.values())
        record: dict[str, Any] = {
            "position_m": list(pose.translation_m),
            "muon": {
                "accepted_rate_hz": rounded(accepted),
                "accepted_rate_unc_hz": rounded(abs(accepted - accepted_coarse)),
                "reached_rate_hz": rounded(reached),
                "reached_rate_unc_hz": rounded(abs(reached - reached_coarse)),
                "event_rate_hz": rounded(events),
                "event_rate_unc_hz": rounded(abs(events - events_coarse)),
                "bins": bins,
            },
            "neutron": None,
        }
        neutron_state = emulator._neutron_state(emulator.capsules[capsule_id], pose, scene)
        if neutron_state is not None:
            gamma = emulator.tables.response.gamma_rate_hz
            record["neutron"] = {
                "expected_rate_hz": rounded(neutron_state.expected_rate_hz),
                "gamma_rate_hz": rounded(gamma),
                "pulse_rate_hz": rounded(neutron_state.expected_rate_hz + gamma),
                "footprint_radius_m": rounded(neutron_state.footprint_radius_m),
                "footprint_soil_moisture_m3_m3": rounded(neutron_state.footprint_soil_moisture_m3_m3),
            }
        capsules[capsule_id] = record
    config = inputs.config
    return {
        "format_version": FORMAT_VERSION,
        "scene": scene_dir.name,
        "provenance": "own_model",
        "description": (
            "Expected MuonTruth rates (accepted straight lines, reached muons) per direction bin, the expected "
            "MuonEvent rate after scattering and the expected neutron pulse rates of every pod, by deterministic "
            "quadrature of the validated models (tools/make_golden.py)."
        ),
        "generator": "tools/make_golden.py",
        "model_version": MODEL_VERSION,
        "scene_sha256": sha256_of(scene_path),
        "environment_sha256": sha256_of(inputs.config_path),
        "muon_theta_max_deg": config.cosmic_ray.muon_theta_max_deg,
        "muon_energy_range_gev": [emulator.source.energy_lo_gev, emulator.source.energy_max_gev],
        "theta_edges_deg": [*THETA_EDGES_DEG, config.cosmic_ray.muon_theta_max_deg],
        "phi_edges_deg": list(PHI_EDGES_DEG),
        "phi_convention": "azimuth of the arrival direction (towards the sky) in map, atan2(y, x)",
        "quadrature": {
            "fine": dataclasses.asdict(FINE),
            "coarse": dataclasses.asdict(COARSE),
            "event_points": "Kronecker points per direction node for the event rate (see kronecker)",
            "uncertainty": "absolute difference of the fine and the coarse result",
        },
        "capsules": capsules,
    }


def main(argv: list[str] | None = None) -> int:
    """Write one golden file per scene."""
    repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--scenes", type=Path, default=repo / "scenes", help="directory of the test scenes")
    parser.add_argument("--tables-root", type=Path, default=repo, help="directory that contains tables/")
    parser.add_argument("--out", type=Path, default=repo / "tests" / "golden", help="output directory")
    parser.add_argument("--only", nargs="*", default=None, help="scene names (default: all)")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, pods in SCENE_PODS.items():
        if args.only and name not in args.only:
            continue
        golden = golden_for_scene(args.scenes / name, pods, args.tables_root)
        path = args.out / f"{name}.json"
        path.write_text(json.dumps(golden, indent=2) + "\n", encoding="utf-8")
        summary = ", ".join(
            f"{capsule}: {muon_record['reached_rate_hz']:.4g} Hz reached, {muon_record['event_rate_hz']:.4g} Hz events"
            for capsule, muon_record in ((c, r["muon"]) for c, r in golden["capsules"].items())
        )
        print(f"{path}: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
