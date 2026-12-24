"""Layered muon density maps against the as-designed structure (T14), on synthetic counts."""

from __future__ import annotations

import math

import numpy as np
import pytest

from cosmic_analysis.layers import (
    DesignBox,
    DesignExpectation,
    Layer,
    LayeredDensityMapper,
    design_residual,
    design_solids,
    offset_slopes,
)
from cosmic_analysis.mapping import GridSpec, StructureSurvey
from cosmic_analysis.telescope import MAX_OFFSET, SEPARATION_M, TransmissionHistogram, open_sky_rate_hz
from cosmic_core.channels import BAR_WIDTH_M
from cosmic_emulator.tables import EnergyThresholdTables

ENERGY_MIN_GEV = 0.1
ENERGY_MAX_GEV = 1000.0
DECK = DesignBox("/World/deck", (-6.0, -4.0, 6.0), (10.0, 4.0, 6.8), "concrete")
ROOF = DesignBox("/World/roof", (0.0, -4.0, 3.0), (8.0, 4.0, 3.3), "concrete")
LAYERS = (
    Layer("deck", StructureSurvey(DECK.low_m, DECK.high_m)),
    Layer("roof", StructureSurvey(ROOF.low_m, ROOF.high_m)),
)
TELESCOPE_Z_M = 0.3
EXPOSURE_S = 5.0e6
MIN_EXPECTED = 25.0
#: Synthetic defect in the deck: 30 % more muons through a 1.2 m square above the roof.
DEFECT_XY_M = (4.0, 0.0)
DEFECT_HALF_M = 0.6
DEFECT_EXCESS = 0.30


@pytest.fixture(scope="module")
def expectation(threshold_tables: EnergyThresholdTables) -> DesignExpectation:
    return DesignExpectation((DECK, ROOF), threshold_tables, ENERGY_MIN_GEV, ENERGY_MAX_GEV)


@pytest.fixture(scope="module")
def open_sky(threshold_tables: EnergyThresholdTables) -> np.ndarray:
    return open_sky_rate_hz(threshold_tables, ENERGY_MIN_GEV, ENERGY_MAX_GEV)


def test_design_solids() -> None:
    (solid,) = design_solids((DECK,))
    assert solid.material_id == "concrete"
    with pytest.raises(ValueError, match="not in the library"):
        design_solids((DesignBox("/World/x", (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), "unobtainium"),))


def test_offset_slopes_follow_the_yaw() -> None:
    step = BAR_WIDTH_M / SEPARATION_M
    sx, sy = offset_slopes(0.0)
    assert sx[MAX_OFFSET + 1, MAX_OFFSET] == pytest.approx(step)
    assert sy[MAX_OFFSET + 1, MAX_OFFSET] == pytest.approx(0.0)
    sx, sy = offset_slopes(math.pi / 2)
    assert sx[MAX_OFFSET + 1, MAX_OFFSET] == pytest.approx(0.0, abs=1e-12)
    assert sy[MAX_OFFSET + 1, MAX_OFFSET] == pytest.approx(step)


def test_design_ratio(expectation: DesignExpectation) -> None:
    outside = expectation.ratio((40.0, 40.0, TELESCOPE_Z_M), 0.0)
    assert np.allclose(outside, 1.0)
    under_deck = expectation.ratio((-3.0, 0.0, TELESCOPE_Z_M), 0.0)
    under_both = expectation.ratio((4.0, 0.0, TELESCOPE_Z_M), 0.0)
    centre = (MAX_OFFSET, MAX_OFFSET)
    assert 0.0 < under_both[centre] < under_deck[centre] < 1.0


def _histogram(
    expectation: DesignExpectation, open_sky: np.ndarray, xy: tuple[float, float], *, defect: bool, scale: float = 1.0
) -> TransmissionHistogram:
    xyz = (xy[0], xy[1], TELESCOPE_Z_M)
    expected = open_sky * EXPOSURE_S * expectation.ratio(xyz, 0.0) * scale
    if defect:
        slope_x, slope_y = offset_slopes(0.0)
        height = LAYERS[0].survey.height_m - TELESCOPE_Z_M
        x, y = xy[0] + slope_x * height, xy[1] + slope_y * height
        inside = (np.abs(x - DEFECT_XY_M[0]) <= DEFECT_HALF_M) & (np.abs(y - DEFECT_XY_M[1]) <= DEFECT_HALF_M)
        expected = np.where(inside, expected * (1.0 + DEFECT_EXCESS), expected)
    return TransmissionHistogram(open_sky, np.rint(expected).astype(np.int64), EXPOSURE_S)


