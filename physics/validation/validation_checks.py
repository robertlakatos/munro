"""Reference checks of the emulator's models (T10): model value, reference value, tolerance, verdict.

Every check compares a model function of ``cosmic_emulator`` (or the emulator's range tables) with one
published number of ``physics/reference/``. A check outside its tolerance is a failure unless the
deviation is explained in ``QUESTIONS.md``; then it carries the question id and counts as a recorded
deviation (task card T10, acceptance criterion 1). Tolerances are proposed in QUESTIONS.md Q43:

* a statement written with "≈" and one significant digit: ±25 % (the rounding alone spans more);
* a measured value: its stated uncertainty, widened where the comparison needs a model assumption;
* the footprint statements of Köhli et al. (2015): their stated total uncertainty of 6 %;
* the per-bin momentum spectrum: ±15 % (no accuracy is stated for the flux model; measurements of the
  normalisation differ by 10-15 %, PDG 2022 §30.3.1).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Final

import numpy as np
import numpy.typing as npt
import reference_data
from validation_svg import Band, Series, chart

from cosmic_emulator.models import muon, neutron
from cosmic_emulator.tables import EnergyThresholdTables

FloatArray = npt.NDArray[np.float64]

GEV_PER_MEV: Final = 1.0e-3
KG_M2_PER_G_CM2: Final = 10.0
KG_M2_PER_KM_WE: Final = 1.0e6
KG_M2_PER_M_WE: Final = 1.0e3
M2_PER_CM2: Final = 1.0e-4
S_PER_MIN: Final = 60.0
SEA_LEVEL_HPA: Final = 1013.25
#: Upper energy of the flux integrals, GeV (the flux above it changes the results by < 0.1 %).
FLUX_ENERGY_MAX_GEV: Final = 1.0e5
FLUX_ENERGY_NODES: Final = 8001
#: Zenith grid for the plane rate and the angular fit.
PLANE_THETA_MAX_DEG: Final = 89.0
PLANE_THETA_NODES: Final = 400
ANGULAR_FIT_THETA_DEG: Final = tuple(range(0, 75, 5))
#: Range rows compared (10 MeV, where the PDG rows become dependable, to 1 TeV, the emulator's upper energy).
RANGE_ROWS_MEV: Final = (10.0, 1.0e6)
#: Product domain of the transport: muon energies up to cosmic_ray.muon_energy_max_gev (default 1000 GeV).
PRODUCT_ENERGY_MAX_GEV: Final = 1000.0
#: BESS-TeV zenith acceptance (Haino et al. 2004): cos θ > 0.98 below 20 GV, > 0.90 above.
BESS_COS_LOW_RIGIDITY: Final = 0.98
BESS_COS_HIGH_RIGIDITY: Final = 0.90
BESS_RIGIDITY_SPLIT_GV: Final = 20.0
BESS_AVERAGE_NODES: Final = 21
#: Footprint quadrature (Simpson intervals per branch) and soil of the test scenes (scenes/*/scene.usda).
FOOTPRINT_INTERVALS: Final = 256
SCENE_BULK_DENSITY_G_CM3: Final = 1.4
MODEL_MOISTURE_MIN_M3_M3: Final = 0.02

# Tolerances (QUESTIONS.md Q43).
TOL_ONE_DIGIT: Final = 0.25
TOL_SPECTRUM_BIN: Final = 0.15
TOL_RANGE: Final = 0.03
#: Half a unit in the last printed digit of every row of PDG 2022 Table 30.2.
TABLE_30_2_ROUNDING_KM_WE: Final = 0.005
TOL_TABLE_ROWS: Final = 1.0e-6
TOL_LEAVE_ONE_OUT: Final = 0.01
TOL_FOOTPRINT: Final = 0.06
TOL_D86: Final = 0.10
TOL_FELSENKELLER: Final = 0.25
VERTICAL_BAND: Final = (0.80, 1.05)


class Status(StrEnum):
    """Verdict of a check."""

    PASS = "pass"  # noqa: S105 - a verdict, not a password
    FAIL = "FAIL"
    DEVIATION = "deviation (recorded)"
    NOT_CHECKABLE = "not checkable"
    INFO = "information"


@dataclass(frozen=True)
class Check:
    """One comparison of a model value with a reference value."""

    check_id: str
    title: str
    model: str
    reference: str
    deviation: str
    tolerance: str
    passed: bool | None
    question: str | None = None
    note: str = ""

    @property
    def status(self) -> Status:
        """Pass, fail, a deviation recorded in QUESTIONS.md, or not a pass/fail check."""
        if self.passed is None:
            return Status.NOT_CHECKABLE if self.question else Status.INFO
        if self.passed:
            return Status.PASS
        return Status.DEVIATION if self.question else Status.FAIL


@dataclass(frozen=True)
class Figure:
    """A chart file (relative to the report) and its caption."""

    file: str
    caption: str


@dataclass
class Section:
    """A group of checks against one kind of reference."""

    section_id: str
    title: str
    intro: str
    checks: list[Check] = field(default_factory=list)
    figures: list[Figure] = field(default_factory=list)


def g4(value: float) -> str:
    """Four significant digits."""
    return f"{value:.4g}"


def percent(value: float) -> str:
    """Signed percentage with one decimal."""
    return f"{100.0 * value:+.1f} %"


def relative(model: float, reference: float) -> float:
    """Model / reference − 1."""
    return model / reference - 1.0


def ratio_check(  # noqa: PLR0917 - the arguments are the columns of the report table
    check_id: str,
    title: str,
    model: float,
    reference: float,
    unit: str,
    tolerance: float,
    *,
    question: str | None = None,
    note: str = "",
) -> Check:
    """A check that passes when |model / reference − 1| ≤ tolerance."""
    deviation = relative(model, reference)
    return Check(
        check_id,
        title,
        f"{g4(model)} {unit}".strip(),
        f"{g4(reference)} {unit}".strip(),
        percent(deviation),
        f"±{100.0 * tolerance:g} %",
        abs(deviation) <= tolerance,
        question,
        note,
    )


# --- muon flux helpers -------------------------------------------------------------------------------------
def _energy_grid(energy_lo_gev: float) -> FloatArray:
    return np.exp(np.linspace(math.log(energy_lo_gev), math.log(FLUX_ENERGY_MAX_GEV), FLUX_ENERGY_NODES))


def _mass_gev() -> float:
    return muon.MUON_MASS_MEV * GEV_PER_MEV


def flux_per_momentum(p_gev_c: FloatArray, cos_theta: float) -> FloatArray:
    """dI/dp = dI/dE · dE/dp = dI/dE · p/E (Guan et al. 2015 flux in total energy), m⁻² s⁻¹ sr⁻¹ (GeV/c)⁻¹."""
    energy = np.sqrt(p_gev_c**2 + _mass_gev() ** 2)
    result: FloatArray = np.asarray(muon.flux_m2_s_sr_gev(energy, cos_theta)) * p_gev_c / energy
    return result


def integral_intensity(energy_min_gev: float, cos_theta: float) -> float:
    """∫_{E_min} dI/(dE dΩ) dE in m⁻² s⁻¹ sr⁻¹ (trapezoid rule in ln E)."""
    energy = _energy_grid(max(energy_min_gev, _mass_gev() * (1.0 + 1.0e-9)))
    values = np.asarray(muon.flux_m2_s_sr_gev(energy, cos_theta)) * energy
    return float(np.trapezoid(values, np.log(energy)))


def _mean_energy(cos_theta: FloatArray, angular_weight: FloatArray) -> float:
    energy = _energy_grid(_mass_gev() * (1.0 + 1.0e-9))
    flux = np.asarray(muon.flux_m2_s_sr_gev(energy[np.newaxis, :], cos_theta[:, np.newaxis])) * energy
    number = np.trapezoid(flux, np.log(energy), axis=1) * angular_weight
    energy_sum = np.trapezoid(flux * energy, np.log(energy), axis=1) * angular_weight
    return float(np.sum(energy_sum) / np.sum(number))


# --- V1: range tables ---------------------------------------------------------------------------------------
def check_range(tables: EnergyThresholdTables, figure_dir: Path) -> Section:
    """V1: the emulator's range tables against the PDG rows and PDG 2022 Table 30.2."""
    section = Section(
        "V1",
        "Muon range in water, concrete and standard rock",
        "The emulator interpolates the CSDA range of the PDG muon tables (`docs/physics_models.md` §3.2). V1.1 checks "
        "that the tables reproduce the PDG rows and bounds the interpolation error between rows by leaving each row "
        "out (the error of interpolating over twice the spacing, about four times the real one). V1.2 compares with "
        "the average range in standard rock of PDG 2022 Table 30.2, an independent calculation.",
    )
    series = []
    for material_id in reference_data.RANGE_MATERIALS:
        pdg_rows = reference_data.pdg_table(material_id)
        keep = (pdg_rows.kinetic_energy_mev >= RANGE_ROWS_MEV[0]) & (pdg_rows.kinetic_energy_mev <= RANGE_ROWS_MEV[1])
        energy = pdg_rows.kinetic_energy_mev[keep]
        reference = pdg_rows.csda_range_g_cm2[keep] * KG_M2_PER_G_CM2
        table = tables.table(material_id)
        node_error = float(np.max(np.abs(table.range_at(energy) / reference - 1.0)))
        log_e, log_r = np.log(energy), np.log(reference)
        predicted = log_r[:-2] + (log_r[2:] - log_r[:-2]) * (log_e[1:-1] - log_e[:-2]) / (log_e[2:] - log_e[:-2])
        leave_one_out = np.abs(np.exp(predicted - log_r[1:-1]) - 1.0)
        worst = int(np.argmax(leave_one_out))
        section.checks.append(
            Check(
                f"V1.1 {material_id}",
                f"{material_id}: table at the {len(energy)} PDG rows 10 MeV–1 TeV; leave-one-out interpolation",
                f"row error {node_error:.1e}; leave-one-out max {g4(100.0 * float(leave_one_out[worst]))} % "
                f"at T = {g4(float(energy[1:-1][worst]))} MeV",
                f"PDG 2024 `{pdg_rows.file_name}`",
                f"{g4(100.0 * float(leave_one_out[worst]))} %",
                f"rows ≤ {TOL_TABLE_ROWS:g}; leave-one-out ≤ {100.0 * TOL_LEAVE_ONE_OUT:g} %",
                node_error <= TOL_TABLE_ROWS and float(leave_one_out[worst]) <= TOL_LEAVE_ONE_OUT,
            )
        )
        series.append(Series(material_id, list(energy[1:-1]), list(100.0 * leave_one_out)))
    rock = tables.table("standard_rock")
    pdg_values = reference_data.values("pdg_2022_cosmic_rays")["standard_rock_range"]
    for row in pdg_values["rows"]:
        energy_gev = float(row["energy_gev"])
        kinetic_mev = energy_gev / GEV_PER_MEV - muon.MUON_MASS_MEV
        model = float(rock.range_at(np.array([kinetic_mev]))[0]) / KG_M2_PER_KM_WE
        stated = float(row["range_km_we"])
        deviation = model - stated
        allowed = TOL_RANGE * stated + TABLE_30_2_ROUNDING_KM_WE
        outside_domain = energy_gev > PRODUCT_ENERGY_MAX_GEV
        section.checks.append(
            Check(
                f"V1.2 {g4(energy_gev)} GeV",
                f"standard rock, average range at E = {g4(energy_gev)} GeV",
                f"{g4(model)} km w.e.",
                f"{g4(stated)} km w.e.",
                percent(relative(model, stated)),
                f"±({100.0 * TOL_RANGE:g} % + {TABLE_30_2_ROUNDING_KM_WE:g}) km w.e.",
                abs(deviation) <= allowed,
                "Q44" if outside_domain else None,
                "above the product's energy range (1 TeV); CSDA range vs average range with energy-loss fluctuations"
                if outside_domain
                else "",
            )
        )
    chart(
        figure_dir / "v1_range_leave_one_out.svg",
        title="V1.1 Range interpolation: leave-one-out error",
        x_label="kinetic energy T (MeV)",
        y_label="|relative error| (%)",
        series=series,
        log_x=True,
    )
    section.figures.append(
        Figure(
            "figures/v1_range_leave_one_out.svg",
            "Relative error of log-log interpolation when each PDG row is left out (upper bound of the real error).",
        )
    )
    return section


