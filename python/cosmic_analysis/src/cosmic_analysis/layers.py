"""Layered muon density maps against the as-designed structure (T14): laminography from raw telescope counts.

T13's :class:`~cosmic_analysis.mapping.DensityMapper` fits a uniform overburden per position. That breaks
down where structures are stacked (a garage roof under a bridge deck) or end within the field of view:
the overburden then changes from one direction to the next. This mapper instead compares the counts with
the **as-designed structure**: the outer boxes of all structures and obstacles with their nominal library
materials, as drawings or a site survey give them (never the interior, never the defects).

**Expectation per pixel offset** (``docs/physics_models.md`` §2.1 and §3.2). For the central direction of
each offset, the design's material column along the ray gives the energy a muon needs at the top of the
scene to reach the bottom plane (``transport.energy_needed_mev``, the emulator's own range tables). The
ratio of the integral intensity above that energy to the integral intensity above the open-sky detector
threshold scales the open-sky expectation of T12 (``telescope.open_sky_rate_hz``).

**Residual per position.** A smooth correction ln(N / N_design) = a + b (sec θ − 1) is fitted by weighted
least squares (weights = counts) over the valid offsets. It absorbs the flux normalisation and the smooth
angular approximations of the expectation (QUESTIONS.md Q50). The residual N / (N_design · fit) − 1 is the
local excess (more muons than the design lets through: missing material) or deficit (extra material).

**Layers.** Each imaged structure is a layer: a horizontal plane in the middle of its surveyed box. Every
offset whose central ray crosses a layer's plane inside its outline adds its residual there, weighted by
its expected counts (bilinear splat). A ray through two stacked structures adds to both planes: a defect
focuses in its own plane and smears in the other, because the positions see it under different angles
(laminography, the classic multi-view back-projection).

**Significance.** With Var(residual) ≈ 1 / expected counts, the weighted mean of a cell has variance
1 / Σ weight, so ``mean · √Σweight`` is its significance in standard deviations (ignoring the correlation
of neighbouring cells through the splat).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final

import numpy as np
import numpy.typing as npt
import trimesh

from cosmic_analysis.mapping import (
    MIN_FIT_CELLS,
    MIN_POSITION_EXPOSURE_S,
    GridSpec,
    StructureSurvey,
    splat,
)
from cosmic_analysis.telescope import (
    MAX_OFFSET,
    OFFSETS,
    SEPARATION_M,
    IntegralFlux,
    TransmissionHistogram,
)
from cosmic_core.channels import BAR_WIDTH_M
from cosmic_emulator import transport
from cosmic_emulator.geometry import RayScene, Solid, make_solid
from cosmic_emulator.models import muon
from cosmic_emulator.tables import EnergyThresholdTables
from cosmic_scene.materials import library_material

FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]

#: Decimals of sec θ used to share the integral-intensity curves between offsets of equal |Δ|.
COSINE_KEY_DECIMALS: Final = 12


@dataclass(frozen=True, slots=True)
class DesignBox:
    """One structure or obstacle as designed: its outer box and nominal library material."""

    path: str
    low_m: tuple[float, float, float]
    high_m: tuple[float, float, float]
    material_id: str


@dataclass(frozen=True, slots=True)
class Layer:
    """One imaged structure: a named horizontal layer at the middle of its surveyed box."""

    name: str
    survey: StructureSurvey


def design_solids(boxes: Sequence[DesignBox]) -> tuple[Solid, ...]:
    """Ray-traceable solids of the design boxes with their library material.

    Raises:
        ValueError: if a material id is not in the library.
    """
    solids = []
    for box in boxes:
        material = library_material(box.material_id)
        if material is None:
            raise ValueError(f"{box.path}: material {box.material_id!r} is not in the library")
        size = [h - lo for lo, h in zip(box.low_m, box.high_m, strict=True)]
        mesh = trimesh.creation.box(extents=size)
        mesh.apply_translation([(lo + h) / 2 for lo, h in zip(box.low_m, box.high_m, strict=True)])
        solids.append(
            make_solid(
                box.path,
                box.material_id,
                density_kg_m3=material.density_kg_m3,
                radiation_length_m=material.radiation_length_m,
                shell_thickness_m=None,
                triangles_m=np.asarray(mesh.triangles, dtype=np.float64),
            )
        )
    return tuple(solids)


def _offsets() -> tuple[FloatArray, FloatArray]:
    offsets = np.arange(-MAX_OFFSET, MAX_OFFSET + 1, dtype=np.float64)
    di, dj = np.meshgrid(offsets, offsets, indexing="ij")
    return di, dj


def offset_slopes(yaw_rad: float) -> tuple[FloatArray, FloatArray]:
    """Horizontal displacement per metre of height of every offset's central ray, in ``map`` axes.

    Δi > 0: the muon came from the +X side of the pod, so the ray towards its source leans to +X.
    """
    di, dj = _offsets()
    slope_u = di * BAR_WIDTH_M / SEPARATION_M
    slope_v = dj * BAR_WIDTH_M / SEPARATION_M
    cos_yaw, sin_yaw = math.cos(yaw_rad), math.sin(yaw_rad)
    return cos_yaw * slope_u - sin_yaw * slope_v, sin_yaw * slope_u + cos_yaw * slope_v


class DesignExpectation:
    """Transmission of the as-designed structure for every pixel offset of a telescope (module docstring)."""

    def __init__(
        self, boxes: Sequence[DesignBox], tables: EnergyThresholdTables, energy_min_gev: float, energy_max_gev: float
    ) -> None:
        """Prepare the design's ray scene and the integral intensity of the muon source."""
        self.scene = RayScene(design_solids(boxes))
        self.tables = tables
        self.flux = IntegralFlux(max(energy_min_gev, muon.MUON_MASS_MEV / muon.MEV_PER_GEV), energy_max_gev)
        di, dj = _offsets()
        tan_theta = np.hypot(di, dj) * BAR_WIDTH_M / SEPARATION_M
        self.cos_theta = 1.0 / np.sqrt(1.0 + tan_theta**2)
        self.threshold_mev = transport.detector_threshold_mev(self.tables, self.cos_theta.ravel()).reshape(
            OFFSETS, OFFSETS
        )

    def ratio(self, telescope_xyz_m: tuple[float, float, float], yaw_rad: float) -> FloatArray:
        """Design transmission / open-sky transmission of every offset at a telescope pose (25 × 25)."""
        slope_x, slope_y = offset_slopes(yaw_rad)
        directions = np.stack([slope_x.ravel(), slope_y.ravel(), np.ones(OFFSETS * OFFSETS)], axis=1)
        directions /= np.linalg.norm(directions, axis=1, keepdims=True)
        origins = np.tile(np.asarray(telescope_xyz_m, dtype=np.float64), (len(directions), 1))
        segments = self.scene.segments(origins, directions)
        column = transport.build_column(segments, self.scene.solids)
        threshold = self.threshold_mev.ravel()
        needed = transport.energy_needed_mev(column, self.tables, threshold)
        result = np.zeros(OFFSETS * OFFSETS)
        cosines = self.cos_theta.ravel()
        for key in np.unique(np.round(cosines, COSINE_KEY_DECIMALS)):
            rows = np.flatnonzero(np.round(cosines, COSINE_KEY_DECIMALS) == key)
            cos_theta = float(cosines[rows[0]])
            open_sky = self.flux.above((threshold[rows] + muon.MUON_MASS_MEV) / muon.MEV_PER_GEV, cos_theta)
            design = self.flux.above((needed[rows] + muon.MUON_MASS_MEV) / muon.MEV_PER_GEV, cos_theta)
            result[rows] = np.divide(design, open_sky, out=np.zeros(len(rows)), where=open_sky > 0.0)
        return result.reshape(OFFSETS, OFFSETS)


