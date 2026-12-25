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
from cosmic_scene.scenes import SITE_DEFECTS, Defect
from cosmic_scene.usd import Scene

FloatArray = npt.NDArray[np.float64]

#: Start of the vertical rays below a layer's bottom face.
RAY_START_BELOW_M: Final = 0.5
#: A defect counts as found when the reconstruction over its footprint reaches this significance.
DETECTION_SIGMA: Final = 3.0
TERRAIN_SUFFIX: Final = "/terrain"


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