# --- V2: BESS-TeV spectrum ------------------------------------------------------------------------------------
@dataclass(frozen=True)
class SpectrumBin:
    """μ⁺ + μ⁻ flux of one BESS-TeV momentum bin and the model average over the same bin and zenith range."""

    p_lo: float
    p_hi: float
    p_mean: float
    data: float
    error: float
    model: float


def bess_bins() -> list[SpectrumBin]:
    """Sum the two charges per bin (statistical errors in quadrature, systematic errors linearly)."""
    grouped: dict[tuple[float, float], list[reference_data.BessRow]] = {}
    for row in reference_data.bess_rows():
        grouped.setdefault((row.p_lo_gev_c, row.p_hi_gev_c), []).append(row)
    result = []
    for (p_lo, p_hi), rows in sorted(grouped.items()):
        data = sum(row.flux_m2_sr_s_gev_c for row in rows)
        stat = math.sqrt(sum(row.stat_m2_sr_s_gev_c**2 for row in rows))
        sys_ = sum(row.sys_m2_sr_s_gev_c for row in rows)
        cos_min = BESS_COS_LOW_RIGIDITY if p_hi <= BESS_RIGIDITY_SPLIT_GV else BESS_COS_HIGH_RIGIDITY
        momenta = np.geomspace(p_lo, p_hi, BESS_AVERAGE_NODES)
        model = float(
            np.mean(
                [
                    np.trapezoid(flux_per_momentum(momenta, float(c)), momenta) / (p_hi - p_lo)
                    for c in np.linspace(cos_min, 1.0, BESS_AVERAGE_NODES)
                ]
            )
        )
        p_mean = float(np.mean([row.p_gev_c for row in rows]))
        result.append(SpectrumBin(p_lo, p_hi, p_mean, data, math.hypot(stat, sys_), model))
    return result


