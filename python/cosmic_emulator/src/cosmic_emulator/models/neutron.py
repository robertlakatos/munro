"""Neutron response models (``docs/physics_models.md`` section 4).

Calibration function, correction factors, the radial weighting function W_r of Schrön et al. (2017)
with its footprint radius R86, and the penetration depth D86.
"""

from __future__ import annotations

import functools
import itertools
import math
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_emulator.models.quadrature import bisect, simpson, simpson_nodes

FloatArray = npt.NDArray[np.float64]
ArrayLike = float | FloatArray

# --- Calibration (Desilets et al. 2010, Eq. A1, as restated by Zreda et al. 2012, Eq. 4) -------------
CALIBRATION_A0: Final = 0.0808
CALIBRATION_A1: Final = 0.372
CALIBRATION_A2: Final = 0.115
#: Density of liquid water, kg/m³ (header of the PDG table muE_water_liquid.txt).
WATER_DENSITY_KG_M3: Final = 1000.0
#: Validity limit of the calibration function, kg/kg (Zreda et al. 2012).
CALIBRATION_MIN_KG_KG: Final = 0.02

# --- Corrections (Zreda et al. 2012, Eqs. 5-7; section 4.4) ------------------------------------------
#: Standard acceleration of gravity, m/s² (exact by definition, SI).
STANDARD_GRAVITY_M_S2: Final = 9.80665
#: Attenuation length of high-energy neutrons, g/cm² (midpoint of 128-142 g/cm²); needs_measurement (Q21).
ATTENUATION_LENGTH_G_CM2: Final = 135.0
KG_M2_PER_G_CM2: Final = 10.0
#: The attenuation length as a pressure, Pa.
ATTENUATION_LENGTH_PA: Final = ATTENUATION_LENGTH_G_CM2 * KG_M2_PER_G_CM2 * STANDARD_GRAVITY_M_S2
#: Water-vapour coefficient, m³/g (Zreda et al. 2012, Eq. 6).
VAPOUR_COEFF_M3_G: Final = 0.0054
#: Reference absolute humidity of N₀, g/m³ (QUESTIONS.md Q22).
REFERENCE_HUMIDITY_G_M3: Final = 0.0
#: Reference intensity of ``cosmic_ray.intensity_scale``.
REFERENCE_INTENSITY: Final = 1.0
SECONDS_PER_HOUR: Final = 3600.0
PA_PER_HPA: Final = 100.0

# --- Footprint (Schrön et al. 2017, Eq. 6 and Appendix A, Table A1; section 4.3) ---------------------
#: Branch ends of Eq. 6 and the truncation radius, m.
BRANCH_NEAR_M: Final = 1.0
BRANCH_FAR_M: Final = 50.0
R_MAX_M: Final = 600.0
BREAKS_M: Final = (0.0, BRANCH_NEAR_M, BRANCH_FAR_M, R_MAX_M)
#: Fraction of the signal inside the footprint radius (Köhli et al. 2015, Eq. 2).
FOOTPRINT_FRACTION: Final = 0.86
#: Domain of the parameter functions used by the emulator (section 4.3, validity).
SOIL_MOISTURE_MIN_M3_M3: Final = 0.02
SOIL_MOISTURE_MAX_M3_M3: Final = 0.50
HUMIDITY_MIN_G_M3: Final = 0.0
HUMIDITY_MAX_G_M3: Final = 25.0
#: Bisection steps for R86 (as the Lean generator).
R86_BISECTION_STEPS: Final = 80
#: Detector-height range of the neutron model, m (spec section 4, ADR-0004; section 4.5).
HEIGHT_MIN_M: Final = 0.1
HEIGHT_MAX_M: Final = 1.5


def gravimetric_kg_kg(
    soil_moisture_m3_m3: ArrayLike, bulk_density_kg_m3: float, lattice_water_kg_kg: float
) -> ArrayLike:
    """θ_g = θ_v ρ_w/ρ_bulk + θ_lw (section 4.2)."""
    result = np.asarray(soil_moisture_m3_m3) * WATER_DENSITY_KG_M3 / bulk_density_kg_m3 + lattice_water_kg_kg
    return float(result) if np.ndim(result) == 0 else result


