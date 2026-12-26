"""The gold reference of the story demo: the truth of the scene, for comparison only (T14).

This is the only module of the demo that reads the defects. Its results are shown next to the
reconstruction and used to score it; the mappers never see them (CLAUDE.md section 5 rule 8).

- **Layer gold:** for every map cell of a layer, the areal density (kg/m²) inside the layer's height range
  along a vertical ray, truth minus design. Negative: material is missing (a void, a lighter filling);
  positive: extra material (a steel plate). The truth uses the real meshes (with their cavities) and the
  filler prims with their authored densities, the design the outer boxes with library densities.
- **Moisture gold:** the scene's soil-moisture raster.
- **Defects:** the defect list of the scene generator, with the excess a perfect map would show at each.
- **Detection score:** the significance of the reconstruction over each defect's footprint.
- **Map accuracy (T15):** how well each layer map overlaps the defects of its gold (:func:`map_overlap`), and
  how far the moisture map is from the raster (:func:`moisture_error`; QUESTIONS.md Q60).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_analysis.layers import DesignBox, Layer, design_solids
from cosmic_analysis.mapping import GridSpec
from cosmic_emulator.geometry import NO_SOLID, RayScene
from cosmic_scene.raster import MoistureRaster
from cosmic_scene.scenes import SITE_DEFECTS, Defect
from cosmic_scene.usd import Scene

FloatArray = npt.NDArray[np.float64]

#: Start of the vertical rays below a layer's bottom face.
RAY_START_BELOW_M: Final = 0.5
#: A defect counts as found when the reconstruction over its footprint reaches this significance.
DETECTION_SIGMA: Final = 3.0
TERRAIN_SUFFIX: Final = "/terrain"
#: Smoothing of the layer maps before they are compared with the gold: a box of this many cells on each
#: side, the same as the player's display smoothing (``web/app.js`` SMOOTH_CELLS).
SMOOTH_CELLS: Final = 2
#: The map error leaves out this band along a layer's edges, where rays leaving through the side faces
#: bias the map by a few per cent (``docs/guides/story_demo.md``, "Reading the maps").
EDGE_INSET_M: Final = 1.0
#: A cell belongs to a defect when truth and design differ by more than this areal density (the player
#: draws the gold opaque above the same value).
GOLD_MIN_KG_M2: Final = 4.0
#: Raster samples per moisture-map cell side for the cell means of the moisture gold.
MOISTURE_SAMPLES_PER_SIDE: Final = 10


@dataclass(frozen=True, slots=True)
class DefectScore:
    """Significance of the reconstruction over one defect (signed: + more muons, − fewer)."""

    name: str
    layer: str
    significance: float
    expected_sign: int

    @property
    def found(self) -> bool:
        """Whether the map shows the defect with the right sign at :data:`DETECTION_SIGMA`."""
        return self.expected_sign * self.significance >= DETECTION_SIGMA


def _areal_density(scene: RayScene, xs: FloatArray, ys: FloatArray, low_z: float, high_z: float) -> FloatArray:
    """Σ ρ·L of every solid inside ``low_z``…``high_z`` along vertical rays at (xs, ys)."""
    origins = np.stack([xs, ys, np.full_like(xs, low_z - RAY_START_BELOW_M)], axis=1)
    directions = np.tile([0.0, 0.0, 1.0], (len(xs), 1))
    segments = scene.segments(origins, directions)
    z0 = low_z - RAY_START_BELOW_M
    density = np.array([solid.density_kg_m3 for solid in scene.solids] + [0.0])
    total = np.zeros(len(xs))
    for slot in range(segments.solid.shape[1]):
        used = segments.solid[:, slot] != NO_SOLID
        z_in = z0 + segments.t_in_m[:, slot]
        z_out = z0 + segments.t_out_m[:, slot]
        clipped = np.clip(np.minimum(z_out, high_z) - np.maximum(z_in, low_z), 0.0, None)
        which = np.where(used, segments.solid[:, slot], len(scene.solids))
        total += np.where(used, density[which] * clipped, 0.0)
    return total


def layer_gold(scene: Scene, design: Sequence[DesignBox], layers: Sequence[Layer], grid: GridSpec) -> FloatArray:
    """Truth minus design areal density per layer and cell (kg/m²), shape (layers, nx, ny)."""
    truth = RayScene.from_prims(p for p in scene.geometry if not p.path.endswith(TERRAIN_SUFFIX))
    designed = RayScene(design_solids(design))
    cx, cy = grid.centres()
    xs, ys = cx.ravel(), cy.ravel()
    result = np.zeros((len(layers), grid.nx, grid.ny))
    for index, layer in enumerate(layers):
        low_z, high_z = layer.survey.low_m[2], layer.survey.high_m[2]
        difference = _areal_density(truth, xs, ys, low_z, high_z) - _areal_density(designed, xs, ys, low_z, high_z)
        result[index] = difference.reshape(grid.nx, grid.ny)
    return result


def defects() -> tuple[Defect, ...]:
    """The defects of the story site (truth)."""
    return SITE_DEFECTS


def footprint(grid: GridSpec, defect: Defect) -> npt.NDArray[np.bool_]:
    """Cells whose centre lies inside the defect's horizontal outline."""
    cx, cy = grid.centres()
    half_x, half_y = defect.size_m[0] / 2, defect.size_m[1] / 2
    return (np.abs(cx - defect.centre_m[0]) <= half_x) & (np.abs(cy - defect.centre_m[1]) <= half_y)