def check_spectrum(figure_dir: Path) -> Section:
    """V2: the sea-level momentum spectrum against BESS-TeV."""
    section = Section(
        "V2",
        "Sea-level muon momentum spectrum (BESS-TeV 2002)",
        "The flux model (Guan et al. 2015, `docs/physics_models.md` §2.1) is converted to momentum, "
        "dI/dp = dI/dE · p/E, and averaged over each momentum bin and over the zenith acceptance of the "
        "measurement (cos θ > 0.98 below 20 GV, > 0.90 above). The data are μ⁺ + μ⁻ with statistical and "
        "systematic errors combined. BESS-TeV measured at Tsukuba (30 m a.s.l., cut-off rigidity 11.4 GV); the "
        "model does not depend on the site's cut-off (Q20).",
    )
    bins = bess_bins()
    ratios = [b.model / b.data - 1.0 for b in bins]
    worst = int(np.argmax(np.abs(ratios)))
    within_error = sum(abs(b.model - b.data) <= b.error for b in bins)
    chi2 = sum(((b.model - b.data) / b.error) ** 2 for b in bins)
    section.checks.append(
        Check(
            "V2.1",
            f"model / data per momentum bin, {len(bins)} bins 0.58–404 GeV/c",
            f"{percent(min(ratios))} … {percent(max(ratios))}",
            "Haino et al. 2004, Table 3",
            f"worst {percent(ratios[worst])} at {g4(bins[worst].p_mean)} GeV/c",
            f"±{100.0 * TOL_SPECTRUM_BIN:g} % per bin",
            max(abs(r) for r in ratios) <= TOL_SPECTRUM_BIN,
            "Q44",
            "the model lies 10–15 % above the data at 20–60 GeV/c (shape, not noise: see V2.2 and the ratio figure)",
        )
    )
    section.checks.append(
        Check(
            "V2.2",
            "agreement within the measurement error",
            f"{within_error} of {len(bins)} bins within 1σ; χ² = {g4(chi2)} for {len(bins)} bins",
            "Haino et al. 2004, Table 3",
            "",
            "",
            None,
            note="the model is not a fit to these data; the deviations are systematic (shape), see the figure",
        )
    )
    momenta = [b.p_mean for b in bins]
    chart(
        figure_dir / "v2_spectrum.svg",
        title="V2 Sea-level muon spectrum, μ⁺ + μ⁻",
        x_label="momentum p (GeV/c)",
        y_label="p² · dI/dp (GeV/c · m⁻² s⁻¹ sr⁻¹)",
        series=[
            Series("model (Guan et al. 2015)", momenta, [b.model * b.p_mean**2 for b in bins]),
            Series(
                "BESS-TeV (Haino et al. 2004)",
                momenta,
                [b.data * b.p_mean**2 for b in bins],
                [b.error * b.p_mean**2 for b in bins],
                markers=True,
            ),
        ],
        log_x=True,
        log_y=True,
    )
    chart(
        figure_dir / "v2_ratio.svg",
        title="V2 Model / BESS-TeV per momentum bin",
        x_label="momentum p (GeV/c)",
        y_label="model / data",
        series=[
            Series(
                "model / data (data error)",
                momenta,
                [b.model / b.data for b in bins],
                [b.model * b.error / b.data**2 for b in bins],
                markers=True,
            )
        ],
        log_x=True,
        band=Band(1.0 - TOL_SPECTRUM_BIN, 1.0 + TOL_SPECTRUM_BIN, f"tolerance ±{100.0 * TOL_SPECTRUM_BIN:g} %"),
        reference_line=1.0,
    )
    section.figures += [
        Figure("figures/v2_spectrum.svg", "Momentum spectrum weighted by p²: model line, BESS-TeV points with errors."),
        Figure("figures/v2_ratio.svg", "Ratio model / data per bin; the grey band is the tolerance."),
    ]
    return section