@dataclass(frozen=True, slots=True)
class DesignResidual:
    """Residual of one position against the design (module docstring)."""

    residual: FloatArray
    weight: FloatArray
    valid: BoolArray


def design_residual(histogram: TransmissionHistogram, ratio: FloatArray, min_expected: float) -> DesignResidual:
    """Counts against the design expectation with a smooth sec θ correction (module docstring)."""
    expected = histogram.expected_rate_hz * histogram.exposure_s * ratio
    counts = histogram.counts.astype(np.float64)
    usable = (expected >= min_expected) & (counts > 0)
    residual = np.zeros((OFFSETS, OFFSETS))
    if int(usable.sum()) < MIN_FIT_CELLS:
        return DesignResidual(residual, np.zeros_like(residual), np.zeros_like(usable))
    di, dj = _offsets()
    sec_minus_one = np.sqrt(1.0 + (np.hypot(di, dj) * BAR_WIDTH_M / SEPARATION_M) ** 2) - 1.0
    design = np.column_stack([np.ones(int(usable.sum())), sec_minus_one[usable]])
    sqrt_w = np.sqrt(counts[usable])
    log_ratio = np.log(counts[usable] / expected[usable])
    coefficients, *_ = np.linalg.lstsq(design * sqrt_w[:, None], log_ratio * sqrt_w, rcond=None)
    corrected = expected * np.exp(coefficients[0] + coefficients[1] * sec_minus_one)
    valid = (expected >= min_expected) & (corrected > 0.0)
    residual[valid] = counts[valid] / corrected[valid] - 1.0
    return DesignResidual(residual, np.where(valid, corrected, 0.0), valid)


