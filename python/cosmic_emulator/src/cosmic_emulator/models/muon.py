"""Muon source, transport and scattering models (``docs/physics_models.md`` sections 2 and 3).

All functions accept NumPy arrays or floats and broadcast. Energies carry their unit in the name
(``_gev`` total energy in GeV, ``_mev`` kinetic energy in MeV unless stated otherwise); opacity is in
kg/m² and CSDA range in g/cm² where the PDG tables use it.
"""

from __future__ import annotations

import math
from typing import Final, overload

import numpy as np
import numpy.typing as npt

from cosmic_emulator.models.quadrature import simpson, simpson_nodes

FloatArray = npt.NDArray[np.float64]
ArrayLike = float | FloatArray

# --- Constants (sources in docs/physics_models.md) --------------------------------------------------
#: Muon mass in MeV, header of the PDG muon tables (Groom et al. 2001, 2024 files); section 3.5.
MUON_MASS_MEV: Final = 105.65839
MEV_PER_GEV: Final = 1000.0
#: The flux formula is per cm²; the emulator uses m² (section 2.1).
CM2_PER_M2: Final = 1.0e4
#: kg/m² per g/cm².
KG_M2_PER_G_CM2: Final = 10.0

#: Guan et al. (2015), Eq. 2, parameters P1..P5 (Chirkin 2004, Table 1).
GUAN_P1: Final = 0.102573
GUAN_P2: Final = -0.068287
GUAN_P3: Final = 0.958633
GUAN_P4: Final = 0.0407253
GUAN_P5: Final = 0.817285
#: Guan et al. (2015), Eq. 3 (Gaisser formula, Eq. 1; PDG 2022 Eq. 30.4), cm⁻² s⁻¹ sr⁻¹ GeV⁻¹.
FLUX_NORM_CM2_S_SR_GEV: Final = 0.14
SPECTRAL_INDEX: Final = 2.7
LOW_ENERGY_GEV: Final = 3.64
LOW_ENERGY_EXPONENT: Final = 1.29
MESON_FACTOR: Final = 1.1
PION_ENERGY_GEV: Final = 115.0
KAON_ENERGY_GEV: Final = 850.0
KAON_WEIGHT: Final = 0.054
#: CMS (2010) surface charge ratio μ⁺/μ⁻ (section 2.3).
CHARGE_RATIO: Final = 1.2766
#: Highland formula (PDG 2024, Eq. 34.16), MeV and dimensionless.
HIGHLAND_SCALE_MEV: Final = 13.6
HIGHLAND_LOG_COEFF: Final = 0.038


# --- Sea-level flux (section 2.1) -------------------------------------------------------------------
@overload
def cos_theta_star(cos_theta: float) -> float: ...
@overload
def cos_theta_star(cos_theta: FloatArray) -> FloatArray: ...
def cos_theta_star(cos_theta: ArrayLike) -> ArrayLike:
    """Return cos θ* at the production point (Guan et al. 2015, Eq. 2, from Chirkin 2004)."""
    c = np.asarray(cos_theta, dtype=np.float64)
    numerator = c * c + GUAN_P1**2 + GUAN_P2 * np.power(c, GUAN_P3) + GUAN_P4 * np.power(c, GUAN_P5)
    denominator = 1.0 + GUAN_P1**2 + GUAN_P2 + GUAN_P4
    result = np.sqrt(numerator / denominator)
    return float(result) if np.ndim(result) == 0 else result


def flux_m2_s_sr_gev(energy_gev: ArrayLike, cos_theta: ArrayLike) -> FloatArray:
    """Differential muon intensity dI/(dE dΩ) in m⁻² s⁻¹ sr⁻¹ GeV⁻¹ (Guan et al. 2015, Eq. 3).

    ``energy_gev`` is the total muon energy (QUESTIONS.md Q18); ``cos_theta`` the ground zenith cosine.
    """
    e = np.asarray(energy_gev, dtype=np.float64)
    cs = np.asarray(cos_theta_star(np.asarray(cos_theta, dtype=np.float64)), dtype=np.float64)
    base = e * (1.0 + LOW_ENERGY_GEV / (e * np.power(cs, LOW_ENERGY_EXPONENT)))
    meson = 1.0 / (1.0 + MESON_FACTOR * e * cs / PION_ENERGY_GEV) + KAON_WEIGHT / (
        1.0 + MESON_FACTOR * e * cs / KAON_ENERGY_GEV
    )
    result: FloatArray = CM2_PER_M2 * FLUX_NORM_CM2_S_SR_GEV * np.power(base, -SPECTRAL_INDEX) * meson
    return result