# --- V3: surface figures ---------------------------------------------------------------------------------------
def angular_exponent() -> tuple[float, list[float], list[float]]:
    """N of I(θ) ∝ cosⁿθ fitted to the integral intensity (all muons) at 0–70°; with the curve for the figure."""
    thetas = np.radians(np.array(ANGULAR_FIT_THETA_DEG, dtype=np.float64))
    intensity = np.array([integral_intensity(0.0, math.cos(float(t))) for t in thetas])
    n = float(np.polyfit(np.log(np.cos(thetas)), np.log(intensity / intensity[0]), 1)[0])
    return n, [float(t) for t in ANGULAR_FIT_THETA_DEG], list(intensity / intensity[0])


def check_surface(figure_dir: Path) -> Section:
    """V3: PDG 2022 surface statements and the Felsenkeller surface exponent."""
    pdg_values = reference_data.values("pdg_2022_cosmic_rays")["surface_muons"]
    felsenkeller = reference_data.values("felsenkeller_2019")
    section = Section(
        "V3",
        "Surface muon intensity, mean energy and angular distribution",
        "Integral quantities of the flux model at sea level against the PDG 2022 review (§30.3.1) and the surface "
        'measurement of Ludwig et al. (2019). Statements written with "≈" and one digit get ±25 %.',
    )
    vertical = float(
        np.trapezoid(
            flux_per_momentum(np.geomspace(1.0, FLUX_ENERGY_MAX_GEV, FLUX_ENERGY_NODES), 1.0)
            * np.geomspace(1.0, FLUX_ENERGY_MAX_GEV, FLUX_ENERGY_NODES),
            np.log(np.geomspace(1.0, FLUX_ENERGY_MAX_GEV, FLUX_ENERGY_NODES)),
        )
    )
    stated = float(pdg_values["vertical_integral_above_1_gev_c_m2_s_sr"])
    low, high = VERTICAL_BAND[0] * stated, VERTICAL_BAND[1] * stated
    section.checks.append(
        Check(
            "V3.1",
            "vertical integral intensity above 1 GeV/c",
            f"{g4(vertical)} m⁻² s⁻¹ sr⁻¹",
            f"≈ {g4(stated)} m⁻² s⁻¹ sr⁻¹, recent measurements 10–15 % lower",
            percent(relative(vertical, stated)),
            f"{g4(low)}–{g4(high)} (stated −20 %/+5 %)",
            low <= vertical <= high,
        )
    )
    thetas = np.linspace(0.0, math.radians(PLANE_THETA_MAX_DEG), PLANE_THETA_NODES)
    plane_rate = muon.plane_rate_m2_s(
        math.radians(PLANE_THETA_MAX_DEG), _mass_gev() * (1.0 + 1.0e-9), FLUX_ENERGY_MAX_GEV, 1024, 4096
    )
    horizontal = float(pdg_values["horizontal_detector_rate_cm2_min"]) / M2_PER_CM2 / S_PER_MIN
    section.checks.append(
        ratio_check(
            "V3.2",
            "rate through a horizontal plane (all muons, θ < 89°)",
            plane_rate,
            horizontal,
            "m⁻² s⁻¹",
            TOL_ONE_DIGIT,
            note="the statement, ≈ 1 cm⁻² min⁻¹, is converted to m⁻² s⁻¹",
        )
    )
    mean_vertical = _mean_energy(np.array([1.0]), np.array([1.0]))
    mean_plane = _mean_energy(np.cos(thetas), np.cos(thetas) * np.sin(thetas))
    mean_stated = float(pdg_values["mean_energy_gev"])
    section.checks.append(
        ratio_check("V3.3a", "mean energy of vertical muons", mean_vertical, mean_stated, "GeV", TOL_ONE_DIGIT)
    )
    section.checks.append(
        ratio_check(
            "V3.3b",
            "mean energy of muons crossing a horizontal plane",
            mean_plane,
            mean_stated,
            "GeV",
            TOL_ONE_DIGIT,
            question="Q44",
            note="the statement does not say how the mean is weighted; inclined muons are harder",
        )
    )
    n, theta_deg, curve = angular_exponent()
    n_surface = float(felsenkeller["angular_exponent_surface"])
    n_unc = float(felsenkeller["angular_exponent_surface_unc"])
    section.checks.append(
        Check(
            "V3.4",
            "exponent n of I(θ) ∝ cosⁿθ (integral intensity, 0–70°)",
            g4(n),
            f"{g4(n_surface)} ± {g4(n_unc)} (Ludwig et al. 2019, surface)",
            f"{n - n_surface:+.3f}",
            f"±2σ = ±{g4(2.0 * n_unc)}",
            abs(n - n_surface) <= 2.0 * n_unc,
        )
    )
    section.checks.append(
        ratio_check(
            "V3.5",
            'exponent n against "∝ cos²θ"',
            n,
            float(pdg_values["angular_exponent"]),
            "",
            TOL_ONE_DIGIT,
        )
    )
    cosines = [math.cos(math.radians(t)) for t in theta_deg]
    chart(
        figure_dir / "v3_angular.svg",
        title="V3 Angular distribution of the integral intensity",
        x_label="zenith angle θ (degrees)",
        y_label="I(θ) / I(0)",
        series=[
            Series("model", theta_deg, curve),
            Series(f"cos^{g4(n_surface)} θ (Felsenkeller surface)", theta_deg, [c**n_surface for c in cosines]),
            Series("cos² θ (PDG 2022)", theta_deg, [c**2 for c in cosines]),
        ],
    )
    section.figures.append(
        Figure("figures/v3_angular.svg", "Integral intensity against zenith angle, normalised at θ = 0.")
    )
    return section


