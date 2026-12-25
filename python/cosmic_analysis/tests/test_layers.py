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
    design_solids,
    offset_slopes,
    position_data,
    shared_fit,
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
#: Measurement positions over the whole surveyed area, as a campaign places them (most see no defect).
SITE_POSITIONS = tuple((x, y) for x in np.arange(-5.0, 9.5, 1.5) for y in (-3.0, -1.5, 0.0, 1.5, 3.0))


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
    expectation: DesignExpectation,
    open_sky: np.ndarray,
    xy: tuple[float, float],
    *,
    defect: bool,
    scale: float = 1.0,
    tilt: float = 0.0,
    power: float = 1.0,
    centre_m: tuple[float, float] = DEFECT_XY_M,
    half_m: float = DEFECT_HALF_M,
    excess: float = DEFECT_EXCESS,
) -> TransmissionHistogram:
    """Noise-free counts: open sky × T_design^power × scale × exp(tilt·(sec θ − 1)), more muons through a square."""
    xyz = (xy[0], xy[1], TELESCOPE_Z_M)
    expected = open_sky * EXPOSURE_S * expectation.ratio(xyz, 0.0) ** power * scale
    slope_x, slope_y = offset_slopes(0.0)
    expected = expected * np.exp(tilt * (np.sqrt(1.0 + slope_x**2 + slope_y**2) - 1.0))
    if defect:
        height = LAYERS[0].survey.height_m - TELESCOPE_Z_M
        x, y = xy[0] + slope_x * height, xy[1] + slope_y * height
        inside = (np.abs(x - centre_m[0]) <= half_m) & (np.abs(y - centre_m[1]) <= half_m)
        expected = np.where(inside, expected * (1.0 + excess), expected)
    return TransmissionHistogram(open_sky, np.rint(expected).astype(np.int64), EXPOSURE_S)


def test_fit_absorbs_normalisation_tilt_and_model_error(expectation: DesignExpectation, open_sky: np.ndarray) -> None:
    grid = GridSpec.around((-6.0, 10.0), (-4.0, 4.0), 0.5)
    mapper = LayeredDensityMapper(grid, LAYERS, expectation, MIN_EXPECTED)
    for xy in ((4.0, 0.0), (-2.0, 1.0), (12.0, -2.0)):
        histogram = _histogram(expectation, open_sky, xy, defect=False, scale=0.95, tilt=0.3, power=1.2)
        assert mapper.add((xy[0], xy[1], TELESCOPE_Z_M), 0.0, histogram)
    assert shared_fit(mapper.finished) == pytest.approx([math.log(0.95), 0.3, 0.2], abs=0.01)
    values, weights, _ = mapper.maps()
    assert weights.sum() > 0.0
    assert np.nanmax(np.abs(values)) < 0.01


def test_position_data_needs_counts(open_sky: np.ndarray) -> None:
    empty = TransmissionHistogram(open_sky, np.zeros(open_sky.shape, dtype=np.int64), EXPOSURE_S)
    assert position_data(
        empty, np.ones(open_sky.shape), MIN_EXPECTED, slopes_xy=offset_slopes(0.0),
        telescope_xyz_m=(0.0, 0.0, TELESCOPE_Z_M), layers=LAYERS,
    ) is None  # fmt: skip
    assert np.all(shared_fit([]) == 0.0)


def test_a_large_centred_defect_survives_the_fit(expectation: DesignExpectation, open_sky: np.ndarray) -> None:
    """A 2 m defect right above positions survives; a correction fitted per position absorbs more of it (Q56)."""
    grid = GridSpec.around((-6.0, 10.0), (-4.0, 4.0), 0.25)
    centre, half, excess = (-2.0, 0.0), 1.0, 0.03
    positions = SITE_POSITIONS
    shared = LayeredDensityMapper(grid, LAYERS, expectation, MIN_EXPECTED)
    alone_sums = np.zeros((len(LAYERS), grid.nx, grid.ny))
    alone_weights = np.zeros_like(alone_sums)
    for xy in positions:
        histogram = _histogram(expectation, open_sky, xy, defect=True, centre_m=centre, half_m=half, excess=excess)
        assert shared.add((xy[0], xy[1], TELESCOPE_Z_M), 0.0, histogram)
        single = LayeredDensityMapper(grid, LAYERS, expectation, MIN_EXPECTED)
        assert single.add((xy[0], xy[1], TELESCOPE_Z_M), 0.0, histogram)
        sums, weights = single.parts()
        alone_sums += sums
        alone_weights += weights
    x, y = grid.centres()
    footprint = (np.abs(x - centre[0]) <= half) & (np.abs(y - centre[1]) <= half)
    sums, weights = shared.parts()
    shared_mean = sums[0][footprint].sum() / weights[0][footprint].sum()
    alone_mean = alone_sums[0][footprint].sum() / alone_weights[0][footprint].sum()
    assert shared_mean > 0.75 * excess  # the rest smears beyond the footprint in the back-projection
    assert shared_mean > alone_mean


def test_stacked_defect_focuses_in_its_own_layer(expectation: DesignExpectation, open_sky: np.ndarray) -> None:
    grid = GridSpec.around((-6.0, 10.0), (-4.0, 4.0), 0.25)
    mapper = LayeredDensityMapper(grid, LAYERS, expectation, MIN_EXPECTED)
    for xy in SITE_POSITIONS:
        assert mapper.add((xy[0], xy[1], TELESCOPE_Z_M), 0.0, _histogram(expectation, open_sky, xy, defect=True))
    assert mapper.positions == len(SITE_POSITIONS)
    values, weights, significance = mapper.maps()
    deck, roof = np.nan_to_num(values[0]), np.nan_to_num(values[1])
    peak = np.unravel_index(np.argmax(deck), deck.shape)
    x, y = grid.centres()
    assert math.hypot(x[peak] - DEFECT_XY_M[0], y[peak] - DEFECT_XY_M[1]) < DEFECT_HALF_M
    assert deck.max() > 0.5 * DEFECT_EXCESS
    assert deck.max() > 2.0 * roof.max()  # smeared in the other plane (laminography)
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
    assert mapper.measure((4.0, 0.0, 9.0), 0.0, histogram) is None
    extra = mapper.measure((4.0, 0.0, TELESCOPE_Z_M), 0.0, histogram)
    assert extra is not None
    values, weights, _ = mapper.maps([extra])
    assert weights.sum() > 0.0
    assert np.nanmax(np.abs(values)) < 0.01
