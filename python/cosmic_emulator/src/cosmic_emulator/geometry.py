"""Ray queries against the scene meshes (``docs/physics_models.md`` section 3.1, spec section 6).

A :class:`RayScene` holds one :class:`Solid` per tagged mesh prim in world (``map``) coordinates.
:meth:`RayScene.segments` returns, for each ray, the material segments it crosses:

* a closed mesh is crossed between paired entry and exit points; the hits along the ray are sorted and
  paired, and a ray that starts inside (odd number of hits) starts its first segment at 0 (rule 4);
* an open shell with ``cosmic:shellThickness_m`` contributes its thickness for every crossing,
  divided by the cosine of the angle between ray and surface normal (rule 4);
* overlapping solids are not resolved: each contributes its own segments (scenes should not overlap).

Hits closer than ``DUPLICATE_HIT_M`` along the same ray are merged, so a ray through an edge or vertex
shared by several triangles counts as one crossing. The ray-triangle test is Möller and Trumbore (1997).
Triangles are grouped into chunks of ``CHUNK_TRIANGLES`` with their own bounding boxes, and only the
rays that enter a chunk's box are tested against its triangles.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_scene.usd import GeometryPrim, to_world

FloatArray = npt.NDArray[np.float64]
IntArray = npt.NDArray[np.int64]

#: Hits closer than this along one ray are one crossing (shared edges and vertices).
DUPLICATE_HIT_M: Final = 1.0e-9
#: Determinant below which a ray is treated as parallel to a triangle.
PARALLEL_EPSILON: Final = 1.0e-14
#: Triangles per bounding-box chunk.
CHUNK_TRIANGLES: Final = 48
TRIANGLE_VERTICES: Final = 3
#: Marker of an unused segment slot.
NO_SOLID: Final = -1


@dataclass(frozen=True)
class Solid:
    """One tagged mesh in world coordinates."""

    path: str
    material_id: str
    density_kg_m3: float
    radiation_length_m: float
    shell_thickness_m: float | None
    triangles_m: FloatArray
    """(T, 3, 3) vertices of every triangle, ordered so that consecutive chunks are compact."""
    chunk_low_m: FloatArray
    chunk_high_m: FloatArray

    @property
    def low_m(self) -> FloatArray:
        """Lower corner of the bounding box."""
        result: FloatArray = self.chunk_low_m.min(axis=0)
        return result

    @property
    def high_m(self) -> FloatArray:
        """Upper corner of the bounding box."""
        result: FloatArray = self.chunk_high_m.max(axis=0)
        return result


def make_solid(
    path: str,
    material_id: str,
    *,
    density_kg_m3: float,
    radiation_length_m: float,
    shell_thickness_m: float | None,
    triangles_m: FloatArray,
) -> Solid:
    """Build a solid, ordering its triangles into compact chunks (by centroid, axis of largest extent)."""
    centroids = triangles_m.mean(axis=1)
    order = _spatial_order(centroids, np.arange(len(triangles_m)))
    ordered = triangles_m[order]
    lows, highs = [], []
    for start in range(0, len(ordered), CHUNK_TRIANGLES):
        block = ordered[start : start + CHUNK_TRIANGLES].reshape(-1, 3)
        lows.append(block.min(axis=0))
        highs.append(block.max(axis=0))
    return Solid(
        path,
        material_id,
        density_kg_m3,
        radiation_length_m,
        shell_thickness_m,
        ordered,
        np.array(lows),
        np.array(highs),
    )


def _spatial_order(centroids: FloatArray, indices: IntArray) -> IntArray:
    """Recursive median split along the axis of largest extent (a simple bounding-volume ordering)."""
    if len(indices) <= CHUNK_TRIANGLES:
        return indices
    points = centroids[indices]
    axis = int(np.argmax(points.max(axis=0) - points.min(axis=0)))
    ranked = indices[np.argsort(points[:, axis], kind="stable")]
    half = (len(ranked) // (2 * CHUNK_TRIANGLES) or 1) * CHUNK_TRIANGLES
    return np.concatenate([_spatial_order(centroids, ranked[:half]), _spatial_order(centroids, ranked[half:])])


def solid_from_prim(prim: GeometryPrim, local_to_world: FloatArray | None = None) -> Solid | None:
    """Return the solid of a tagged mesh prim (``None`` for untagged prims or unreadable meshes).

    ``local_to_world`` places prims of a separately loaded asset (a pod) into the scene.
    """
    if prim.material is None or prim.mesh_problem is not None or len(prim.faces) == 0:
        return None
    vertices = prim.vertices_m if local_to_world is None else to_world(prim.vertices_m, local_to_world)
    return make_solid(
        prim.path,
        prim.material.material_id,
        density_kg_m3=prim.material.density_kg_m3,
        radiation_length_m=prim.material.radiation_length_m,
        shell_thickness_m=prim.shell_thickness_m,
        triangles_m=vertices[prim.faces.reshape(-1, TRIANGLE_VERTICES)],
    )


def placed(solid: Solid, local_to_world: FloatArray, path: str) -> Solid:
    """Return a copy of a solid transformed by a row-vector matrix (chunk order is kept)."""
    triangles = to_world(solid.triangles_m.reshape(-1, 3), local_to_world).reshape(solid.triangles_m.shape)
    lows, highs = [], []
    for start in range(0, len(triangles), CHUNK_TRIANGLES):
        block = triangles[start : start + CHUNK_TRIANGLES].reshape(-1, 3)
        lows.append(block.min(axis=0))
        highs.append(block.max(axis=0))
    return Solid(
        path,
        solid.material_id,
        solid.density_kg_m3,
        solid.radiation_length_m,
        solid.shell_thickness_m,
        triangles,
        np.array(lows),
        np.array(highs),
    )


@dataclass(frozen=True)
class Segments:
    """Material segments along N rays, sorted by entry parameter; unused slots have solid −1."""

    t_in_m: FloatArray
    t_out_m: FloatArray
    solid: IntArray
    t_top_m: FloatArray
    """Where each ray leaves the bounding box of the scene (0 if it never is inside it)."""


def box_exit(origins: FloatArray, directions: FloatArray, low: FloatArray, high: FloatArray) -> FloatArray:
    """Exit parameters (N, B) of rays from boxes, or −inf where a ray misses a box (t ≥ 0 only).

    ``low`` and ``high`` are (B, 3).
    """
    with np.errstate(divide="ignore", invalid="ignore"):
        inverse = 1.0 / directions
        t1 = (low[np.newaxis] - origins[:, np.newaxis]) * inverse[:, np.newaxis]
        t2 = (high[np.newaxis] - origins[:, np.newaxis]) * inverse[:, np.newaxis]
    parallel = (directions == 0.0)[:, np.newaxis, :]
    inside = (origins[:, np.newaxis] >= low[np.newaxis]) & (origins[:, np.newaxis] <= high[np.newaxis])
    lo = np.where(parallel, np.where(inside, -np.inf, np.inf), np.minimum(t1, t2))
    hi = np.where(parallel, np.where(inside, np.inf, -np.inf), np.maximum(t1, t2))
    t_enter = np.maximum(np.max(lo, axis=2), 0.0)
    t_exit = np.min(hi, axis=2)
    return np.where(t_exit >= t_enter, t_exit, -np.inf)


def triangle_hits(origins: FloatArray, directions: FloatArray, triangles: FloatArray) -> tuple[FloatArray, FloatArray]:
    """Möller-Trumbore: hit parameters (N, T) (inf where no hit with t > 0) and |cos| to the normal."""
    v0, v1, v2 = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    edge1, edge2 = v1 - v0, v2 - v0
    pvec = np.cross(directions[:, np.newaxis, :], edge2[np.newaxis, :, :])
    det = np.einsum("tk,ntk->nt", edge1, pvec)
    valid = np.abs(det) > PARALLEL_EPSILON
    inv_det = np.where(valid, 1.0 / np.where(valid, det, 1.0), 0.0)
    tvec = origins[:, np.newaxis, :] - v0[np.newaxis, :, :]
    u = np.einsum("ntk,ntk->nt", tvec, pvec) * inv_det
    qvec = np.cross(tvec, edge1[np.newaxis, :, :])
    v = np.einsum("nk,ntk->nt", directions, qvec) * inv_det
    t = np.einsum("tk,ntk->nt", edge2, qvec) * inv_det
    hit = valid & (u >= 0.0) & (v >= 0.0) & (u + v <= 1.0) & (t > 0.0)
    normal = np.cross(edge1, edge2)
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    cosine = np.abs(directions @ normal.T)
    return np.where(hit, t, np.inf), cosine


def ragged_to_matrix(rows: IntArray, values: FloatArray, extra: FloatArray, n: int) -> tuple[FloatArray, FloatArray]:
    """Group (row, value) pairs into an (n, width) matrix sorted per row, padded with inf."""
    if len(rows) == 0:
        return np.full((n, 0), np.inf), np.zeros((n, 0))
    order = np.lexsort((values, rows))
    rows, values, extra = rows[order], values[order], extra[order]
    counts = np.bincount(rows, minlength=n)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    position = np.arange(len(rows)) - starts[rows]
    width = int(counts.max())
    matrix = np.full((n, width), np.inf)
    other = np.zeros((n, width))
    matrix[rows, position] = values
    other[rows, position] = extra
    return matrix, other


def merge_duplicates(hits: FloatArray, extra: FloatArray) -> tuple[FloatArray, FloatArray]:
    """Drop hits closer than DUPLICATE_HIT_M to the previous one on the same row (rows sorted)."""
    if hits.shape[1] <= 1:
        return hits, extra
    duplicate = np.zeros_like(hits, dtype=bool)
    with np.errstate(invalid="ignore"):  # inf - inf between unused slots
        duplicate[:, 1:] = np.diff(hits, axis=1) < DUPLICATE_HIT_M
    kept = np.where(duplicate & np.isfinite(hits), np.inf, hits)
    order = np.argsort(kept, axis=1, kind="stable")
    return np.take_along_axis(kept, order, axis=1), np.take_along_axis(extra, order, axis=1)


def _closed_intervals(hits: FloatArray) -> tuple[FloatArray, FloatArray]:
    """Pair sorted unique hits into (entry, exit) intervals; odd counts start inside at 0."""
    counts = np.sum(np.isfinite(hits), axis=1)
    odd = counts % 2 == 1
    padded = np.concatenate([np.full((len(hits), 1), np.inf), hits], axis=1)
    padded[odd, 0] = 0.0
    padded = np.sort(padded, axis=1)
    if padded.shape[1] % 2 == 1:
        padded = np.concatenate([padded, np.full((len(hits), 1), np.inf)], axis=1)
    t_in, t_out = padded[:, 0::2], padded[:, 1::2]
    used = np.isfinite(t_in) & np.isfinite(t_out)
    return np.where(used, t_in, np.inf), np.where(used, t_out, np.inf)


class RayScene:
    """The solids of a scene with ray queries."""

    def __init__(self, solids: Sequence[Solid]) -> None:
        """Store the solids and their bounding boxes."""
        self.solids: tuple[Solid, ...] = tuple(solids)
        if self.solids:
            self.solid_low_m = np.array([solid.low_m for solid in self.solids])
            self.solid_high_m = np.array([solid.high_m for solid in self.solids])
            self.low_m = self.solid_low_m.min(axis=0)
            self.high_m = self.solid_high_m.max(axis=0)
        else:
            self.solid_low_m = self.solid_high_m = np.zeros((0, 3))
            self.low_m = self.high_m = np.zeros(3)

    @classmethod
    def from_prims(cls, prims: Iterable[GeometryPrim], local_to_world: FloatArray | None = None) -> RayScene:
        """Build a scene from mesh prims (untagged prims are skipped; the caller warns about them)."""
        solids = [solid_from_prim(prim, local_to_world) for prim in prims]
        return cls([solid for solid in solids if solid is not None])

    def segments(self, origins_m: FloatArray, directions: FloatArray) -> Segments:
        """Return the material segments along rays starting at ``origins_m`` with unit ``directions``."""
        n = len(origins_m)
        hits: dict[int, tuple[FloatArray, FloatArray]] = {}
        if self.solids and n:
            solid_exit = box_exit(origins_m, directions, self.solid_low_m, self.solid_high_m)
            for index in np.flatnonzero(np.any(np.isfinite(solid_exit), axis=0)):
                candidates = np.flatnonzero(np.isfinite(solid_exit[:, index]))
                matrix, cosine = self._hits(self.solids[index], origins_m[candidates], directions[candidates])
                full = np.full((n, matrix.shape[1]), np.inf)
                full_cos = np.zeros((n, matrix.shape[1]))
                full[candidates], full_cos[candidates] = matrix, cosine
                hits[int(index)] = (full, full_cos)
        return self.assemble(origins_m, directions, hits)

    def assemble(
        self, origins_m: FloatArray, directions: FloatArray, hits: dict[int, tuple[FloatArray, FloatArray]]
    ) -> Segments:
        """Turn the sorted, merged hits of each solid into segments (shared by every backend).

        Args:
            origins_m: (N, 3) ray origins.
            directions: (N, 3) unit directions.
            hits: by solid index, the (N, width) hit parameters sorted per row (inf padded, duplicates
                merged as by :func:`merge_duplicates`) and the |cos| to the surface normal at each hit.
        """
        n = len(origins_m)
        if not self.solids or n == 0:
            empty = np.zeros((n, 0))
            return Segments(empty, empty, np.zeros((n, 0), dtype=np.int64), np.zeros(n))
        ins: list[FloatArray] = []
        outs: list[FloatArray] = []
        owners: list[IntArray] = []
        for index in sorted(hits):
            matrix, cosine = hits[index]
            t_in, t_out = self._intervals(self.solids[index], matrix, cosine)
            if t_in.shape[1] == 0:
                continue
            ins.append(t_in)
            outs.append(t_out)
            owners.append(np.full((n, t_in.shape[1]), index, dtype=np.int64))
        top = box_exit(origins_m, directions, self.low_m[np.newaxis], self.high_m[np.newaxis])[:, 0]
        top = np.where(np.isfinite(top), top, 0.0)
        if not ins:
            empty = np.zeros((n, 0))
            return Segments(empty, empty, np.zeros((n, 0), dtype=np.int64), top)
        all_in = np.concatenate(ins, axis=1)
        all_out = np.concatenate(outs, axis=1)
        all_owner = np.concatenate(owners, axis=1)
        order = np.argsort(all_in, axis=1, kind="stable")
        all_in = np.take_along_axis(all_in, order, axis=1)
        all_out = np.take_along_axis(all_out, order, axis=1)
        all_owner = np.take_along_axis(all_owner, order, axis=1)
        unused = ~np.isfinite(all_in)
        width = int(np.max(np.sum(~unused, axis=1)))
        return Segments(
            np.where(unused, 0.0, all_in)[:, :width],
            np.where(unused, 0.0, all_out)[:, :width],
            np.where(unused, NO_SOLID, all_owner)[:, :width],
            top,
        )

    @staticmethod
    def _hits(solid: Solid, origins: FloatArray, directions: FloatArray) -> tuple[FloatArray, FloatArray]:
        """All hits of rays with a solid as an (N, width) sorted matrix, with |cos| to the normal."""
        chunk_exit = box_exit(origins, directions, solid.chunk_low_m, solid.chunk_high_m)
        rows_list: list[IntArray] = []
        t_list: list[FloatArray] = []
        cos_list: list[FloatArray] = []
        for chunk in np.flatnonzero(np.any(np.isfinite(chunk_exit), axis=0)):
            rays = np.flatnonzero(np.isfinite(chunk_exit[:, chunk]))
            start = chunk * CHUNK_TRIANGLES
            triangles = solid.triangles_m[start : start + CHUNK_TRIANGLES]
            hits, cosine = triangle_hits(origins[rays], directions[rays], triangles)
            ray_index, triangle_index = np.nonzero(np.isfinite(hits))
            rows_list.append(rays[ray_index])
            t_list.append(hits[ray_index, triangle_index])
            cos_list.append(cosine[ray_index, triangle_index])
        rows = np.concatenate(rows_list) if rows_list else np.zeros(0, dtype=np.int64)
        values = np.concatenate(t_list) if t_list else np.zeros(0)
        cosines = np.concatenate(cos_list) if cos_list else np.zeros(0)
        matrix, cos_matrix = ragged_to_matrix(rows, values, cosines, len(origins))
        return merge_duplicates(matrix, cos_matrix)

    @staticmethod
    def _intervals(solid: Solid, hits: FloatArray, cosine: FloatArray) -> tuple[FloatArray, FloatArray]:
        if solid.shell_thickness_m is None:
            return _closed_intervals(hits)
        length = solid.shell_thickness_m / np.maximum(cosine, PARALLEL_EPSILON)
        return hits, np.where(np.isfinite(hits), hits + length, np.inf)

    def first_hit_m(self, origins_m: FloatArray, directions: FloatArray, paths: set[str]) -> FloatArray:
        """Return the distance to the first surface of the named solids along each ray (inf if none)."""
        best = np.full(len(origins_m), np.inf)
        for solid in self.solids:
            if solid.path in paths:
                hits, _ = self._hits(solid, origins_m, directions)
                if hits.shape[1]:
                    best = np.minimum(best, hits[:, 0])
        return best