# --- V4: Felsenkeller ---------------------------------------------------------------------------------------------
def check_underground(tables: EnergyThresholdTables) -> Section:
    """V4: vertical intensity under 138 m w.e. (Felsenkeller tunnel IV, position 5)."""
    felsenkeller = reference_data.values("felsenkeller_2019")
    depth_kg_m2 = float(felsenkeller["tunnel_iv_effective_vertical_overburden_m_we"]) * KG_M2_PER_M_WE
    rock = tables.table("standard_rock")
    kinetic_min_mev = float(rock.energy_at(np.array([depth_kg_m2]))[0])
    energy_min_gev = (kinetic_min_mev + muon.MUON_MASS_MEV) * GEV_PER_MEV
    model = integral_intensity(energy_min_gev, 1.0)
    position = felsenkeller["position_5"]
    relation = felsenkeller["range_energy_relation_used_by_the_authors"]
    depth_m_we = depth_kg_m2 / KG_M2_PER_M_WE
    authors_energy_gev = (
        relation["a_gev_per_m_we"] / relation["b_per_m_we"] * math.expm1(relation["b_per_m_we"] * depth_m_we)
    )
    section = Section(
        "V4",
        "Muography sanity check: vertical intensity under 138 m w.e. (Felsenkeller)",
        "Flux model × range table: the vertical intensity of muons with enough energy to cross the effective vertical "
        "overburden of Felsenkeller tunnel IV, taken as standard rock, against the measured maximum (vertical) "
        "intensity at position 5. The overburden in m w.e. is the authors' effective value, derived with their "
        "own range-energy relation and flux; the rock is not standard rock. The tolerance of this sanity check "
        "is therefore ±25 %.",
    )
    section.checks.append(
        ratio_check(
            "V4.1",
            "vertical intensity under 1.38·10⁵ kg/m² of standard rock",
            model,
            float(position["maximum_intensity_m2_s_sr"]),
            "m⁻² s⁻¹ sr⁻¹",
            TOL_FELSENKELLER,
            question="Q44",
            note=f"measured 1.73 ± 0.02 (stat.); E_min = {g4(energy_min_gev)} GeV from the CSDA range table",
        )
    )
    section.checks.append(
        Check(
            "V4.2",
            "energy needed to cross 138 m w.e.",
            f"{g4(energy_min_gev)} GeV (CSDA, standard rock)",
            f"{g4(authors_energy_gev)} GeV (authors' a, b)",
            percent(relative(energy_min_gev, authors_energy_gev)),
            "",
            None,
            note="shows that the range relation does not explain the intensity difference of V4.1",
        )
    )
    return section


