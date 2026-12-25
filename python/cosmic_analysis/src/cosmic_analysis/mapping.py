"""Maps from raw records (T13): soil moisture from neutron counts, relative density from muon telescopes.

Neither mapper reads simulation truth (CLAUDE.md section 5 rule 8). Their inputs are what an onboard
system has: the raw counts with their exposure, the housekeeping, the pod poses, the model inputs of the
environment file and site calibration data (soil bulk density and lattice water, the outer box of the
imaged structure).

**Soil moisture** (``docs/physics_models.md`` §4). Every housekeeping interval of a pod gives a neutron
count and an exposure at a module position. Its count is divided by the correction factors of §4.4 and the
height factor of §4.5. Each map cell collects the counts and exposures of all intervals, weighted by the
footprint's per-area weight W_r(r)/(2πr) (§4.3) at the cell's distance r from the module: a footprint-
weighted mean rate, inverted once with the calibration function of §4.2. Inverting summed counts instead
of every interval keeps the estimate unbiased where single intervals hold few counts. W_r takes the
moisture of the map's estimate at the module (iterated as the forward model iterates its footprint).

**Relative density** (T12 telescope). At each measurement position the transmission of every valid cell is
compared with a smooth model of a horizontally uniform overburden, ln T = a + b (sec θ − 1), fitted by
weighted least squares over the cells of that position. Only cells whose direction crosses the whole
structure (its bottom and top faces inside the surveyed outline) take part: a ray that leaves the structure
sideways sees open sky, which the uniform model cannot describe. The residual T / T_fit − 1 is
back-projected along the cell's direction onto a horizontal plane in the middle of the structure and
accumulated with the expected counts as weight. A void shows up as a positive patch: more muons than a
uniform overburden would let through. Approximations: QUESTIONS.md Q50 and Q52.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_analysis.telescope import (
    MAX_OFFSET,
    OFFSETS,
    SEPARATION_M,
    FloatArray,
    TransmissionHistogram,
)
from cosmic_core.channels import BAR_WIDTH_M
from cosmic_emulator.models import neutron
from cosmic_emulator.shielding import ShieldingRaster

SECONDS_PER_HOUR: Final = 3600.0
PA_PER_HPA: Final = 100.0
#: Simpson intervals per branch for the weight of the module's own cell (as the R86 vectors, §4.3).
CELL_WEIGHT_INTERVALS: Final = 64
# QUESTION(Q53): cell-integrated footprint weights on coarse cells; criterion against the footprint truth.
#: Fixed-point iterations of the footprint weight against the map's own estimate (§4.3 iterates too).
FOOTPRINT_ITERATIONS: Final = 3
#: Clamps of the footprint parameters to the domain of Schrön et al. (2017) (§4.3).
FOOTPRINT_MOISTURE_RANGE_M3_M3: Final = (0.02, 0.50)
FOOTPRINT_HUMIDITY_RANGE_G_M3: Final = (0.0, 25.0)
#: Start value of the footprint iteration: the middle of the calibrated range.
FOOTPRINT_START_M3_M3: Final = 0.2
#: Below this relative rate (N/N0 ≤ a1) the calibration function has no solution: the cell stays empty.
RELATIVE_RATE_MARGIN: Final = 1e-6
#: Minimum number of valid cells for the uniform-overburden fit of a position.
MIN_FIT_CELLS: Final = 3
# QUESTION(Q52): uniform-overburden fit over the rays through the surveyed structure box; back-projection.
#: Exposure below which a pose is not a measurement position (e.g. a pod moving on the carrier): one hour.
MIN_POSITION_EXPOSURE_S: Final = 3600.0
#: Samples of the shielding raster per cell side for the cell mean of S (§4.8).
SHIELDING_SAMPLES_PER_SIDE: Final = 10


@dataclass(frozen=True, slots=True)
class GridSpec:
    """A horizontal grid in ``map``: ``nx`` × ``ny`` square cells of ``cell_m``, indexed [ix, iy]."""

    origin_x_m: float
    origin_y_m: float
    cell_m: float
    nx: int
    ny: int

    @classmethod
    def around(cls, x_range_m: tuple[float, float], y_range_m: tuple[float, float], cell_m: float) -> GridSpec:
        """The grid that covers the given ranges."""
        nx = max(1, math.ceil((x_range_m[1] - x_range_m[0]) / cell_m))
        ny = max(1, math.ceil((y_range_m[1] - y_range_m[0]) / cell_m))
        return cls(x_range_m[0], y_range_m[0], cell_m, nx, ny)

    def centres(self) -> tuple[FloatArray, FloatArray]:
        """The x and y of every cell centre, each of shape (nx, ny)."""
        xs = self.origin_x_m + (np.arange(self.nx) + 0.5) * self.cell_m
        ys = self.origin_y_m + (np.arange(self.ny) + 0.5) * self.cell_m
        x, y = np.meshgrid(xs, ys, indexing="ij")
        return x, y


def cell_shielding(grid: GridSpec, raster: ShieldingRaster | None) -> FloatArray | None:
    """Mean shielding factor S of every cell (§4.8), from samples on a regular sub-grid; None without a raster."""
    if raster is None:
        return None
    k = SHIELDING_SAMPLES_PER_SIDE
    offsets = (np.arange(k) + 0.5) / k * grid.cell_m
    xs = (grid.origin_x_m + np.arange(grid.nx)[:, None] * grid.cell_m + offsets[None, :]).ravel()
    ys = (grid.origin_y_m + np.arange(grid.ny)[:, None] * grid.cell_m + offsets[None, :]).ravel()
    x, y = np.meshgrid(xs, ys, indexing="ij")
    samples = raster.at(x, y).reshape(grid.nx, k, grid.ny, k)
    result: FloatArray = samples.mean(axis=(1, 3))
    return result


@dataclass(frozen=True, slots=True)
class SoilCalibration:
    """Site and detector calibration used by the moisture inversion."""

    n0_counts_per_hour: float
    reference_pressure_pa: float
    bulk_density_kg_m3: float
    lattice_water_kg_kg: float
    intensity_scale: float = 1.0


@dataclass
class MoistureMapper:
    """Footprint-weighted soil-moisture map from neutron counts."""

    grid: GridSpec
    calibration: SoilCalibration
    shielding: FloatArray | None = None
    """Mean shielding factor of every cell from the as-designed structures (§4.8, :func:`cell_shielding`)."""
    counts: FloatArray = field(init=False)
    exposure_s: FloatArray = field(init=False)
    observations: int = 0

    def __post_init__(self) -> None:
        """Empty sums."""
        self.counts = np.zeros((self.grid.nx, self.grid.ny))
        self.exposure_s = np.zeros((self.grid.nx, self.grid.ny))

    def add(
        self,
        x_m: float,
        y_m: float,
        *,
        counts: float,
        exposure_s: float,
        pressure_pa: float,
        humidity_g_m3: float,
        module_height_m: float,
    ) -> None:
        """Add the counts of one housekeeping interval of a module at (x, y)."""
        if exposure_s <= 0.0:
            return
        correction = neutron.combined_factor(
            self.calibration.reference_pressure_pa, pressure_pa, humidity_g_m3, self.calibration.intensity_scale
        ) * neutron.height_factor(module_height_m)
        humidity = float(np.clip(humidity_g_m3, *FOOTPRINT_HUMIDITY_RANGE_G_M3))
        pressure_hpa = pressure_pa / PA_PER_HPA
        theta = FOOTPRINT_START_M3_M3
        weight, shielded = self._shielded(
            humidity, theta, pressure_hpa, self.cell_weights(x_m, y_m, humidity, theta, pressure_hpa)
        )
        module_cell = np.unravel_index(int(np.argmax(weight)), weight.shape)
        # W_r depends on the moisture of the footprint itself: iterate it against the map's estimate at the
        # module, as the forward model iterates the footprint average (§4.3).
        for _ in range(FOOTPRINT_ITERATIONS):
            rate = counts / (correction * shielded)
            trial = self._invert(self.counts + weight * rate, self.exposure_s + weight * exposure_s)[module_cell]
            if not np.isfinite(trial):
                break
            theta = float(np.clip(trial, *FOOTPRINT_MOISTURE_RANGE_M3_M3))
            weight, shielded = self._shielded(
                humidity, theta, pressure_hpa, self.cell_weights(x_m, y_m, humidity, theta, pressure_hpa)
            )
        self.counts += weight * counts / (correction * shielded)
        self.exposure_s += weight * exposure_s
        self.observations += 1

    def _shielded(
        self, humidity_g_m3: float, soil_moisture_m3_m3: float, pressure_hpa: float, weight: FloatArray
    ) -> tuple[FloatArray, float]:
        """Cell weights times S, and the footprint mean of S (§4.8).

        S = 1 outside the grid, so the footprint mean is 1 − Σ w (1 − S) / ∫₀^R_max W_r dr over the grid.
        """
        if self.shielding is None:
            return weight, 1.0
        total = neutron.cumulative_weight(
            neutron.R_MAX_M, humidity_g_m3, soil_moisture_m3_m3, pressure_hpa, 0.0, intervals=CELL_WEIGHT_INTERVALS
        )
        return weight * self.shielding, 1.0 - float(np.sum(weight * (1.0 - self.shielding))) / total

    def cell_weights(
        self, x_m: float, y_m: float, humidity_g_m3: float, soil_moisture_m3_m3: float, pressure_hpa: float
    ) -> FloatArray:
        """Footprint weight of every cell for a module at (x, y): ∫_cell W_r/(2πr) dA (§4.3).

        Cells farther than the radius R_c of a disc of one cell's area take the per-area weight at their
        centre times the cell area. Cells within R_c (the module's own) take ∫₀^R_c W_r dr instead, the
        weight of that disc, so the singularity of the per-area weight at r = 0 never enters the map.
        """
        cx, cy = self.grid.centres()
        r_m = np.hypot(cx - x_m, cy - y_m)
        disc_radius_m = self.grid.cell_m / math.sqrt(math.pi)
        outer = np.maximum(r_m, disc_radius_m)
        weight = (
            np.asarray(neutron.radial_weight(outer, humidity_g_m3, soil_moisture_m3_m3, pressure_hpa, 0.0))
            / (2.0 * math.pi * outer)
            * self.grid.cell_m**2
        )
        own = neutron.cumulative_weight(
            disc_radius_m, humidity_g_m3, soil_moisture_m3_m3, pressure_hpa, 0.0, intervals=CELL_WEIGHT_INTERVALS
        )
        result: FloatArray = np.where(r_m <= disc_radius_m, own, weight)
        return result

    def _invert(self, counts: FloatArray, exposure_s: FloatArray) -> FloatArray:
        relative = np.divide(
            counts * SECONDS_PER_HOUR,
            exposure_s * self.calibration.n0_counts_per_hour,
            out=np.full(counts.shape, np.nan),
            where=exposure_s > 0.0,
        )
        solvable = relative > neutron.CALIBRATION_A1 + RELATIVE_RATE_MARGIN
        safe = np.where(solvable, relative, 1.0)
        gravimetric = np.asarray(neutron.water_equivalent_kg_kg(safe), dtype=np.float64)
        volumetric = (
            (gravimetric - self.calibration.lattice_water_kg_kg)
            * self.calibration.bulk_density_kg_m3
            / neutron.WATER_DENSITY_KG_M3
        )
        result: FloatArray = np.where(solvable, volumetric, np.nan)
        return result

    def moisture_m3_m3(self) -> FloatArray:
        """Volumetric soil moisture per cell (NaN where there is no data or no solution)."""
        return self._invert(self.counts, self.exposure_s)

    def confidence(self) -> FloatArray:
        """Footprint-weighted exposure per cell, relative to its maximum (0..1)."""
        peak = float(self.exposure_s.max())
        result: FloatArray = self.exposure_s / peak if peak > 0.0 else np.zeros_like(self.exposure_s)
        return result


@dataclass(frozen=True, slots=True)
class StructureSurvey:
    """Outer box of the imaged structure from the site survey: its outline, bottom and top, never its interior."""

    low_m: tuple[float, float, float]
    high_m: tuple[float, float, float]

    @property
    def height_m(self) -> float:
        """Height of the back-projection plane: the middle of the structure."""
        return (self.low_m[2] + self.high_m[2]) / 2.0

    def contains_xy(self, x: FloatArray, y: FloatArray) -> npt.NDArray[np.bool_]:
        """Whether each point lies inside the outline."""
        return (x >= self.low_m[0]) & (x <= self.high_m[0]) & (y >= self.low_m[1]) & (y <= self.high_m[1])


@dataclass(frozen=True, slots=True)
class PositionResidual:
    """Back-projection inputs of one measurement position."""

    residual: FloatArray
    weight: FloatArray
    valid: npt.NDArray[np.bool_]


def _offset_grid() -> tuple[FloatArray, FloatArray]:
    offsets = np.arange(-MAX_OFFSET, MAX_OFFSET + 1, dtype=np.float64)
    di, dj = np.meshgrid(offsets, offsets, indexing="ij")
    return di, dj


def uniform_residual(
    histogram: TransmissionHistogram, min_expected: float, through: npt.NDArray[np.bool_] | None = None
) -> PositionResidual:
    """Residual of each cell against the fitted uniform overburden ln T = a + b (sec θ − 1).

    ``through`` limits the fit to the cells whose direction crosses the whole structure (default: all).
    """
    ratio, _, valid = histogram.transmission(min_expected)
    expected = histogram.expected_rate_hz * histogram.exposure_s
    usable = valid & (histogram.counts > 0)
    if through is not None:
        usable &= through
    residual = np.zeros((OFFSETS, OFFSETS))
    if int(usable.sum()) < MIN_FIT_CELLS:
        return PositionResidual(residual, np.zeros_like(residual), np.zeros_like(usable))
    di, dj = _offset_grid()
    sec_minus_one = np.sqrt(1.0 + (np.hypot(di, dj) * BAR_WIDTH_M / SEPARATION_M) ** 2) - 1.0
    counts = histogram.counts.astype(np.float64)
    # Var(ln T) ≈ 1 / counts, so the counts are the least-squares weights.
    design = np.column_stack([np.ones(int(usable.sum())), sec_minus_one[usable]])
    sqrt_w = np.sqrt(counts[usable])
    coefficients, *_ = np.linalg.lstsq(design * sqrt_w[:, None], np.log(ratio[usable]) * sqrt_w, rcond=None)
    fitted = np.exp(coefficients[0] + coefficients[1] * sec_minus_one)
    residual[usable] = ratio[usable] / fitted[usable] - 1.0
    return PositionResidual(residual, np.where(usable, expected, 0.0), usable)


@dataclass
class DensityMapper:
    """Back-projected muon transmission residuals of all measurement positions on one plane."""

    grid: GridSpec
    structure: StructureSurvey
    min_expected: float
    min_exposure_s: float = MIN_POSITION_EXPOSURE_S
    weighted_residual: FloatArray = field(init=False)
    weight: FloatArray = field(init=False)
    positions: int = 0

    def __post_init__(self) -> None:
        """Empty sums."""
        self.weighted_residual = np.zeros((self.grid.nx, self.grid.ny))
        self.weight = np.zeros((self.grid.nx, self.grid.ny))

    def project(
        self, telescope_xyz_m: tuple[float, float, float], yaw_rad: float, histogram: TransmissionHistogram
    ) -> tuple[FloatArray, FloatArray]:
        """(weighted residual, weight) of one position on the grid, without adding it."""
        sums = np.zeros((self.grid.nx, self.grid.ny))
        weights = np.zeros((self.grid.nx, self.grid.ny))
        x0, y0, z0 = telescope_xyz_m
        bottom_m = self.structure.low_m[2] - z0
        if bottom_m <= 0.0:
            return sums, weights
        di, dj = _offset_grid()
        # Δi > 0: the muon came from the +X side of the pod, so the point it crossed lies at +X.
        slope_u = di * BAR_WIDTH_M / SEPARATION_M
        slope_v = dj * BAR_WIDTH_M / SEPARATION_M
        cos_yaw, sin_yaw = math.cos(yaw_rad), math.sin(yaw_rad)
        slope_x = cos_yaw * slope_u - sin_yaw * slope_v
        slope_y = sin_yaw * slope_u + cos_yaw * slope_v
        top_m = self.structure.high_m[2] - z0
        through = self.structure.contains_xy(x0 + slope_x * bottom_m, y0 + slope_y * bottom_m)
        through &= self.structure.contains_xy(x0 + slope_x * top_m, y0 + slope_y * top_m)
        part = uniform_residual(histogram, self.min_expected, through)
        if not part.valid.any():
            return sums, weights
        height_m = self.structure.height_m - z0
        x = x0 + slope_x[part.valid] * height_m
        y = y0 + slope_y[part.valid] * height_m
        splat(self.grid, x, y, part.residual[part.valid] * part.weight[part.valid], sums)
        splat(self.grid, x, y, part.weight[part.valid], weights)
        return sums, weights

    def add(
        self, telescope_xyz_m: tuple[float, float, float], yaw_rad: float, histogram: TransmissionHistogram
    ) -> bool:
        """Add a finished measurement position; False if it was too short or had no valid cell (pod moving)."""
        if histogram.exposure_s < self.min_exposure_s:
            return False
        sums, weights = self.project(telescope_xyz_m, yaw_rad, histogram)
        if not np.any(weights > 0.0):
            return False
        self.weighted_residual += sums
        self.weight += weights
        self.positions += 1
        return True

    def relative_map(self, extra: tuple[FloatArray, FloatArray] | None = None) -> tuple[FloatArray, FloatArray]:
        """(relative transmission excess, weight) per cell; ``extra`` adds an unfinished position."""
        sums, weights = self.weighted_residual, self.weight
        if extra is not None:
            sums, weights = sums + extra[0], weights + extra[1]
        values = np.divide(sums, weights, out=np.full(sums.shape, np.nan), where=weights > 0.0)
        return values, weights


def splat(grid: GridSpec, x: FloatArray, y: FloatArray, values: FloatArray, target: FloatArray) -> None:
    """Add values at points to the four nearest cell centres (bilinear weights); points outside are dropped."""
    fx = (x - grid.origin_x_m) / grid.cell_m - 0.5
    fy = (y - grid.origin_y_m) / grid.cell_m - 0.5
    ix, iy = np.floor(fx).astype(np.int64), np.floor(fy).astype(np.int64)
    tx, ty = fx - ix, fy - iy
    for ox, oy, share in ((0, 0, (1 - tx) * (1 - ty)), (1, 0, tx * (1 - ty)), (0, 1, (1 - tx) * ty), (1, 1, tx * ty)):
        cx, cy = ix + ox, iy + oy
        inside = (cx >= 0) & (cx < grid.nx) & (cy >= 0) & (cy < grid.ny)
        np.add.at(target, (cx[inside], cy[inside]), (values * share)[inside])