@dataclass
class LayeredDensityMapper:
    """Back-projected residuals of all measurement positions on one plane per imaged structure."""

    grid: GridSpec
    layers: tuple[Layer, ...]
    expectation: DesignExpectation
    min_expected: float
    min_exposure_s: float = MIN_POSITION_EXPOSURE_S
    weighted_residual: FloatArray = field(init=False)
    weight: FloatArray = field(init=False)
    positions: int = 0

    def __post_init__(self) -> None:
        """Empty sums, one plane per layer."""
        shape = (len(self.layers), self.grid.nx, self.grid.ny)
        self.weighted_residual = np.zeros(shape)
        self.weight = np.zeros(shape)

    def project(
        self, telescope_xyz_m: tuple[float, float, float], yaw_rad: float, histogram: TransmissionHistogram
    ) -> tuple[FloatArray, FloatArray]:
        """(weighted residual, weight) of one position on every layer, without adding it."""
        shape = (len(self.layers), self.grid.nx, self.grid.ny)
        sums, weights = np.zeros(shape), np.zeros(shape)
        x0, y0, z0 = telescope_xyz_m
        if not any(layer.survey.height_m > z0 for layer in self.layers):
            return sums, weights
        part = design_residual(histogram, self.expectation.ratio(telescope_xyz_m, yaw_rad), self.min_expected)
        if not part.valid.any():
            return sums, weights
        slope_x, slope_y = offset_slopes(yaw_rad)
        for index, layer in enumerate(self.layers):
            height = layer.survey.height_m - z0
            if height <= 0.0:
                continue
            x, y = x0 + slope_x * height, y0 + slope_y * height
            use = part.valid & layer.survey.contains_xy(x, y)
            if not use.any():
                continue
            splat(self.grid, x[use], y[use], part.residual[use] * part.weight[use], sums[index])
            splat(self.grid, x[use], y[use], part.weight[use], weights[index])
        return sums, weights

    def add(
        self, telescope_xyz_m: tuple[float, float, float], yaw_rad: float, histogram: TransmissionHistogram
    ) -> bool:
        """Add a finished measurement position; False if it was too short or saw no layer."""
        if histogram.exposure_s < self.min_exposure_s:
            return False
        sums, weights = self.project(telescope_xyz_m, yaw_rad, histogram)
        if not np.any(weights > 0.0):
            return False
        self.weighted_residual += sums
        self.weight += weights
        self.positions += 1
        return True

    def maps(self, extra: tuple[FloatArray, FloatArray] | None = None) -> tuple[FloatArray, FloatArray, FloatArray]:
        """(relative excess, weight, significance) per layer and cell; ``extra`` adds an unfinished position."""
        sums, weights = self.weighted_residual, self.weight
        if extra is not None:
            sums, weights = sums + extra[0], weights + extra[1]
        values = np.divide(sums, weights, out=np.full(sums.shape, np.nan), where=weights > 0.0)
        significance = np.where(weights > 0.0, np.nan_to_num(values) * np.sqrt(weights), np.nan)
        return values, weights, significance