# --- V5: footprint ------------------------------------------------------------------------------------------------
def _r86(humidity: float, moisture: float, pressure_hpa: float = SEA_LEVEL_HPA, vegetation_m: float = 0.0) -> float:
    return neutron.footprint_radius_m(
        humidity, max(moisture, MODEL_MOISTURE_MIN_M3_M3), pressure_hpa, vegetation_m, FOOTPRINT_INTERVALS
    )


def _d86(moisture: float, distance_m: float) -> float:
    scaled = neutron.scaled_distance_m(distance_m, moisture, SEA_LEVEL_HPA, 0.0)
    return float(neutron.d86_cm(SCENE_BULK_DENSITY_G_CM3, scaled, moisture))


def check_footprint(figure_dir: Path) -> Section:
    """V5: neutron footprint radius R86 and penetration depth D86 against Köhli et al. (2015)."""
    koehli = reference_data.values("koehli_2015_footprint")
    section = Section(
        "V5",
        "Neutron footprint radius and penetration depth (Köhli et al. 2015)",
        "The footprint model is Schrön et al. (2017), a revision of the functions of Köhli et al. (2015) "
        "(`docs/physics_models.md` §4.3); its domain is h 0–25 g/m³ and θ 0.02–0.50. The references are statements "
        "of URANOS simulations, so these checks test consistency with the published results, not agreement with "
        'measurements. Tolerance: the stated total uncertainty of R86, 6 %; ±25 % for "≈ 20 %" effects; ±10 % for '
        "D86, whose bulk density is not stated (the test scenes' 1.4 g/cm³ is used).",
    )
    r86 = {entry["id"]: entry for entry in koehli["r86"]}
    dry = r86["dry_bare"]
    section.checks.append(
        ratio_check(
            "V5.1",
            "R86, bare and purely dry soil, sea level",
            _r86(dry["humidity_g_m3"], dry["soil_moisture_m3_m3"]),
            dry["r86_m"],
            "m",
            TOL_FOOTPRINT,
            question="Q44",
            note="θ = 0 lies below the model's domain; evaluated at its edge θ = 0.02, h = 0",
        )
    )
    fig9 = r86["fig9"]
    section.checks.append(
        ratio_check(
            "V5.2",
            "R86 at h = 5 g/m³, θ = 0.05",
            _r86(fig9["humidity_g_m3"], fig9["soil_moisture_m3_m3"]),
            fig9["r86_m"],
            "m",
            TOL_FOOTPRINT,
        )
    )
    transect = r86["transect_range"]
    wet, dry_end = transect["soil_moisture_m3_m3_range"][1], transect["soil_moisture_m3_m3_range"][0]
    model_range = (_r86(transect["humidity_g_m3"], wet), _r86(transect["humidity_g_m3"], dry_end))
    stated_range = transect["r86_m_range"]
    deviations = [relative(model_range[k], stated_range[k]) for k in range(2)]
    section.checks.append(
        Check(
            "V5.3",
            "R86 at h = 10 g/m³ over θ = 0.01–0.30",
            f"{g4(model_range[0])}–{g4(model_range[1])} m",
            f"{g4(stated_range[0])}–{g4(stated_range[1])} m",
            f"{percent(deviations[0])} (wet), {percent(deviations[1])} (dry)",
            f"±{100.0 * TOL_FOOTPRINT:g} %",
            max(abs(d) for d in deviations) <= TOL_FOOTPRINT,
            "Q44",
            "coastal-transect simulation (Sect. 4.6); θ = 0.01 evaluated at the model's edge 0.02",
        )
    )
    humidity = koehli["humidity_sensitivity"]
    slope = (_r86(4.0, 0.10) - _r86(14.0, 0.10)) / 10.0
    slope_range = [humidity["decrease_m"] / h for h in reversed(humidity["per_humidity_change_g_m3"])]
    section.checks.append(
        Check(
            "V5.4",
            "decrease of R86 per g/m³ of humidity (θ = 0.10, h 4–14 g/m³)",
            f"{g4(slope)} m per g/m³",
            f"{g4(slope_range[0])}–{g4(slope_range[1])} m per g/m³ (10 m per 4–6 g/m³)",
            "",
            "within the stated range",
            slope_range[0] <= slope <= slope_range[1],
        )
    )
    pressure = koehli["pressure_effect"]
    increase = _r86(10.0, 0.10, pressure["pressure_hpa"]) / _r86(10.0, 0.10) - 1.0
    section.checks.append(
        ratio_check(
            "V5.5",
            "R86 increase at 800 hPa against sea level (h = 10, θ = 0.10)",
            increase,
            pressure["r86_increase_fraction"],
            "",
            TOL_ONE_DIGIT,
        )
    )
    vegetation = koehli["vegetation_effect"]
    reduction = 1.0 - _r86(5.0, 0.02, SEA_LEVEL_HPA, vegetation["vegetation_height_m"]) / _r86(5.0, 0.02)
    section.checks.append(
        ratio_check(
            "V5.6",
            "R86 reduction for 2 m crops in dry soil (h = 5, θ = 0.02)",
            reduction,
            vegetation["r86_reduction_fraction"],
            "",
            TOL_ONE_DIGIT,
        )
    )
    d86 = {entry["id"]: entry for entry in koehli["d86"]}
    for check_id, key, title in (
        ("V5.7", "dry_below_sensor", "D86 below the sensor, θ = 0.01"),
        ("V5.8", "dry_300m", "D86 at 300 m, θ = 0.01"),
    ):
        entry = d86[key]
        section.checks.append(
            ratio_check(
                check_id,
                title,
                _d86(entry["soil_moisture_m3_m3"], entry["distance_m"]),
                entry["d86_cm"],
                "cm",
                TOL_D86,
            )
        )
    wet_range = (_d86(0.50, 0.0), _d86(0.30, 0.0))
    stated_wet = d86["wet_below_sensor"]["d86_cm"]
    section.checks.append(
        Check(
            "V5.9",
            "D86 below the sensor for wet soil (θ = 0.30–0.50)",
            f"{g4(wet_range[0])}–{g4(wet_range[1])} cm",
            f"{g4(stated_wet)} cm (moisture not stated)",
            "",
            "reference inside the model range",
            wet_range[0] <= stated_wet <= wet_range[1],
        )
    )
    moisture = list(np.linspace(MODEL_MOISTURE_MIN_M3_M3, 0.5, 25))
    chart(
        figure_dir / "v5_footprint.svg",
        title="V5 Footprint radius R86 at sea level, bare soil",
        x_label="soil moisture θ (m³/m³)",
        y_label="R86 (m)",
        series=[
            Series("model, h = 5 g/m³", moisture, [_r86(5.0, float(t)) for t in moisture]),
            Series("model, h = 10 g/m³", moisture, [_r86(10.0, float(t)) for t in moisture]),
            Series(
                "Köhli et al. 2015 (h = 0 / 5 / 10 / 10)",
                [MODEL_MOISTURE_MIN_M3_M3, 0.05, 0.02, 0.30],
                [240.0, 210.0, 220.0, 168.0],
                [240.0 * TOL_FOOTPRINT, 210.0 * TOL_FOOTPRINT, 220.0 * TOL_FOOTPRINT, 168.0 * TOL_FOOTPRINT],
                markers=True,
            ),
        ],
    )
    section.figures.append(
        Figure(
            "figures/v5_footprint.svg",
            "R86 of the model against moisture; points are the Köhli et al. statements with their 6 % uncertainty "
            "(the dry points are drawn at the model's lowest moisture, 0.02).",
        )
    )
    return section


