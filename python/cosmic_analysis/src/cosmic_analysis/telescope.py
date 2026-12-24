"""The tracker as a pixel-pair muon telescope: track offsets, the open-sky expectation and transmission.

Each plane of the tracker is a 13 × 13 grid of pixels: the crossing of a bar of the X layer and a bar of
the Y layer (spec section 4). A muon that fires the top plane (2) and the bottom plane (0) defines the
pixel offset (Δi, Δj) = (bar_X,top − bar_X,bottom, bar_Y,top − bar_Y,bottom), the classic direction bin
of a two-plane muon telescope. Δi > 0 means the muon arrived from the +X side of the detector.

The open-sky expectation of every offset is the étendue integral of the pixel pairs with that offset,

    R(Δi, Δj) = N(Δi, Δj) ∫∫ J(cos θ) cos²θ / r² · w(s) w(t) ds dt,

with N = (13 − |Δi|)(13 − |Δj|) pixel pairs, the relative position (Δi·a + s, Δj·a + t, D) of two points in
the two pixels, r its length, cos θ = D / r, and w(s) = a − |s| the overlap density of two pixels of width
a. J(cos θ) is the integral intensity of the flux model above the energy needed to reach the bottom plane
(``docs/physics_models.md`` sections 2.1 and 3.2). Approximations, stated in QUESTIONS.md Q50: the two
layers of a plane are taken at their mean height, scattering and bar thresholds are ignored, and the pod
stands upright (its tilt is not applied).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_core.channels import BAR_WIDTH_M, NUM_BARS, NUM_PLANES, layer_centre_z_m
from cosmic_emulator import transport
from cosmic_emulator.models import muon
from cosmic_emulator.tables import EnergyThresholdTables

FloatArray = npt.NDArray[np.float64]

TOP_PLANE: Final = NUM_PLANES - 1
BOTTOM_PLANE: Final = 0
LAYER_X: Final = 0
LAYER_Y: Final = 1
#: Largest pixel offset and number of offsets per axis (−12 … 12).
MAX_OFFSET: Final = NUM_BARS - 1
OFFSETS: Final = 2 * MAX_OFFSET + 1
#: Gauss-Legendre nodes per half of the pixel overlap density, per axis.
OVERLAP_NODES: Final = 8
#: Zenith-cosine grid of the integral intensity J(cos θ).
COSINE_NODES: Final = 257
#: Energy nodes of the integral flux on [ln E_lo, ln E_max].
FLUX_ENERGY_NODES: Final = 4097


def plane_height_m(plane: int) -> float:
    """Mean height of the two layers of a plane in ``muon_detector_link``."""
    return 0.5 * (layer_centre_z_m(plane, LAYER_X) + layer_centre_z_m(plane, LAYER_Y))


#: Vertical distance between the top and the bottom plane.
SEPARATION_M: Final = plane_height_m(TOP_PLANE) - plane_height_m(BOTTOM_PLANE)


@dataclass(frozen=True, slots=True)
class Hit:
    """One fired bar of a muon event (raw record fields of ``cosmic_sensor_msgs/MuonHit``)."""

    plane: int
    layer: int
    bar: int
    amplitude_pe: float


def pixel_offset(hits: Iterable[Hit]) -> tuple[int, int] | None:
    """(Δi, Δj) of an event, from the strongest bar of each layer of the top and bottom planes.

    Returns None unless both layers of both planes fired.
    """
    strongest: dict[tuple[int, int], tuple[float, int]] = {}
    for hit in hits:
        if hit.plane not in (TOP_PLANE, BOTTOM_PLANE):
            continue
        key = (hit.plane, hit.layer)
        if key not in strongest or hit.amplitude_pe > strongest[key][0]:
            strongest[key] = (hit.amplitude_pe, hit.bar)
    needed = [(plane, layer) for plane in (TOP_PLANE, BOTTOM_PLANE) for layer in (LAYER_X, LAYER_Y)]
    if any(key not in strongest for key in needed):
        return None
    bar = {key: strongest[key][1] for key in needed}
    return (
        bar[(TOP_PLANE, LAYER_X)] - bar[(BOTTOM_PLANE, LAYER_X)],
        bar[(TOP_PLANE, LAYER_Y)] - bar[(BOTTOM_PLANE, LAYER_Y)],
    )


def offset_index(offset: tuple[int, int]) -> tuple[int, int]:
    """Array index of an offset: (Δi + 12, Δj + 12)."""
    return offset[0] + MAX_OFFSET, offset[1] + MAX_OFFSET


class IntegralFlux:
    """J(E, θ) = ∫_E^{E_max} dI/(dE dΩ)(E', θ) dE' in m⁻² s⁻¹ sr⁻¹ (cumulative trapezoid rule in ln E)."""

    def __init__(self, energy_lo_gev: float, energy_max_gev: float) -> None:
        """Prepare the ln E grid of the energy range of the source (E is the total energy)."""
        if not 0.0 < energy_lo_gev < energy_max_gev:
            raise ValueError(f"empty energy range {energy_lo_gev}..{energy_max_gev} GeV")
        self.u = np.linspace(math.log(energy_lo_gev), math.log(energy_max_gev), FLUX_ENERGY_NODES)
        self.energy_lo_gev = energy_lo_gev
        self._cache: dict[float, FloatArray] = {}

    def cumulative(self, cos_theta: float) -> FloatArray:
        """J at every grid node for one zenith angle."""
        cached = self._cache.get(cos_theta)
        if cached is not None:
            return cached
        energy = np.exp(self.u)
        integrand = np.asarray(muon.flux_m2_s_sr_gev(energy, cos_theta)) * energy
        pieces = 0.5 * (integrand[1:] + integrand[:-1]) * np.diff(self.u)
        result: FloatArray = np.concatenate([np.cumsum(pieces[::-1])[::-1], [0.0]])
        self._cache[cos_theta] = result
        return result

    def above(self, energy_gev: FloatArray, cos_theta: float) -> FloatArray:
        """J(max(E, E_lo), θ); 0 above E_max and for infinite E."""
        energy = np.asarray(energy_gev, dtype=np.float64)
        u = np.log(np.maximum(np.where(np.isfinite(energy), energy, self.energy_lo_gev), self.energy_lo_gev))
        result: FloatArray = np.interp(u, self.u, self.cumulative(cos_theta), right=0.0)
        return np.where(np.isfinite(energy), result, 0.0)


def _overlap_nodes() -> tuple[FloatArray, FloatArray]:
    """Nodes s on [−a, a] and weights of ∫ g(s) (a − |s|) ds (Gauss-Legendre on each half)."""
    x, w = np.polynomial.legendre.leggauss(OVERLAP_NODES)
    half = 0.5 * BAR_WIDTH_M
    right = half * (x + 1.0)
    nodes = np.concatenate([-right[::-1], right])
    weights = np.concatenate([w[::-1], w]) * half * (BAR_WIDTH_M - np.abs(nodes))
    return nodes, weights


# QUESTION(Q50): mean plane heights, no scattering or thresholds, upright pod.
def open_sky_rate_hz(tables: EnergyThresholdTables, energy_min_gev: float, energy_max_gev: float) -> FloatArray:
    """Expected open-sky rate of every pixel offset, Hz, as a (25, 25) array indexed by :func:`offset_index`.

    Args:
        tables: energy-threshold tables (for the material between the top face and the bottom plane).
        energy_min_gev: lower total energy of the muon source (``cosmic_ray.muon_energy_min_gev``).
        energy_max_gev: upper total energy (``cosmic_ray.muon_energy_max_gev``).
    """
    flux = IntegralFlux(max(energy_min_gev, muon.MUON_MASS_MEV / muon.MEV_PER_GEV), energy_max_gev)
    largest_tan = math.hypot(MAX_OFFSET + 1, MAX_OFFSET + 1) * BAR_WIDTH_M / SEPARATION_M
    cos_grid = np.linspace(1.0 / math.sqrt(1.0 + largest_tan**2), 1.0, COSINE_NODES)
    threshold_mev = transport.detector_threshold_mev(tables, cos_grid)
    needed_gev = (threshold_mev + muon.MUON_MASS_MEV) / muon.MEV_PER_GEV
    intensity = np.array(
        [float(flux.above(np.array([e]), float(c))[0]) for e, c in zip(needed_gev, cos_grid, strict=True)]
    )
    nodes, weights = _overlap_nodes()
    pair_weight = np.outer(weights, weights)
    result = np.zeros((OFFSETS, OFFSETS))
    for di in range(-MAX_OFFSET, MAX_OFFSET + 1):
        dx = di * BAR_WIDTH_M + nodes[:, np.newaxis]
        for dj in range(-MAX_OFFSET, MAX_OFFSET + 1):
            dy = dj * BAR_WIDTH_M + nodes[np.newaxis, :]
            r2 = dx**2 + dy**2 + SEPARATION_M**2
            cos_theta = SEPARATION_M / np.sqrt(r2)
            integrand = np.interp(cos_theta, cos_grid, intensity) * cos_theta**2 / r2
            pairs = (NUM_BARS - abs(di)) * (NUM_BARS - abs(dj))
            result[offset_index((di, dj))] = pairs * float(np.sum(pair_weight * integrand))
    return result


@dataclass
class TransmissionHistogram:
    """Counts per pixel offset over an exposure, against the open-sky expectation."""

    expected_rate_hz: FloatArray
    counts: npt.NDArray[np.int64]
    exposure_s: float = 0.0

    @classmethod
    def empty(cls, expected_rate_hz: FloatArray) -> TransmissionHistogram:
        """A histogram without counts."""
        return cls(expected_rate_hz, np.zeros(expected_rate_hz.shape, dtype=np.int64))

    def add(self, offset: tuple[int, int]) -> None:
        """Count one event."""
        self.counts[offset_index(offset)] += 1

    def reset(self) -> None:
        """Forget every count and the exposure (the pod moved)."""
        self.counts[:] = 0
        self.exposure_s = 0.0

    def transmission(self, min_expected: float) -> tuple[FloatArray, FloatArray, npt.NDArray[np.bool_]]:
        """Observed / expected counts, its Poisson error, and the cells with at least ``min_expected`` expected."""
        expected = self.expected_rate_hz * self.exposure_s
        valid = expected >= min_expected
        safe = np.where(valid, expected, 1.0)
        ratio = np.where(valid, self.counts / safe, np.nan)
        error = np.where(valid, np.sqrt(np.maximum(self.counts, 1)) / safe, np.nan)
        return ratio, error, valid

    def overall(self) -> float:
        """Total observed / total expected counts (NaN before any exposure)."""
        expected = float(np.sum(self.expected_rate_hz)) * self.exposure_s
        return float(np.sum(self.counts)) / expected if expected > 0.0 else math.nan