def relative_rate(water_equivalent_kg_kg: ArrayLike) -> ArrayLike:
    """N/N₀ = a₀/(θ_g + a₂) + a₁, the forward calibration function (section 4.2)."""
    result = CALIBRATION_A0 / (np.asarray(water_equivalent_kg_kg) + CALIBRATION_A2) + CALIBRATION_A1
    return float(result) if np.ndim(result) == 0 else result


def water_equivalent_kg_kg(relative: ArrayLike) -> ArrayLike:
    """θ_g = a₀/(N/N₀ − a₁) − a₂, the published direction (Zreda et al. 2012, Eq. 4)."""
    result = CALIBRATION_A0 / (np.asarray(relative) - CALIBRATION_A1) - CALIBRATION_A2
    return float(result) if np.ndim(result) == 0 else result


def pressure_factor(reference_pressure_pa: float, attenuation_length_pa: float, pressure_pa: float) -> float:
    """f_P = exp((P₀ − P)/L), forward direction (Zreda et al. 2012, Eq. 5; QUESTIONS.md Q21)."""
    return math.exp((reference_pressure_pa - pressure_pa) / attenuation_length_pa)


def vapour_factor(coefficient_m3_g: float, reference_humidity_g_m3: float, humidity_g_m3: float) -> float:
    """f_v = 1/(1 + α(ρ_v − ρ_v,ref)) (Zreda et al. 2012, Eq. 6)."""
    return 1.0 / (1.0 + coefficient_m3_g * (humidity_g_m3 - reference_humidity_g_m3))


def intensity_factor(reference_intensity: float, intensity: float) -> float:
    """f_I = I/I₀ (Zreda et al. 2012, Eq. 7)."""
    return intensity / reference_intensity


def combined_factor(
    reference_pressure_pa: float, pressure_pa: float, humidity_g_m3: float, intensity_scale: float
) -> float:
    """Product of the three correction factors with the model's parameters (section 4.4)."""
    return (
        pressure_factor(reference_pressure_pa, ATTENUATION_LENGTH_PA, pressure_pa)
        * vapour_factor(VAPOUR_COEFF_M3_G, REFERENCE_HUMIDITY_G_M3, humidity_g_m3)
        * intensity_factor(REFERENCE_INTENSITY, intensity_scale)
    )


def height_factor(height_m: float) -> float:
    """f_h(z_d) = 1 in v0 (section 4.5, needs_measurement, QUESTIONS.md Q23)."""
    del height_m
    return 1.0


def expected_rate_hz(n0_counts_per_hour: float, water_equivalent: float, correction: float, height: float) -> float:
    """Ṅ = N₀/3600 · g(θ_g) · f_P f_v f_I · f_h (section 4.1)."""
    return n0_counts_per_hour / SECONDS_PER_HOUR * float(relative_rate(water_equivalent)) * correction * height


@dataclass(frozen=True, slots=True)
class FootprintParams:
    """F₀..F₈ of Schrön et al. (2017), Appendix A, Table A1 (QUESTIONS.md Q28: θ in m³/m³)."""

    f0: float
    f1: float
    f2: float
    f3: float
    f4: float
    f5: float
    f6: float
    f7: float
    f8: float


def footprint_params(humidity_g_m3: float, soil_moisture_m3_m3: float) -> FootprintParams:
    """Return F₀..F₈ for air humidity h (g/m³) and soil moisture θ (m³/m³), Table A1 verbatim."""
    h, t = humidity_g_m3, soil_moisture_m3_m3
    return FootprintParams(
        f0=3.7,
        f1=8735.0 * (1.0 + 0.00978 * h) * math.exp(-22.689 * t) + 11720.0 * (1.0 + 0.003632 * h) - 9306.0 * t,
        f2=((6.851e-5 * h - 0.027925) * math.exp(-6.6577 * t / (1.0 + 12.2755 * t)) + 0.028544) * (1.0 + 0.002455 * h),
        f3=247970.0 * (1.0 + 0.00191 * h) * math.exp(-23.289 * t) + 374655.0 - 258552.0 * t,
        f4=0.054818 * math.exp(-21.032 * t) + 0.6373 - 0.0791 * t + 5.425e-4 * h,
        f5=(39006.0 - 15002330.0 / (2009.24 * t + h - 0.13)) * (0.01181 - t) * math.exp(-3.146 * t)
        - 16.7417 * h * t
        + 3727.0,
        f6=6.031e-5 * (h + 98.5) + 0.0013826 * t,
        f7=(11747.0 * (1.0 - 0.00475 * h) * math.exp(-55.033 * t * (1.0 - 0.00604 * h)) + 4521.0 - 3347.4 * t)
        * (2.0 + 0.01998 * h),
        f8=((8.81e-5 * h - 0.01543) * math.exp(-13.29 * t / (1.0 + 0.0405 * h + 26.74 * t)) + 0.01807)
        * (2.0 + 0.0011 * h),
    )