# --- V6: calibration -----------------------------------------------------------------------------------------------
def check_calibration() -> Section:
    """V6: the CRNS calibration function cannot be validated with open data."""
    zreda = reference_data.values("zreda_2012_cosmos")["san_pedro_validation"]
    section = Section(
        "V6",
        "Neutron calibration function (Zreda et al. 2012)",
        "The calibration θ(N/N₀) (Desilets et al. 2010) is verified against the published constants by the Lean "
        "vectors of T05. A validation against field data needs pairs of measured soil moisture and neutron counts; "
        "the open papers give only summaries.",
    )
    section.checks.append(
        Check(
            "V6.1",
            "neutron-derived against sampled soil moisture",
            "—",
            f"mean absolute difference {zreda['mean_absolute_difference_m3_m3']} m³/m³ over "
            f"{zreda['soil_sample_sets']} sample sets (San Pedro)",
            "",
            "",
            None,
            "Q45",
            "the nine pairs are published only in a figure; no open pointwise calibration data were found",
        )
    )
    return section


def run_all(tables: EnergyThresholdTables, figure_dir: Path) -> list[Section]:
    """Run every reference check; figures are written into ``figure_dir``."""
    return [
        check_range(tables, figure_dir),
        check_spectrum(figure_dir),
        check_surface(figure_dir),
        check_underground(tables),
        check_footprint(figure_dir),
        check_calibration(),
    ]