def score(
    defect: Defect,
    layers: Sequence[Layer],
    grid: GridSpec,
    *,
    sums: FloatArray,
    weights: FloatArray,
    gold: FloatArray,
) -> DefectScore:
    """Significance of the weighted mean residual over the defect's footprint on its own layer.

    The expected sign is the opposite of the gold's: missing material lets more muons through.
    """
    index = next(i for i, layer in enumerate(layers) if layer.name == defect.structure)
    cells = footprint(grid, defect)
    weight = float(weights[index][cells].sum())
    significance = float(sums[index][cells].sum() / np.sqrt(weight)) if weight > 0.0 else 0.0
    expected_sign = -int(np.sign(gold[index][cells].sum()))
    return DefectScore(defect.name, defect.structure, significance, expected_sign)


def box_sum(values: FloatArray, cells: int = SMOOTH_CELLS) -> FloatArray:
    """Sum over a (2·cells + 1)² box around every cell of an [ix, iy] array; cells outside count as zero."""
    padded = np.pad(values, cells)
    total = np.zeros_like(values, dtype=np.float64)
    nx, ny = values.shape
    for dx in range(2 * cells + 1):
        for dy in range(2 * cells + 1):
            total += padded[dx : dx + nx, dy : dy + ny]
    return total


def layer_mask(layer: Layer, grid: GridSpec, inset_m: float = 0.0) -> npt.NDArray[np.bool_]:
    """Cells whose centre lies inside the layer's horizontal outline shrunk by ``inset_m`` on every side."""
    cx, cy = grid.centres()
    low, high = layer.survey.low_m, layer.survey.high_m
    return (cx >= low[0] + inset_m) & (cx <= high[0] - inset_m) & (cy >= low[1] + inset_m) & (cy <= high[1] - inset_m)


# QUESTION(Q60): overlap (IoU) of the ≥ 3σ cells of the map with the gold's defect cells, sign included.
def map_overlap(sums: FloatArray, weights: FloatArray, gold: FloatArray, mask: npt.NDArray[np.bool_]) -> float:
    """Overlap of what a layer map flags with where the defects really are, inside ``mask``: |M ∩ G| / |M ∪ G|.

    - M, the cells the map flags: the map smoothed like the display (box-summed Σ w·r over box-summed Σ w)
      minus its weighted mean over the mask (the zero of the map is not calibrated), where it reaches
      :data:`DETECTION_SIGMA` standard deviations (σ = 1 / √(box-summed Σ w)), the same threshold that counts
      a defect as found. Each flagged cell carries its sign: + more muons, − fewer.
    - G, the defect cells: where the gold differs from the design by more than :data:`GOLD_MIN_KG_M2`, with
      the sign the map should show (+ where material is missing, − where there is extra).
    - A cell counts in the intersection when it is in both with the same sign; in the union when it is in
      either.

    0 at the start (nothing flagged), 1 when the map flags exactly the defect cells. A layer without any
    defect cell has overlap 1 if the map flags nothing either, else 0.
    """
    summed = box_sum(weights)
    total = float(weights[mask].sum())
    offset = float(sums[mask].sum()) / total if total > 0.0 else 0.0
    measured = summed > 0.0
    value = np.divide(box_sum(sums), summed, out=np.zeros_like(summed), where=measured) - np.where(
        measured, offset, 0.0
    )
    significance = value * np.sqrt(summed)
    flagged = np.where(significance >= DETECTION_SIGMA, 1, np.where(significance <= -DETECTION_SIGMA, -1, 0))[mask]
    defect = np.where(gold <= -GOLD_MIN_KG_M2, 1, np.where(gold >= GOLD_MIN_KG_M2, -1, 0))[mask]
    union = int(np.count_nonzero((flagged != 0) | (defect != 0)))
    if union == 0:
        return 1.0
    return int(np.count_nonzero((flagged == defect) & (flagged != 0))) / union


def moisture_gold(raster: MoistureRaster, grid: GridSpec) -> FloatArray:
    """Mean of the soil-moisture raster over every map cell, shape (nx, ny)."""
    n = MOISTURE_SAMPLES_PER_SIDE
    offsets = (np.arange(n) + 0.5) / n - 0.5
    cx, cy = grid.centres()
    total = np.zeros_like(cx)
    default = float(np.mean(raster.vwc_m3_m3))
    for dx in offsets:
        for dy in offsets:
            xs, ys = cx + dx * grid.cell_m, cy + dy * grid.cell_m
            total += np.vectorize(lambda x, y: raster.value_at(x, y, default))(xs, ys)
    result: FloatArray = total / (n * n)
    return result


def moisture_error(moisture_m3_m3: FloatArray, gold: FloatArray) -> tuple[float, float] | None:
    """(RMS of map − gold over the mapped cells in m³/m³, share of cells mapped), or None before any."""
    mapped = np.isfinite(moisture_m3_m3)
    if not mapped.any():
        return None
    difference = moisture_m3_m3[mapped] - gold[mapped]
    return float(np.sqrt(np.mean(difference * difference))), float(mapped.mean())


def constant_moisture_error(moisture_m3_m3: FloatArray, gold: FloatArray) -> float | None:
    """RMS error of the best constant map over the cells the map covers (the spread of the gold there).

    The baseline for :func:`moisture_error`: a map that knows only the mean moisture of those cells.
    """
    mapped = np.isfinite(moisture_m3_m3)
    if not mapped.any():
        return None
    return float(np.std(gold[mapped]))
