"""The models reproduce every Lean physics vector within its stated tolerance (CLAUDE.md section 7)."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from typing import Any

import numpy as np
import pytest

from cosmic_emulator import shielding
from cosmic_emulator.models import muon, neutron

Loader = Callable[[str], Any]

#: Quadrature settings of the Lean generator (formal/MunroFormal/Phys/Vectors.lean).
INTENSITY_INTERVALS = 4096
PLANE_THETA_INTERVALS = 1024
PLANE_ENERGY_INTERVALS = 4096
FOOTPRINT_INTERVALS = 4000


def close(actual: float | None, expected: float | None, tolerance: dict[str, float]) -> bool:
    """Match rule of the vector files: |actual − expected| ≤ max(absolute, relative·|expected|)."""
    if expected is None or actual is None:
        return expected is None and (actual is None or not math.isfinite(actual))
    return abs(actual - expected) <= max(tolerance["absolute"], tolerance["relative"] * abs(expected))


def groups(document: dict[str, Any]) -> Iterator[tuple[str, dict[str, float], list[dict[str, Any]]]]:
    for group in document["groups"]:
        yield group["name"], group["tolerance"], group["cases"]


def check(name: str, tolerance: dict[str, float], case: dict[str, Any], key: str, actual: float | None) -> None:
    assert close(actual, case[key], tolerance), f"{name}: {key} = {actual}, expected {case[key]} ({case})"


def test_muon_flux(load_vector: Loader) -> None:
    for name, tolerance, cases in groups(load_vector("physics_muon_flux.json")):
        for case in cases:
            if name == "cos_theta_star":
                check(name, tolerance, case, "cos_theta_star", muon.cos_theta_star(case["cos_theta"]))
            elif name == "flux":
                actual = float(muon.flux_m2_s_sr_gev(case["energy_gev"], case["cos_theta"]))
                check(name, tolerance, case, "flux_m2_s_sr_gev", actual)
            elif name == "positive_fraction":
                assert case["charge_ratio"] == muon.CHARGE_RATIO
                check(name, tolerance, case, "positive_fraction", muon.positive_fraction())
            elif name == "intensity":
                actual = muon.intensity_m2_s_sr(
                    case["cos_theta"], case["energy_min_gev"], case["energy_max_gev"], INTENSITY_INTERVALS
                )
                check(name, tolerance, case, "intensity_m2_s_sr", actual)
            else:
                assert name == "plane_rate"
                actual = muon.plane_rate_m2_s(
                    case["theta_max_rad"],
                    case["energy_min_gev"],
                    case["energy_max_gev"],
                    PLANE_THETA_INTERVALS,
                    PLANE_ENERGY_INTERVALS,
                )
                check(name, tolerance, case, "rate_m2_s", actual)


def test_zenith_sampler(load_vector: Loader) -> None:
    for name, tolerance, cases in groups(load_vector("physics_zenith_sampler.json")):
        for case in cases:
            n, theta_max = case["n"], case["theta_max_rad"]
            if name == "cdf_pdf":
                check(name, tolerance, case, "cdf", float(muon.zenith_cdf(n, theta_max, case["theta_rad"])))
                check(name, tolerance, case, "pdf", float(muon.zenith_pdf(n, theta_max, case["theta_rad"])))
            else:
                assert name == "inverse_cdf"
                check(name, tolerance, case, "theta_rad", float(muon.zenith_inverse_cdf(n, theta_max, case["u"])))


def test_muon_energy_loss(load_vector: Loader) -> None:
    document = load_vector("physics_muon_energy_loss.json")
    tables = {
        table["material"]: (np.array(table["kinetic_energy_mev"]), np.array(table["csda_range_g_cm2"]))
        for table in document["tables"]
    }
    for name, tolerance, cases in groups(document):
        for case in cases:
            if name == "energy_after_opacity":
                actual = muon.energy_after_opacity(
                    case["a_gev_m2_kg"], case["b_m2_kg"], case["energy0_gev"], case["opacity_kg_m2"]
                )
                check(name, tolerance, case, "energy_gev", actual)
            elif name == "energy_min":
                actual = muon.energy_min_closed(case["a_gev_m2_kg"], case["b_m2_kg"], case["opacity_kg_m2"])
                check(name, tolerance, case, "energy_min_gev", actual)
            elif name == "range":
                actual = muon.range_closed(case["a_gev_m2_kg"], case["b_m2_kg"], case["energy0_gev"])
                check(name, tolerance, case, "range_kg_m2", actual)
            elif name == "table_range":
                energy, csda = tables[case["material"]]
                actual = muon.log_log_interp(energy, csda, np.array([case["kinetic_energy_mev"]]))[0]
                check(name, tolerance, case, "csda_range_g_cm2", float(actual))
            else:
                assert name == "table_energy_min"
                energy, csda = tables[case["material"]]
                actual = muon.log_log_interp(csda, energy, np.array([case["csda_range_g_cm2"]]))[0]
                check(name, tolerance, case, "kinetic_energy_mev", float(actual))


def test_highland(load_vector: Loader) -> None:
    document = load_vector("physics_highland.json")
    assert document["muon_mass_mev"] == muon.MUON_MASS_MEV
    for name, tolerance, cases in groups(document):
        for case in cases:
            p, beta = muon.momentum_beta(case["kinetic_energy_mev"])
            check(name, tolerance, case, "momentum_mev", float(p))
            check(name, tolerance, case, "beta", float(beta))
            if name == "theta0":
                actual = muon.highland_theta0_rad(case["momentum_mev"], case["beta"], case["thickness_x0"])
                check(name, tolerance, case, "theta0_rad", float(actual))
                varying = muon.highland_theta0_varying_rad(
                    1.0 / (case["beta"] * case["momentum_mev"]) ** 2, case["beta"], case["thickness_x0"]
                )
                check(name, tolerance, case, "theta0_rad", float(varying))


def test_neutron_calibration(load_vector: Loader) -> None:
    document = load_vector("physics_neutron_calibration.json")
    constants = document["constants"]
    assert (constants["a0"], constants["a1"], constants["a2"]) == (
        neutron.CALIBRATION_A0,
        neutron.CALIBRATION_A1,
        neutron.CALIBRATION_A2,
    )
    for name, tolerance, cases in groups(document):
        for case in cases:
            theta_g = float(
                neutron.gravimetric_kg_kg(
                    case["soil_moisture_m3_m3"], case["bulk_density_kg_m3"], case["lattice_water_kg_kg"]
                )
            )
            check(name, tolerance, case, "water_equivalent_kg_kg", theta_g)
            check(name, tolerance, case, "relative_rate", float(neutron.relative_rate(theta_g)))
            back = float(neutron.water_equivalent_kg_kg(case["relative_rate"]))
            check(name, tolerance, case, "water_equivalent_from_rate_kg_kg", back)


def test_neutron_corrections(load_vector: Loader) -> None:
    document = load_vector("physics_neutron_corrections.json")
    for name, tolerance, cases in groups(document):
        for case in cases:
            if name == "pressure":
                assert case["attenuation_length_pa"] == pytest.approx(neutron.ATTENUATION_LENGTH_PA, rel=1e-15)
                actual = neutron.pressure_factor(
                    case["reference_pressure_pa"], case["attenuation_length_pa"], case["pressure_pa"]
                )
            elif name == "vapour":
                actual = neutron.vapour_factor(
                    case["coefficient_m3_g"], case["reference_humidity_g_m3"], case["absolute_humidity_g_m3"]
                )
            elif name == "intensity":
                actual = neutron.intensity_factor(neutron.REFERENCE_INTENSITY, case["intensity_scale"])
            else:
                assert name == "combined"
                actual = neutron.combined_factor(
                    101325.0, case["pressure_pa"], case["absolute_humidity_g_m3"], case["intensity_scale"]
                )
            check(name, tolerance, case, "factor", actual)


def test_neutron_footprint(load_vector: Loader) -> None:
    for name, tolerance, cases in groups(load_vector("physics_neutron_footprint.json")):
        for case in cases:
            if name == "w_r":
                actual = neutron.radial_weight(
                    case["r_m"],
                    case["humidity_g_m3"],
                    case["soil_moisture_m3_m3"],
                    case["pressure_hpa"],
                    case["vegetation_height_m"],
                )
                check(name, tolerance, case, "w_r", float(actual))
            elif name == "scaled_distance":
                actual = neutron.scaled_distance_m(
                    case["r_m"], case["soil_moisture_m3_m3"], case["pressure_hpa"], case["vegetation_height_m"]
                )
                check(name, tolerance, case, "scaled_distance_m", float(actual))
            elif name == "d86":
                actual = neutron.d86_cm(
                    case["bulk_density_g_cm3"], case["scaled_distance_m"], case["soil_moisture_m3_m3"]
                )
                check(name, tolerance, case, "d86_cm", float(actual))
            else:
                assert name == "footprint"
                args = (
                    case["humidity_g_m3"],
                    case["soil_moisture_m3_m3"],
                    case["pressure_hpa"],
                    case["vegetation_height_m"],
                )
                total = neutron.cumulative_weight(neutron.R_MAX_M, *args, intervals=FOOTPRINT_INTERVALS)
                check(name, tolerance, case, "integral_0_600", total)
                check(name, tolerance, case, "r86_m", neutron.footprint_radius_m(*args, FOOTPRINT_INTERVALS))


def test_neutron_shielding(load_vector: Loader) -> None:
    document = load_vector("physics_neutron_shielding.json")
    constants = document["constants"]
    assert constants["exponent"] == shielding.ELEVATION_EXPONENT
    assert constants["attenuation_length_kg_m2"] == shielding.ATTENUATION_LENGTH_KG_M2
    for name, tolerance, cases in groups(document):
        for case in cases:
            if name == "elevation_cdf":
                actual = float(shielding.elevation_cdf(case["elevation_rad"], case["exponent"]))
                check(name, tolerance, case, "cdf", actual)
            elif name == "elevation_inverse_cdf":
                actual = float(shielding.elevation_inverse_cdf(case["share"], case["exponent"]))
                check(name, tolerance, case, "elevation_rad", actual)
            elif name == "cell_elevation":
                cells = shielding.directions(case["cells"], 1, case["exponent"])
                elevation = float(np.arcsin(cells[case["cell"], 2]))
                check(name, tolerance, case, "elevation_rad", elevation)
            elif name == "factor":
                thickness = np.array(case["mass_thickness_kg_m2"])
                actual = float(shielding.shielding_factor(thickness, case["attenuation_length_kg_m2"]))
                check(name, tolerance, case, "factor", actual)
            else:
                actual = shielding.footprint_mean(np.array(case["weights"]), np.array(case["factors"]))
                check(name, tolerance, case, "mean", actual)