def test_residual_absorbs_normalisation(expectation: DesignExpectation, open_sky: np.ndarray) -> None:
    histogram = _histogram(expectation, open_sky, (4.0, 0.0), defect=False, scale=1.2)
    part = design_residual(histogram, expectation.ratio((4.0, 0.0, TELESCOPE_Z_M), 0.0), MIN_EXPECTED)
    assert part.valid.sum() > 100
    assert np.abs(part.residual[part.valid]).max() < 0.01
    empty = TransmissionHistogram(open_sky, np.zeros(open_sky.shape, dtype=np.int64), EXPOSURE_S)
    assert not design_residual(empty, np.ones(open_sky.shape), MIN_EXPECTED).valid.any()


def test_stacked_defect_focuses_in_its_own_layer(expectation: DesignExpectation, open_sky: np.ndarray) -> None:
    grid = GridSpec.around((-6.0, 10.0), (-4.0, 4.0), 0.25)
    mapper = LayeredDensityMapper(grid, LAYERS, expectation, MIN_EXPECTED)
    for dx in (-2.0, 0.0, 2.0):
        for dy in (-2.0, 0.0, 2.0):
            xy = (DEFECT_XY_M[0] + dx, DEFECT_XY_M[1] + dy)
            assert mapper.add((xy[0], xy[1], TELESCOPE_Z_M), 0.0, _histogram(expectation, open_sky, xy, defect=True))
    assert mapper.positions == 9
    values, weights, significance = mapper.maps()
    deck, roof = np.nan_to_num(values[0]), np.nan_to_num(values[1])
    peak = np.unravel_index(np.argmax(deck), deck.shape)
    x, y = grid.centres()
    assert math.hypot(x[peak] - DEFECT_XY_M[0], y[peak] - DEFECT_XY_M[1]) < DEFECT_HALF_M
    assert deck.max() > 0.5 * DEFECT_EXCESS
    assert deck.max() > 1.5 * roof.max()  # smeared in the other plane (laminography)
    assert np.nanmax(significance[0]) > 10.0
    assert weights[1].sum() > 0.0  # the roof plane was seen too
    assert np.isnan(values[0][0, 0]) or weights[0][0, 0] > 0.0


def test_add_rejects_useless_positions(expectation: DesignExpectation, open_sky: np.ndarray) -> None:
    grid = GridSpec.around((-6.0, 10.0), (-4.0, 4.0), 0.5)
    mapper = LayeredDensityMapper(grid, LAYERS, expectation, MIN_EXPECTED, min_exposure_s=100.0)
    short = TransmissionHistogram(open_sky, np.ones(open_sky.shape, dtype=np.int64), 10.0)
    assert not mapper.add((0.0, 0.0, TELESCOPE_Z_M), 0.0, short)
    histogram = _histogram(expectation, open_sky, (4.0, 0.0), defect=False)
    assert not mapper.add((4.0, 0.0, 9.0), 0.0, histogram)  # above every layer
    assert not mapper.add((40.0, 40.0, TELESCOPE_Z_M), 0.0, histogram)  # sees no layer outline
    empty = TransmissionHistogram(open_sky, np.zeros(open_sky.shape, dtype=np.int64), EXPOSURE_S)
    assert not mapper.add((4.0, 0.0, TELESCOPE_Z_M), 0.0, empty)  # nothing to fit
    assert mapper.positions == 0
    values, _, _ = mapper.maps()
    assert np.isnan(values).all()
    extra = mapper.project((4.0, 0.0, TELESCOPE_Z_M), 0.0, histogram)
    values, weights, _ = mapper.maps(extra)
    assert weights.sum() > 0.0
    assert np.nanmax(np.abs(values)) < 0.01
