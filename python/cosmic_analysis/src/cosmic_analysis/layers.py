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

**Residuals.** A smooth correction ln(N / N_design) = a + b (sec θ − 1) + c ln T_design is fitted by
weighted least squares (weights = counts) over **all positions at once**. a is the flux normalisation, b the
smooth angular approximations of the expectation (QUESTIONS.md Q50) and c a model error that grows with the
design's own attenuation (range tables, spectrum shape); all three belong to the telescope and the site, not
to one position. Fitting them per position would absorb any defect large enough to change a position's
total counts or its angular shape: in the story recording, honeycombed concrete of 2 m × 2 m raised the
total counts of the pod beneath it by 0.75 %, and the per-position fit hid two thirds of it (Q56). The
residual N / (N_design · fit) − 1 is the local excess (more muons than the design lets through: missing
material) or deficit (extra material).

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


def _sec_minus_one() -> FloatArray:
    di, dj = _offsets()
    result: FloatArray = np.sqrt(1.0 + (np.hypot(di, dj) * BAR_WIDTH_M / SEPARATION_M) ** 2) - 1.0
    return result


#: Parameters of the correction model ln(N / N_design) = a + b (sec θ − 1) + c ln T_design.
FIT_PARAMETERS: Final = 3


@dataclass(frozen=True, slots=True)
class PositionData:
    """One measurement position against the design: its counts, expectation and ray crossings per layer.

    Only offsets with at least ``min_expected`` expected counts are kept (``valid``); the fit uses those
    with counts as well (``usable``, the logarithm needs them).
    """

    counts: FloatArray
    expected: FloatArray
    features: FloatArray
    """(cells, 3): 1, sec θ − 1 and ln T_design of every kept offset."""
    usable: BoolArray
    crossings: tuple[tuple[FloatArray, FloatArray, BoolArray], ...]
    """Per layer: x and y of every kept offset's central ray at the layer plane, and whether it is inside."""

    def normal_equations(self) -> tuple[FloatArray, FloatArray]:
        """XᵀWX and XᵀWy of the position's usable offsets (W = counts, y = ln N/N_design)."""
        w = self.counts[self.usable]
        x = self.features[self.usable]
        y = np.log(w / self.expected[self.usable])
        return x.T @ (x * w[:, None]), x.T @ (w * y)

    def corrected(self, coefficients: FloatArray) -> FloatArray:
        """Expected counts with the shared correction applied."""
        result: FloatArray = self.expected * np.exp(self.features @ coefficients)
        return result


def position_data(
    histogram: TransmissionHistogram,
    ratio: FloatArray,
    min_expected: float,
    *,
    slopes_xy: tuple[FloatArray, FloatArray],
    telescope_xyz_m: tuple[float, float, float],
    layers: Sequence[Layer],
) -> PositionData | None:
    """Counts against the design at one position, or None if too few offsets can be fitted."""
    expected = histogram.expected_rate_hz * histogram.exposure_s * ratio
    counts = histogram.counts.astype(np.float64)
    valid = (expected >= min_expected) & (ratio > 0.0)
    usable = valid & (counts > 0)
    if int(usable.sum()) < MIN_FIT_CELLS:
        return None
    x0, y0, z0 = telescope_xyz_m
    crossings = []
    for layer in layers:
        height = layer.survey.height_m - z0
        x = x0 + slopes_xy[0][valid] * height
        y = y0 + slopes_xy[1][valid] * height
        inside = layer.survey.contains_xy(x, y) & (height > 0.0)
        crossings.append((x, y, inside))
    features = np.column_stack([np.ones(int(valid.sum())), _sec_minus_one()[valid], np.log(ratio[valid])])
    return PositionData(counts[valid], expected[valid], features, usable[valid], tuple(crossings))


def shared_fit(positions: Sequence[PositionData]) -> FloatArray:
    """Coefficients (a, b, c) fitted over every position at once (weighted least squares, module docstring).

    Parameters the data cannot determine (for example c when no ray crossed a structure) stay at zero.
    """
    xtwx = np.zeros((FIT_PARAMETERS, FIT_PARAMETERS))
    xtwy = np.zeros(FIT_PARAMETERS)
    for position in positions:
        matrix, vector = position.normal_equations()
        xtwx += matrix
        xtwy += vector
    coefficients, *_ = np.linalg.lstsq(xtwx, xtwy, rcond=None)
    result: FloatArray = np.asarray(coefficients, dtype=np.float64)
    return result


@dataclass
class LayeredDensityMapper:
    """Back-projected residuals of all measurement positions on one plane per imaged structure."""

    grid: GridSpec
    layers: tuple[Layer, ...]
    expectation: DesignExpectation
    min_expected: float
    min_exposure_s: float = MIN_POSITION_EXPOSURE_S
    finished: list[PositionData] = field(default_factory=list)

    @property
    def positions(self) -> int:
        """Finished measurement positions in the map."""
        return len(self.finished)

    def measure(
        self, telescope_xyz_m: tuple[float, float, float], yaw_rad: float, histogram: TransmissionHistogram
    ) -> PositionData | None:
        """One position's data if it saw any layer from below and has enough counts; nothing is added."""
        if not any(layer.survey.height_m > telescope_xyz_m[2] for layer in self.layers):
            return None
        ratio = self.expectation.ratio(telescope_xyz_m, yaw_rad)
        data = position_data(
            histogram,
            ratio,
            self.min_expected,
            slopes_xy=offset_slopes(yaw_rad),
            telescope_xyz_m=telescope_xyz_m,
            layers=self.layers,
        )
        if data is None or not any(inside.any() for _, _, inside in data.crossings):
            return None
        return data

    def add(
        self, telescope_xyz_m: tuple[float, float, float], yaw_rad: float, histogram: TransmissionHistogram
    ) -> bool:
        """Add a finished measurement position; False if it was too short or saw no layer."""
        if histogram.exposure_s < self.min_exposure_s:
            return False
        data = self.measure(telescope_xyz_m, yaw_rad, histogram)
        if data is None:
            return False
        self.finished.append(data)
        return True

    def parts(self, extra: Sequence[PositionData] = ()) -> tuple[FloatArray, FloatArray]:
        """(Σ weight·residual, Σ weight) per layer and cell, with ``extra`` unfinished positions included.

        The correction is fitted over every position at once, then each position's residual counts
        N − N_corrected (weight N_corrected) are splatted where its rays cross each layer.
        """
        positions = [*self.finished, *extra]
        shape = (len(self.layers), self.grid.nx, self.grid.ny)
        sums, weights = np.zeros(shape), np.zeros(shape)
        if not positions:
            return sums, weights
        coefficients = shared_fit(positions)
        for position in positions:
            corrected = position.corrected(coefficients)
            excess = position.counts - corrected
            for index, (x, y, inside) in enumerate(position.crossings):
                if inside.any():
                    splat(self.grid, x[inside], y[inside], excess[inside], sums[index])
                    splat(self.grid, x[inside], y[inside], corrected[inside], weights[index])
        return sums, weights

    def maps(self, extra: Sequence[PositionData] = ()) -> tuple[FloatArray, FloatArray, FloatArray]:
        """(relative excess, weight, significance) per layer and cell (module docstring)."""
        sums, weights = self.parts(extra)
        values = np.divide(sums, weights, out=np.full(sums.shape, np.nan), where=weights > 0.0)
        significance = np.where(weights > 0.0, np.nan_to_num(values) * np.sqrt(weights), np.nan)
        return values, weights, significance