def pressure_scale(pressure_hpa: float) -> float:
    """F_p = 0.4922/(0.86 − exp(−p/1013 hPa)) (Schrön et al. 2017, Appendix A)."""
    return 0.4922 / (0.86 - math.exp(-pressure_hpa / 1013.0))


def vegetation_scale(vegetation_height_m: float, soil_moisture_m3_m3: float) -> float:
    """F_veg = 1 − 0.17 (1 − exp(−0.41 H_veg)) (1 + exp(−9.25 θ)) (Schrön et al. 2017, Appendix A)."""
    return 1.0 - 0.17 * (1.0 - math.exp(-0.41 * vegetation_height_m)) * (1.0 + math.exp(-9.25 * soil_moisture_m3_m3))


def scaled_distance_m(
    r_m: ArrayLike, soil_moisture_m3_m3: float, pressure_hpa: float, vegetation_height_m: float
) -> ArrayLike:
    """r* = r / F_p / F_veg (Schrön et al. 2017, Appendix A)."""
    result = np.asarray(r_m) / pressure_scale(pressure_hpa) / vegetation_scale(vegetation_height_m, soil_moisture_m3_m3)
    return float(result) if np.ndim(result) == 0 else result


def branch(k: int, q: FootprintParams, rs: FloatArray) -> FloatArray:
    """Branch ``k`` of Eq. 6 as a smooth function of the scaled distance (0: ≤ 1 m, 1: ≤ 50 m, 2: < 600 m)."""
    if k == 0:
        return (q.f1 * np.exp(-q.f2 * rs) + q.f3 * np.exp(-q.f4 * rs)) * (1.0 - np.exp(-q.f0 * rs))
    if k == 1:
        return q.f1 * np.exp(-q.f2 * rs) + q.f3 * np.exp(-q.f4 * rs)
    return q.f5 * np.exp(-q.f6 * rs) + q.f7 * np.exp(-q.f8 * rs)


def radial_weight(
    r_m: ArrayLike, humidity_g_m3: float, soil_moisture_m3_m3: float, pressure_hpa: float, vegetation_height_m: float
) -> ArrayLike:
    """W_r of Schrön et al. (2017), Eq. 6: branches chosen by r, evaluated at r*; 0 for r ≤ 0 and r ≥ 600 m."""
    r = np.asarray(r_m, dtype=np.float64)
    q = footprint_params(humidity_g_m3, soil_moisture_m3_m3)
    rs = np.asarray(scaled_distance_m(r, soil_moisture_m3_m3, pressure_hpa, vegetation_height_m), dtype=np.float64)
    result = np.select(
        [r <= 0.0, r <= BRANCH_NEAR_M, r <= BRANCH_FAR_M, r < R_MAX_M],
        [np.zeros_like(r), branch(0, q, rs), branch(1, q, rs), branch(2, q, rs)],
        default=0.0,
    )
    return float(result) if np.ndim(result) == 0 else result


def d86_cm(bulk_density_g_cm3: float, scaled_distance: ArrayLike, soil_moisture_m3_m3: float) -> ArrayLike:
    """Penetration depth D86 in cm (Schrön et al. 2017, Appendix A); bulk density in g/cm³."""
    t = soil_moisture_m3_m3
    result = (
        1.0
        / bulk_density_g_cm3
        * (8.321 + 0.14249 * (0.96655 + np.exp(-0.01 * np.asarray(scaled_distance))) * (20.0 + t) / (0.0429 + t))
    )
    return float(result) if np.ndim(result) == 0 else result


def _branch_of_distance(
    k: int,
    q: FootprintParams,
    r_m: FloatArray,
    *,
    soil_moisture_m3_m3: float,
    pressure_hpa: float,
    vegetation_height_m: float,
) -> FloatArray:
    """Branch ``k`` of Eq. 6 as a function of the distance r (scaled inside)."""
    rs = np.asarray(scaled_distance_m(r_m, soil_moisture_m3_m3, pressure_hpa, vegetation_height_m))
    return branch(k, q, rs)


