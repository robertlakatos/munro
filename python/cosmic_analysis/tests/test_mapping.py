"""Map reconstruction (T13) on synthetic inputs: grids, the moisture inversion and the muon back-projection."""

from __future__ import annotations

import math

import numpy as np
import pytest

from cosmic_analysis.mapping import (
    MIN_POSITION_EXPOSURE_S,
    DensityMapper,
    GridSpec,
    MoistureMapper,
    SoilCalibration,
    StructureSurvey,
    cell_shielding,
    uniform_residual,
)
from cosmic_analysis.telescope import MAX_OFFSET, OFFSETS, SEPARATION_M, TransmissionHistogram
from cosmic_core.channels import BAR_WIDTH_M
from cosmic_emulator.models import neutron
from cosmic_emulator.shielding import ShieldingRaster

CAL = SoilCalibration(
    n0_counts_per_hour=1000.0, reference_pressure_pa=101325.0, bulk_density_kg_m3=1400.0, lattice_water_kg_kg=0.02
)
PRESSURE_PA = 101325.0
HUMIDITY_G_M3 = 8.0


def _counts_for(theta_m3_m3: float, exposure_s: float) -> float:
    """Expected counts of the forward model (physics_models.md §4.1) at a uniform moisture."""
    water = float(neutron.gravimetric_kg_kg(theta_m3_m3, CAL.bulk_density_kg_m3, CAL.lattice_water_kg_kg))
    correction = neutron.combined_factor(CAL.reference_pressure_pa, PRESSURE_PA, HUMIDITY_G_M3, CAL.intensity_scale)
    rate = neutron.expected_rate_hz(CAL.n0_counts_per_hour, water, correction, neutron.height_factor(0.5))
    return rate * exposure_s


def test_grid_spec() -> None:
    grid = GridSpec.around((-1.0, 1.0), (0.0, 0.5), 0.25)
    assert (grid.nx, grid.ny) == (8, 2)
    x, y = grid.centres()
    assert x.shape == (8, 2)
    assert (x[0, 0], y[0, 0], x[-1, -1], y[-1, -1]) == (-0.875, 0.125, 0.875, 0.375)
    assert GridSpec.around((0.0, 0.0), (0.0, 0.0), 1.0).nx == 1


@pytest.mark.parametrize("theta", [0.05, 0.15, 0.35])
def test_uniform_field_is_recovered(theta: float) -> None:
    mapper = MoistureMapper(GridSpec.around((-100.0, 100.0), (-100.0, 100.0), 20.0), CAL)
    exposure_s = 1000.0
    for x in (-50.0, 0.0, 50.0):
        mapper.add(
            x,
            0.0,
            counts=_counts_for(theta, exposure_s),
            exposure_s=exposure_s,
            pressure_pa=PRESSURE_PA,
            humidity_g_m3=HUMIDITY_G_M3,
            module_height_m=0.5,
        )
    assert mapper.observations == 3
    assert np.allclose(mapper.moisture_m3_m3(), theta, atol=1e-9)
    assert mapper.confidence().max() == 1.0


def test_moisture_edge_cases() -> None:
    mapper = MoistureMapper(GridSpec.around((-10.0, 10.0), (-10.0, 10.0), 5.0), CAL)
    assert np.isnan(mapper.moisture_m3_m3()).all()
    assert mapper.confidence().max() == 0.0
    mapper.add(0.0, 0.0, counts=5.0, exposure_s=0.0, pressure_pa=PRESSURE_PA, humidity_g_m3=0.0, module_height_m=0.5)
    assert mapper.observations == 0
    # No counts: N/N0 below a1, where the calibration function has no solution.
    mapper.add(0.0, 0.0, counts=0.0, exposure_s=100.0, pressure_pa=PRESSURE_PA, humidity_g_m3=0.0, module_height_m=0.5)
    assert mapper.observations == 1
    assert np.isnan(mapper.moisture_m3_m3()).all()