def positive_fraction() -> float:
    """Return the probability that a muon is positive, R/(1 + R) (CMS 2010; section 2.3)."""
    return CHARGE_RATIO / (1.0 + CHARGE_RATIO)


def intensity_m2_s_sr(cos_theta: float, energy_min_gev: float, energy_max_gev: float, intervals: int) -> float:
    """Return ∫ dI/(dE dΩ) dE over [E_min, E_max] at fixed zenith (Simpson in ln E; section 3.3)."""
    return simpson(
        lambda u: flux_m2_s_sr_gev(np.exp(u), cos_theta) * np.exp(u),
        math.log(energy_min_gev),
        math.log(energy_max_gev),
        intervals,
    )


def plane_rate_m2_s(
    theta_max_rad: float, energy_min_gev: float, energy_max_gev: float, theta_intervals: int, energy_intervals: int
) -> float:
    """Return the rate through a horizontal plane, 2π ∫ I(θ) cos θ sin θ dθ, in m⁻² s⁻¹ (section 2.4)."""
    theta, theta_weights = simpson_nodes(0.0, theta_max_rad, theta_intervals)
    log_e, log_e_weights = simpson_nodes(math.log(energy_min_gev), math.log(energy_max_gev), energy_intervals)
    energy = np.exp(log_e)
    cos_theta = np.cos(theta)
    flux = flux_m2_s_sr_gev(energy[np.newaxis, :], cos_theta[:, np.newaxis])
    intensity = np.sum(flux * (energy * log_e_weights)[np.newaxis, :], axis=1)
    return float(2.0 * math.pi * np.sum(theta_weights * intensity * cos_theta * np.sin(theta)))


# --- Zenith-angle proposal (section 2.5) ------------------------------------------------------------
def zenith_norm(n: int, theta_max_rad: float) -> float:
    """Return 1 − cos^(n+1) θ_max, the normaliser of the proposal density."""
    return 1.0 - math.cos(theta_max_rad) ** (n + 1)


def zenith_cdf(n: int, theta_max_rad: float, theta_rad: ArrayLike) -> ArrayLike:
    """CDF of the density ∝ cosⁿθ sin θ on [0, θ_max] (proven in ``formal/Physics/Zenith.lean``)."""
    result = (1.0 - np.power(np.cos(theta_rad), n + 1)) / zenith_norm(n, theta_max_rad)
    return float(result) if np.ndim(result) == 0 else result


def zenith_pdf(n: int, theta_max_rad: float, theta_rad: ArrayLike) -> ArrayLike:
    """Normalised density (n+1) cosⁿθ sin θ / (1 − cos^(n+1) θ_max)."""
    result = (n + 1) * np.power(np.cos(theta_rad), n) * np.sin(theta_rad) / zenith_norm(n, theta_max_rad)
    return float(result) if np.ndim(result) == 0 else result


def zenith_inverse_cdf(n: int, theta_max_rad: float, u: ArrayLike) -> ArrayLike:
    """Inverse CDF arccos[(1 − u (1 − cos^(n+1) θ_max))^(1/(n+1))] (proven to sample the CDF exactly)."""
    result = np.arccos(np.power(1.0 - np.asarray(u) * zenith_norm(n, theta_max_rad), 1.0 / (n + 1)))
    return float(result) if np.ndim(result) == 0 else result


# --- Energy loss with constant a, b (section 3.2, closed form; vectors only) -------------------------
def energy_after_opacity(a: float, b: float, energy0: float, opacity: float) -> float:
    """E(X) = (E₀ + a/b) e^(−bX) − a/b; a value ≤ 0 means the muon stopped (PDG Eq. 34.39 solved)."""
    return (energy0 + a / b) * math.exp(-b * opacity) - a / b


def energy_min_closed(a: float, b: float, opacity: float) -> float:
    """E_min(ϱ) = (a/b)(e^(bϱ) − 1), the energy needed to cross ϱ."""
    return a / b * (math.exp(b * opacity) - 1.0)


def range_closed(a: float, b: float, energy0: float) -> float:
    """x₀ = ln(1 + E₀/E_μc)/b with E_μc = a/b (PDG 2024, Eq. 34.40)."""
    return math.log(1.0 + energy0 / (a / b)) / b


