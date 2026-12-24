"""Properties of the models beyond the vectors (mirrors of the Lean theorems, plus edge cases)."""

from __future__ import annotations

import math

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from cosmic_emulator.models import muon, neutron
from cosmic_emulator.models.quadrature import bisect, even_intervals, simpson, simpson_nodes

unit = st.floats(min_value=0.0, max_value=1.0)
theta_max = st.floats(min_value=0.05, max_value=math.pi / 2)
exponent = st.integers(min_value=0, max_value=6)


def test_simpson_is_exact_for_cubics() -> None:
    assert simpson(lambda x: x**3 - 2 * x, 0.0, 2.0, 3) == pytest.approx(0.0, abs=1e-14)
    assert even_intervals(0) == 2
    assert even_intervals(5) == 6
    nodes, weights = simpson_nodes(0.0, 1.0, 4)
    assert len(nodes) == 5
    assert weights.sum() == pytest.approx(1.0)


def test_bisect_finds_the_root() -> None:
    assert bisect(lambda x: x * x - 2.0, 0.0, 2.0, 60) == pytest.approx(math.sqrt(2.0))


@given(exponent, theta_max, unit)
def test_zenith_inverse_cdf_inverts_the_cdf(n: int, theta_m: float, u: float) -> None:
    theta = muon.zenith_inverse_cdf(n, theta_m, u)
    assert 0.0 <= theta <= theta_m + 1e-12
    assert muon.zenith_cdf(n, theta_m, theta) == pytest.approx(u, abs=1e-9)


def test_zenith_pdf_integrates_to_one() -> None:
    assert simpson(lambda t: np.asarray(muon.zenith_pdf(3, 1.2, t)), 0.0, 1.2, 2000) == pytest.approx(1.0, rel=1e-10)


@given(st.floats(min_value=0.2, max_value=1e3), st.floats(min_value=0.05, max_value=1.0))
def test_flux_is_positive_and_falls_with_energy_above_the_peak(energy: float, cos_theta: float) -> None:
    assert float(muon.flux_m2_s_sr_gev(energy, cos_theta)) > 0.0
    if energy > 10.0:
        assert float(muon.flux_m2_s_sr_gev(energy * 1.1, cos_theta)) < float(muon.flux_m2_s_sr_gev(energy, cos_theta))


def test_cos_theta_star_is_one_at_vertical() -> None:
    assert muon.cos_theta_star(1.0) == pytest.approx(1.0)
    assert muon.cos_theta_star(np.array([0.0, 1.0])).shape == (2,)


def test_log_log_interp_edges() -> None:
    xs, ys = np.array([10.0, 100.0]), np.array([1.0, 20.0])
    result = muon.log_log_interp(xs, ys, np.array([-1.0, 0.0, 5.0, 10.0, 100.0, 101.0]))
    assert np.isnan(result[0])
    assert result[1] == 0.0
    assert result[2] == pytest.approx(0.5)
    assert result[3:5] == pytest.approx([1.0, 20.0])
    assert np.isnan(result[5])


@given(st.floats(min_value=1.0, max_value=1e6), st.floats(min_value=1e-6, max_value=10.0))
def test_highland_increases_with_thickness(kinetic_mev: float, thickness: float) -> None:
    p, beta = muon.momentum_beta(kinetic_mev)
    first = muon.highland_theta0_rad(p, beta, thickness)
    second = muon.highland_theta0_rad(p, beta, thickness * 1.5)
    assert 0.0 < first < second


def test_highland_is_zero_below_its_domain() -> None:
    p, beta = muon.momentum_beta(100.0)
    tiny = float(muon.highland_t_min(beta)) / 2
    assert muon.highland_theta0_rad(p, beta, tiny) == 0.0
    assert muon.highland_theta0_varying_rad(0.0, beta, 1.0) == 0.0
    arrays = muon.momentum_beta(np.array([10.0, 20.0]))
    assert np.asarray(arrays[0]).shape == (2,)


def test_closed_form_energy_loss_is_consistent() -> None:
    a, b = 2.0e-4, 4.0e-7
    emin = muon.energy_min_closed(a, b, 5000.0)
    assert muon.energy_after_opacity(a, b, emin, 5000.0) == pytest.approx(0.0, abs=1e-12)
    assert muon.range_closed(a, b, emin) == pytest.approx(5000.0)


@given(st.floats(min_value=0.0, max_value=1.0))
def test_calibration_round_trip(theta_g: float) -> None:
    rate = neutron.relative_rate(theta_g)
    assert neutron.water_equivalent_kg_kg(rate) == pytest.approx(theta_g, abs=1e-12)
    assert neutron.relative_rate(theta_g + 0.01) < rate


def test_correction_factors_at_reference_and_direction() -> None:
    assert neutron.combined_factor(101325.0, 101325.0, 0.0, 1.0) == 1.0
    assert neutron.pressure_factor(101325.0, neutron.ATTENUATION_LENGTH_PA, 105000.0) < 1.0
    assert neutron.vapour_factor(neutron.VAPOUR_COEFF_M3_G, 0.0, 10.0) < 1.0
    assert neutron.height_factor(0.5) == 1.0
    assert neutron.expected_rate_hz(3600.0, 0.0, 1.0, 1.0) == pytest.approx(neutron.relative_rate(0.0))


def test_radial_weight_is_zero_outside_and_positive_inside() -> None:
    r = np.array([-1.0, 0.0, 0.5, 1.0, 10.0, 50.0, 300.0, 600.0, 700.0])
    w = np.asarray(neutron.radial_weight(r, 8.0, 0.2, 1013.25, 0.0))
    assert list(w[[0, 1, 7, 8]]) == [0.0, 0.0, 0.0, 0.0]
    assert np.all(w[2:7] > 0.0)


def test_quadrature_weights_match_the_analytical_normalisation() -> None:
    quadrature = neutron.radial_quadrature((32, 392, 1100))
    weights = neutron.quadrature_weights(quadrature, 8.0, 0.2, 1013.25, 0.0)
    assert weights.sum() == pytest.approx(1.0, abs=1e-12)
    raw = neutron.cumulative_weight(neutron.R_MAX_M, 8.0, 0.2, 1013.25, 0.0, intervals=4000)
    coarse = neutron.cumulative_weight(neutron.R_MAX_M, 8.0, 0.2, 1013.25, 0.0, intervals=1100)
    assert coarse == pytest.approx(raw, rel=1e-6)


def test_footprint_radius_shrinks_with_moisture() -> None:
    dry = neutron.footprint_radius_m(5.0, 0.05, 1013.25, 0.0, 400)
    wet = neutron.footprint_radius_m(5.0, 0.40, 1013.25, 0.0, 400)
    assert wet < dry


def test_clamp_footprint_domain() -> None:
    assert neutron.clamp_footprint_domain(8.0, 0.2) == (8.0, 0.2, False)
    assert neutron.clamp_footprint_domain(40.0, 0.01) == (25.0, 0.02, True)
    assert neutron.gravimetric_kg_kg(0.14, 1400.0, 0.02) == pytest.approx(0.12)
    assert neutron.d86_cm(1.4, 0.0, 0.2) > 0.0