def test_cell_weights_are_finite_and_peak_at_the_module() -> None:
    mapper = MoistureMapper(GridSpec.around((-50.0, 50.0), (-50.0, 50.0), 10.0), CAL)
    weights = mapper.cell_weights(0.1, 0.1, HUMIDITY_G_M3, 0.2, 1013.25)
    assert np.all(np.isfinite(weights))
    assert np.all(weights > 0.0)
    peak = np.unravel_index(int(np.argmax(weights)), weights.shape)
    assert (int(peak[0]), int(peak[1])) in {(4, 4), (5, 5), (4, 5), (5, 4)}


def _uniform_histogram(
    exposure_s: float, transmission: float, *, excess: dict[tuple[int, int], float]
) -> TransmissionHistogram:
    """Counts of a uniform slab, T = transmission^(sec θ), with relative excesses in some cells."""
    expected = np.full((OFFSETS, OFFSETS), 0.05)
    offsets = np.arange(-MAX_OFFSET, MAX_OFFSET + 1)
    di, dj = np.meshgrid(offsets, offsets, indexing="ij")
    sec = np.sqrt(1.0 + (np.hypot(di, dj) * BAR_WIDTH_M / SEPARATION_M) ** 2)
    rate = expected * transmission**sec
    for (i, j), factor in excess.items():
        rate[i + MAX_OFFSET, j + MAX_OFFSET] *= 1.0 + factor
    histogram = TransmissionHistogram.empty(expected)
    histogram.counts[:] = np.rint(rate * exposure_s).astype(np.int64)
    histogram.exposure_s = exposure_s
    return histogram


def _wide_slab(height_m: float, half_width_m: float = 50.0, thickness_m: float = 0.2) -> StructureSurvey:
    half = thickness_m / 2.0
    return StructureSurvey(
        (-half_width_m, -half_width_m, height_m - half), (half_width_m, half_width_m, height_m + half)
    )


def test_uniform_residual_flags_only_the_excess() -> None:
    histogram = _uniform_histogram(1e6, 0.9, excess={(3, 2): 0.10})
    part = uniform_residual(histogram, min_expected=20.0)
    assert part.valid.all()
    assert part.residual[3 + MAX_OFFSET, 2 + MAX_OFFSET] == pytest.approx(0.10, abs=0.005)
    others = np.delete(part.residual.ravel(), (3 + MAX_OFFSET) * OFFSETS + 2 + MAX_OFFSET)
    assert np.abs(others).max() < 0.005
    empty = uniform_residual(TransmissionHistogram.empty(np.full((OFFSETS, OFFSETS), 0.05)), min_expected=20.0)
    assert not empty.valid.any()


def test_back_projection_places_the_excess_above_its_direction() -> None:
    height_m, cell = 2.0, (4, -2)
    grid = GridSpec.around((-3.0, 3.0), (-3.0, 3.0), 0.05)
    histogram = _uniform_histogram(1e6, 0.9, excess={cell: 0.2})
    for yaw_deg in (0.0, 90.0):
        mapper = DensityMapper(grid, _wide_slab(height_m), min_expected=20.0)
        assert mapper.add((0.0, 0.0, 0.0), math.radians(yaw_deg), histogram)
        values, weight = mapper.relative_map()
        peak = np.unravel_index(int(np.nanargmax(np.where(weight > 0, values, -np.inf))), values.shape)
        x, y = (axis[peak] for axis in grid.centres())
        u = cell[0] * BAR_WIDTH_M / SEPARATION_M * height_m
        v = cell[1] * BAR_WIDTH_M / SEPARATION_M * height_m
        yaw = math.radians(yaw_deg)
        expected = (math.cos(yaw) * u - math.sin(yaw) * v, math.sin(yaw) * u + math.cos(yaw) * v)
        assert math.dist((x, y), expected) < 2 * grid.cell_m
    assert mapper.positions == 1


def test_density_mapper_skips_short_and_impossible_positions() -> None:
    grid = GridSpec.around((-3.0, 3.0), (-3.0, 3.0), 0.1)
    mapper = DensityMapper(grid, _wide_slab(2.0), min_expected=20.0)
    short = _uniform_histogram(MIN_POSITION_EXPOSURE_S / 2.0, 0.9, excess={})
    assert not mapper.add((0.0, 0.0, 0.0), 0.0, short)
    above = _uniform_histogram(1e6, 0.9, excess={})
    assert not mapper.add((0.0, 0.0, 3.0), 0.0, above)  # the telescope above the structure plane
    assert mapper.positions == 0
    values, _ = mapper.relative_map()
    assert np.isnan(values).all()
    sums, weights = mapper.project((0.0, 0.0, 0.0), 0.0, above)
    combined, _ = mapper.relative_map((sums, weights))
    assert np.nanmax(np.abs(combined)) < 0.005


