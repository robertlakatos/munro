"""Candidate positions and v-fold coverage (T08 deliverable 1).

**Site model.** The site is reduced to a horizontal floor at height ``floor_z_m`` and three parts:
- **overhead structure**: the scene prims whose lowest point is above the pod, i.e. higher than the pod
  height over the floor (slab, bridge deck). These are the parts to image.
- **obstacles**: the other prims that reach into the pod's height range (columns, abutments, people). A
  pod may not stand where its foot circle, enlarged by a clearance, meets the axis-aligned bounding box
  of an obstacle. The boxes are conservative: they never allow a position inside an obstacle.
- **free floor**: everything else inside the planning area (the terrain extent if the scene has one).
  An occupancy grid (:class:`FloorMap`) can replace the scene's obstacles.

**Field of view.** A pod sees the structure within the cone of half-angle θ_max around its axis. At the
height h of the structure above the muon detector, that is a disc of radius r = h·tan θ_max and area
a = π r² (task card T08). h is measured from ``<p>muon_detector_link`` (spec section 3).

**Coverage.** The structure footprint is divided into target cells. A candidate position covers a cell
when the cell centre lies within r of it. Greedy set cover picks candidates until every cell is
covered by at least v positions ("v-fold"). Each step takes the candidate that covers the most cells
still short of v, and ties go to the lower candidate index, so the result is deterministic. Greedy set
cover is the classical approximation of the NP-hard minimum (Chvátal 1979); it is not claimed to be
optimal.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_core.frames import CAPSULE_FOOTPRINT, MUON_DETECTOR_LINK, translation_m
from cosmic_scene.usd import Scene

FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]

#: Pod dimensions (spec section 4, ADR-0004): 0.50 m shell diameter, 0.825 m total height.
POD_RADIUS_M: Final = 0.25
POD_HEIGHT_M: Final = 0.825
#: Height of the muon detector reference frame above the pod foot (spec section 3).
DETECTOR_HEIGHT_M: Final = translation_m(MUON_DETECTOR_LINK, CAPSULE_FOOTPRINT)[2]
XY: Final = 2


class CoverageError(ValueError):
    """The site cannot be covered with the given parameters."""


@dataclass(frozen=True)
class Box:
    """An axis-aligned box in ``map`` (metres)."""

    low_m: tuple[float, float, float]
    high_m: tuple[float, float, float]


@dataclass(frozen=True)
class FloorMap:
    """2D occupancy grid of the floor: ``free[i, j]`` is the cell with centre ``origin + (j + ½, i + ½)·res``."""

    origin_m: tuple[float, float]
    resolution_m: float
    free: BoolArray

    def is_free(self, points_xy: FloatArray) -> BoolArray:
        """Whether each point lies in a free cell (points outside the grid are not free)."""
        j = np.floor((points_xy[:, 0] - self.origin_m[0]) / self.resolution_m).astype(np.int64)
        i = np.floor((points_xy[:, 1] - self.origin_m[1]) / self.resolution_m).astype(np.int64)
        rows, columns = self.free.shape
        inside = (i >= 0) & (i < rows) & (j >= 0) & (j < columns)
        result = np.zeros(len(points_xy), dtype=np.bool_)
        result[inside] = self.free[i[inside], j[inside]]
        return result


def read_floor_map(path: Path) -> FloorMap:
    """Read an occupancy grid from ``.npz`` with arrays ``free`` (bool, rows along +Y), ``origin_m``, ``resolution_m``.

    Raises:
        ValueError: if an array is missing or malformed.
    """
    with np.load(path) as data:
        try:
            free = np.asarray(data["free"], dtype=np.bool_)
            origin = np.asarray(data["origin_m"], dtype=np.float64)
            resolution = float(np.asarray(data["resolution_m"]))
        except KeyError as error:
            raise ValueError(f"{path}: missing array {error}") from error
    if free.ndim != XY or origin.shape != (XY,) or not resolution > 0.0:
        raise ValueError(f"{path}: free must be 2D, origin_m a pair and resolution_m > 0")
    return FloorMap((float(origin[0]), float(origin[1])), resolution, free)


@dataclass(frozen=True)
class Site:
    """The planning view of a scene."""

    floor_z_m: float
    area_low_m: tuple[float, float]
    area_high_m: tuple[float, float]
    structures: tuple[Box, ...]
    obstacles: tuple[Box, ...]

    @property
    def structure_height_m(self) -> float:
        """Height h of the lowest structure face above the muon detector of a pod on the floor."""
        return min(box.low_m[2] for box in self.structures) - self.floor_z_m - DETECTOR_HEIGHT_M


def _box(vertices: FloatArray) -> Box:
    low, high = vertices.min(axis=0), vertices.max(axis=0)
    return Box((float(low[0]), float(low[1]), float(low[2])), (float(high[0]), float(high[1]), float(high[2])))


# QUESTION(Q40): structure = prims above the pod height; obstacles = the rest within the pod height.
def site_from_scene(scene: Scene, *, floor_z_m: float = 0.0) -> Site:
    """Split a scene into overhead structure and obstacles (module docstring).

    Raises:
        CoverageError: if the scene has no overhead structure.
    """
    terrain_paths = {terrain.path for terrain in scene.terrains}
    structures, obstacles = [], []
    for prim in scene.geometry:
        if prim.path in terrain_paths or len(prim.vertices_m) == 0:
            continue
        box = _box(prim.vertices_m)
        if box.low_m[2] >= floor_z_m + POD_HEIGHT_M:
            structures.append(box)
        elif box.high_m[2] > floor_z_m:
            obstacles.append(box)
    if not structures:
        raise CoverageError(f"{scene.path}: no overhead structure above {POD_HEIGHT_M} m to image")
    terrain_boxes = [_box(prim.vertices_m) for prim in scene.geometry if prim.path in terrain_paths]
    if terrain_boxes:
        low = (min(b.low_m[0] for b in terrain_boxes), min(b.low_m[1] for b in terrain_boxes))
        high = (max(b.high_m[0] for b in terrain_boxes), max(b.high_m[1] for b in terrain_boxes))
    else:
        low = (-math.inf, -math.inf)
        high = (math.inf, math.inf)
    return Site(floor_z_m, low, high, tuple(structures), tuple(obstacles))


def view_radius_m(structure_height_m: float, theta_max_rad: float) -> float:
    """Radius r = h·tan θ_max of the field of view at the structure (task card T08).

    Raises:
        CoverageError: if the structure is not above the detector or θ_max is not in (0, π/2).
    """
    if structure_height_m <= 0.0:
        raise CoverageError(f"structure {structure_height_m:.3f} m above the detector: it must be above it")
    if not 0.0 < theta_max_rad < math.pi / 2.0:
        raise CoverageError("theta_max must be between 0 and 90 degrees")
    return structure_height_m * math.tan(theta_max_rad)


def _grid(low: tuple[float, float], high: tuple[float, float], spacing_m: float) -> FloatArray:
    """Points ``low + (i + ½)·spacing`` inside the rectangle (cell centres)."""
    nx = max(1, math.ceil((high[0] - low[0]) / spacing_m - 1e-9))
    ny = max(1, math.ceil((high[1] - low[1]) / spacing_m - 1e-9))
    xs = low[0] + (np.arange(nx) + 0.5) * (high[0] - low[0]) / nx
    ys = low[1] + (np.arange(ny) + 0.5) * (high[1] - low[1]) / ny
    x, y = np.meshgrid(xs, ys)
    return np.stack([x.ravel(), y.ravel()], axis=1)


def target_cells(site: Site, cell_m: float) -> FloatArray:
    """Centres of the target cells: a grid over each structure footprint, duplicates removed."""
    cells = [_grid(box.low_m[:2], box.high_m[:2], cell_m) for box in site.structures]
    merged = np.unique(np.round(np.concatenate(cells), 9), axis=0)
    result: FloatArray = merged
    return result


def candidate_positions(
    site: Site,
    radius_m: float,
    spacing_m: float,
    *,
    clearance_m: float,
    floor_map: FloorMap | None = None,
) -> FloatArray:
    """Free grid positions within ``radius_m`` of the structure footprint and inside the site area."""
    low = (
        max(site.area_low_m[0], min(b.low_m[0] for b in site.structures) - radius_m),
        max(site.area_low_m[1], min(b.low_m[1] for b in site.structures) - radius_m),
    )
    high = (
        min(site.area_high_m[0], max(b.high_m[0] for b in site.structures) + radius_m),
        min(site.area_high_m[1], max(b.high_m[1] for b in site.structures) + radius_m),
    )
    points = _grid(low, high, spacing_m)
    keep = np.ones(len(points), dtype=np.bool_)
    margin = POD_RADIUS_M + clearance_m
    for box in site.obstacles:
        dx = np.maximum(np.maximum(box.low_m[0] - points[:, 0], points[:, 0] - box.high_m[0]), 0.0)
        dy = np.maximum(np.maximum(box.low_m[1] - points[:, 1], points[:, 1] - box.high_m[1]), 0.0)
        keep &= np.hypot(dx, dy) > margin
    if floor_map is not None:
        keep &= floor_map.is_free(points)
    result: FloatArray = points[keep]
    return result


def greedy_cover(candidates: FloatArray, cells: FloatArray, radius_m: float, fold: int) -> list[int]:
    """Indices of the candidates chosen for ``fold``-fold coverage, in the order they were chosen.

    Raises:
        CoverageError: if some cell cannot be covered ``fold`` times.
    """
    if fold < 1:
        raise CoverageError("the coverage fold must be at least 1")
    covers = np.hypot(cells[:, np.newaxis, 0] - candidates[:, 0], cells[:, np.newaxis, 1] - candidates[:, 1])
    covers_matrix: BoolArray = covers <= radius_m
    deficit = np.full(len(cells), fold, dtype=np.int64)
    available = np.ones(len(candidates), dtype=np.bool_)
    chosen: list[int] = []
    while np.any(deficit > 0):
        gain = np.where(available, covers_matrix[deficit > 0].sum(axis=0), -1)
        best = int(np.argmax(gain))
        if gain[best] <= 0:
            short = int(np.sum(deficit > 0))
            raise CoverageError(f"{short} of {len(cells)} target cells cannot be covered {fold} times")
        chosen.append(best)
        available[best] = False
        deficit -= covers_matrix[:, best]
    return chosen


@dataclass(frozen=True)
class Coverage:
    """Result of the coverage step."""

    positions_m: FloatArray
    cells_m: FloatArray
    radius_m: float
    structure_height_m: float
    fold: int
    candidates: int


def plan_coverage(
    site: Site,
    *,
    theta_max_rad: float,
    fold: int,
    spacing_m: float,
    cell_m: float,
    clearance_m: float,
    floor_map: FloorMap | None = None,
) -> Coverage:
    """Candidate grid, target cells and greedy ``fold``-fold cover of a site.

    Raises:
        CoverageError: if the site cannot be covered.
    """
    if spacing_m <= 0.0 or cell_m <= 0.0 or clearance_m < 0.0:
        raise CoverageError("spacing and cell size must be > 0, clearance >= 0")
    height = site.structure_height_m
    radius = view_radius_m(height, theta_max_rad)
    candidates = candidate_positions(site, radius, spacing_m, clearance_m=clearance_m, floor_map=floor_map)
    cells = target_cells(site, cell_m)
    chosen = greedy_cover(candidates, cells, radius, fold) if len(candidates) else _no_candidates()
    return Coverage(candidates[chosen], cells, radius, height, fold, len(candidates))


def _no_candidates() -> list[int]:
    raise CoverageError("no free candidate position near the structure")


def coverage_counts(positions_m: FloatArray, cells_m: FloatArray, radius_m: float) -> npt.NDArray[np.int64]:
    """How many positions see each cell."""
    distance = np.hypot(cells_m[:, np.newaxis, 0] - positions_m[:, 0], cells_m[:, np.newaxis, 1] - positions_m[:, 1])
    result: npt.NDArray[np.int64] = np.sum(distance <= radius_m, axis=1)
    return result


def as_points(rows: Sequence[Sequence[float]]) -> FloatArray:
    """(N, 2) array of points."""
    return np.asarray(rows, dtype=np.float64).reshape(-1, XY)