# --- CSDA tables: log-log interpolation (section 3.2) -----------------------------------------------
def log_log_interp(xs: FloatArray, ys: FloatArray, x: FloatArray) -> FloatArray:
    """Piecewise-linear interpolation of (ln x, ln y) through strictly increasing positive points.

    Below the first point the curve is the straight line through the origin and the first point; above
    the last point the result is NaN (the emulator raises, section 3.2). Negative ``x`` gives NaN.
    """
    x = np.asarray(x, dtype=np.float64)
    result = np.full(x.shape, np.nan)
    below = (x >= 0.0) & (x <= xs[0])
    result[below] = ys[0] * x[below] / xs[0]
    inside = (x > xs[0]) & (x <= xs[-1])
    xi = x[inside]
    index = np.clip(np.searchsorted(xs, xi, side="left"), 1, len(xs) - 1)
    lx0, lx1 = np.log(xs[index - 1]), np.log(xs[index])
    ly0, ly1 = np.log(ys[index - 1]), np.log(ys[index])
    fraction = (np.log(xi) - lx0) / (lx1 - lx0)
    result[inside] = np.exp(ly0 + fraction * (ly1 - ly0))
    return result


# --- Kinematics and multiple scattering (sections 3.4, 3.5) -----------------------------------------
def momentum_beta(kinetic_energy_mev: ArrayLike) -> tuple[ArrayLike, ArrayLike]:
    """Return momentum (MeV/c) and β of a muon with kinetic energy T: E = T + m, pc = √(E² − m²)."""
    e = np.asarray(kinetic_energy_mev, dtype=np.float64) + MUON_MASS_MEV
    p = np.sqrt(e * e - MUON_MASS_MEV * MUON_MASS_MEV)
    beta = p / e
    if np.ndim(p) == 0:
        return float(p), float(beta)
    return p, beta


def highland_t_min(beta: ArrayLike) -> ArrayLike:
    """Lower end of the Highland domain for charge 1, e^(−1/0.038) β² (QUESTIONS.md Q25)."""
    result = math.exp(-1.0 / HIGHLAND_LOG_COEFF) * np.asarray(beta) * np.asarray(beta)
    return float(result) if np.ndim(result) == 0 else result


def highland_theta0_rad(momentum_mev: ArrayLike, beta: ArrayLike, thickness_x0: ArrayLike) -> ArrayLike:
    """Projected rms angle θ₀ = 13.6 MeV/(βcp) √t [1 + 0.038 ln(t/β²)] (PDG 2024, Eq. 34.16); 0 below the domain."""
    p = np.asarray(momentum_mev, dtype=np.float64)
    b = np.asarray(beta, dtype=np.float64)
    t = np.asarray(thickness_x0, dtype=np.float64)
    inside = t > highland_t_min(b)
    safe_t = np.where(inside, t, 1.0)
    value = HIGHLAND_SCALE_MEV / (b * p) * np.sqrt(safe_t) * (1.0 + HIGHLAND_LOG_COEFF * np.log(safe_t / (b * b)))
    result = np.where(inside, value, 0.0)
    return float(result) if np.ndim(result) == 0 else result


def highland_theta0_varying_rad(
    inverse_beta_p_squared_mean: ArrayLike, beta_detector: ArrayLike, thickness_x0: ArrayLike
) -> ArrayLike:
    """Highland θ₀ with the own extension for changing momentum (section 3.4).

    ``inverse_beta_p_squared_mean`` is Σ (tᵢ/t)/(βᵢpᵢ)² in (MeV/c)⁻²; the logarithm uses the total t and
    β at the detector. For constant momentum this equals :func:`highland_theta0_rad`.
    """
    k = np.asarray(inverse_beta_p_squared_mean, dtype=np.float64)
    b = np.asarray(beta_detector, dtype=np.float64)
    t = np.asarray(thickness_x0, dtype=np.float64)
    inside = (t > highland_t_min(b)) & (k > 0.0)
    safe_t = np.where(inside, t, 1.0)
    safe_b = np.where(inside, b, 1.0)
    value = (
        HIGHLAND_SCALE_MEV
        * np.sqrt(np.where(inside, k, 0.0))
        * np.sqrt(safe_t)
        * (1.0 + HIGHLAND_LOG_COEFF * np.log(safe_t / (safe_b * safe_b)))
    )
    result = np.where(inside, value, 0.0)
    return float(result) if np.ndim(result) == 0 else result