def test_rays_leaving_the_structure_sideways_are_ignored() -> None:
    """Near an edge, open sky beside the structure must neither distort the fit nor enter the map."""
    slab = StructureSurvey((-1.0, -5.0, 1.9), (0.5, 5.0, 2.1))
    assert slab.height_m == pytest.approx(2.0)
    # Cells looking towards +X beyond the edge see open sky: transmission 1 instead of 0.9.
    histogram = _uniform_histogram(1e6, 0.9, excess={(i, j): 0.111 for i in range(3, 13) for j in range(-12, 13)})
    grid = GridSpec.around((-3.0, 3.0), (-3.0, 3.0), 0.05)
    mapper = DensityMapper(grid, slab, min_expected=20.0)
    assert mapper.add((0.0, 0.0, 0.0), 0.0, histogram)
    values, weight = mapper.relative_map()
    xs, _ = grid.centres()
    assert not np.any(weight[xs > slab.high_m[0]] > 0.0)
    assert np.nanmax(np.abs(values)) < 0.005
    # A telescope beside the structure still sees it through the oblique cells that cross it whole.
    beside = DensityMapper(grid, slab, min_expected=20.0)
    assert beside.add((1.0, 0.0, 0.0), 0.0, _uniform_histogram(1e6, 0.9, excess={}))
    _, weight_beside = beside.relative_map()
    assert np.any(weight_beside > 0.0)
    assert not np.any(weight_beside[xs > slab.high_m[0]] > 0.0)


def test_design_shielding_keeps_a_shielded_pod_from_reading_wet() -> None:
    """Under a structure the counts fall by the footprint mean of S; the corrected mapper still reads θ (§4.8)."""
    grid = GridSpec.around((-100.0, 100.0), (-100.0, 100.0), 10.0)
    x, y = grid.centres()
    shielding = np.where((np.abs(x) < 20.0) & (np.abs(y) < 10.0), 0.4, 1.0)
    theta, exposure_s = 0.15, 1000.0
    plain = MoistureMapper(grid, CAL)
    corrected = MoistureMapper(grid, CAL, shielding=shielding)
    humidity = HUMIDITY_G_M3
    weight = corrected.cell_weights(0.0, 0.0, humidity, theta, PRESSURE_PA / 100.0)
    total = neutron.cumulative_weight(neutron.R_MAX_M, humidity, theta, PRESSURE_PA / 100.0, 0.0, intervals=64)
    footprint_mean = 1.0 - float(np.sum(weight * (1.0 - shielding))) / total
    assert 0.4 < footprint_mean < 1.0
    for mapper in (plain, corrected):
        mapper.add(
            0.0,
            0.0,
            counts=_counts_for(theta, exposure_s) * footprint_mean,
            exposure_s=exposure_s,
            pressure_pa=PRESSURE_PA,
            humidity_g_m3=humidity,
            module_height_m=0.5,
        )
    centre = (grid.nx // 2, grid.ny // 2)
    assert corrected.moisture_m3_m3()[centre] == pytest.approx(theta, abs=0.005)
    assert plain.moisture_m3_m3()[centre] > theta + 0.05
    assert corrected.exposure_s[centre] < plain.exposure_s[centre]  # the shielded soil weighs less


def test_cell_shielding() -> None:
    grid = GridSpec.around((0.0, 20.0), (0.0, 10.0), 10.0)
    assert cell_shielding(grid, None) is None
    raster = ShieldingRaster((0.0, 0.0), 1.0, np.where(np.arange(21)[:, None] <= 10, 0.5, 1.0) * np.ones((21, 11)))
    means = cell_shielding(grid, raster)
    assert means is not None
    assert means.shape == (2, 1)
    assert means[0, 0] == pytest.approx(0.5)
    assert 0.5 < means[1, 0] <= 1.0