def cumulative_weight(
    r_m: float,
    humidity_g_m3: float,
    soil_moisture_m3_m3: float,
    pressure_hpa: float,
    vegetation_height_m: float,
    *,
    intervals: int,
) -> float:
    """∫₀^R W_r dr by Simpson on each branch with its own smooth formula (as the Lean generator)."""
    q = footprint_params(humidity_g_m3, soil_moisture_m3_m3)
    total = 0.0
    for k, (lo, hi) in enumerate(itertools.pairwise(BREAKS_M)):
        if r_m > lo:
            integrand = functools.partial(
                _branch_of_distance,
                k,
                q,
                soil_moisture_m3_m3=soil_moisture_m3_m3,
                pressure_hpa=pressure_hpa,
                vegetation_height_m=vegetation_height_m,
            )
            total += simpson(integrand, lo, min(r_m, hi), intervals)
    return total


def footprint_radius_m(
    humidity_g_m3: float, soil_moisture_m3_m3: float, pressure_hpa: float, vegetation_height_m: float, intervals: int
) -> float:
    """R86: ∫₀^R86 W_r = 0.86 ∫₀^600 W_r (Köhli et al. 2015, Eq. 2, on the truncated domain)."""
    args = (humidity_g_m3, soil_moisture_m3_m3, pressure_hpa, vegetation_height_m)
    total = cumulative_weight(R_MAX_M, *args, intervals=intervals)
    return bisect(
        lambda r: cumulative_weight(r, *args, intervals=intervals) - FOOTPRINT_FRACTION * total,
        0.0,
        R_MAX_M,
        R86_BISECTION_STEPS,
    )


@dataclass(frozen=True, slots=True)
class RadialQuadrature:
    """Simpson nodes of [0, 600 m] per branch of Eq. 6, used to weight a moisture field (section 4.3)."""

    r_m: FloatArray
    weights_m: FloatArray
    branch_index: npt.NDArray[np.int64]


def radial_quadrature(intervals: tuple[int, int, int]) -> RadialQuadrature:
    """Return per-branch Simpson nodes; the nodes at the branch ends appear once per branch."""
    nodes, weights, branches = [], [], []
    for k, (lo, hi) in enumerate(itertools.pairwise(BREAKS_M)):
        r, w = simpson_nodes(lo, hi, intervals[k])
        nodes.append(r)
        weights.append(w)
        branches.append(np.full(r.shape, k, dtype=np.int64))
    return RadialQuadrature(np.concatenate(nodes), np.concatenate(weights), np.concatenate(branches))


def quadrature_weights(
    quadrature: RadialQuadrature,
    humidity_g_m3: float,
    soil_moisture_m3_m3: float,
    pressure_hpa: float,
    vegetation_height_m: float,
) -> FloatArray:
    """Return the normalised radial weights w(r_j) Δr_j at the quadrature nodes; they sum to 1.

    Each node is evaluated with the formula of its own branch, so the jumps of Eq. 6 at 1 m and 50 m do
    not enter the quadrature (as ``cumulative_weight``).
    """
    q = footprint_params(humidity_g_m3, soil_moisture_m3_m3)
    rs = np.asarray(
        scaled_distance_m(quadrature.r_m, soil_moisture_m3_m3, pressure_hpa, vegetation_height_m), dtype=np.float64
    )
    values = np.empty_like(rs)
    for k in range(len(BREAKS_M) - 1):
        mask = quadrature.branch_index == k
        values[mask] = branch(k, q, rs[mask])
    raw = values * quadrature.weights_m
    result: FloatArray = raw / np.sum(raw)
    return result


def clamp_footprint_domain(humidity_g_m3: float, soil_moisture_m3_m3: float) -> tuple[float, float, bool]:
    """Clamp h and θ to the domain of the parameter functions; the flag says whether anything changed."""
    h = min(max(humidity_g_m3, HUMIDITY_MIN_G_M3), HUMIDITY_MAX_G_M3)
    t = min(max(soil_moisture_m3_m3, SOIL_MOISTURE_MIN_M3_M3), SOIL_MOISTURE_MAX_M3_M3)
    return h, t, (h != humidity_g_m3) or (t != soil_moisture_m3_m3)
