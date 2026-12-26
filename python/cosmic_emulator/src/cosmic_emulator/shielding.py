"""Shielding of the neutron-producing cosmic-ray flux by structures above the soil (``docs/physics_models.md`` §4.8).

The fast neutrons that cosmic-ray neutron sensing counts are produced in the soil by the high-energy
nucleon flux arriving from the sky. A structure above a soil point (a bridge deck, a garage roof) absorbs
part of that flux, so the soil beneath it produces fewer neutrons. Following the treatment of geometric
shielding in cosmogenic-nuclide dating:

* the flux per solid angle is I(e) ∝ sin^m(e) at elevation e, with m = 2.3, and the production rate
  follows the flux (Dunne, Elmore and Muzikar 1999, Geomorphology 27, 3-11); the fraction of the flux
  arriving below elevation e is then sin^(m+1)(e), the (sin θ)^3.3 of Balco's CRONUS-Earth calculator
  (``skyline.m``, 2007);
* the flux through a solid of mass thickness X along the direction of arrival falls as exp(−X/Λ), with the
  spallation attenuation length Λ = 160 g/cm² of rock (Gosse and Phillips 2001, Quaternary Science Reviews
  20, 1475-1560; Balco et al. 2008, Quaternary Geochronology 3, 174-195).

The local shielding factor of a soil point is S = ∫ I(e) exp(−X(e, φ)/Λ) dΩ / ∫ I(e) dΩ. It is evaluated on
``ELEVATION_CELLS`` cells of equal flux share (cell edges e_j = arcsin((j/J)^(1/(m+1))), direction at the
middle of each cell's share; proven in ``formal/Physics/Shielding.lean``) times ``AZIMUTH_SECTORS`` equal
sectors, so S is the plain mean of exp(−X/Λ) over the directions. S is tabulated on a raster around the
solids (:func:`shielding_raster`) and interpolated bilinearly; outside it S = 1, which neglects at most the
flux below the elevation at which the solids appear from the raster edge (``RASTER_MARGIN_M``).

The ray queries use :meth:`RayScene.segments`, the same on every backend, so a shielded scene gives the
same neutron rates on the reference and the Warp backend (T09).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_emulator import transport
from cosmic_emulator.geometry import RayScene, Solid

FloatArray = npt.NDArray[np.float64]

#: Exponent m of the angular distribution I(e) ∝ sin^m(e) (Dunne et al. 1999; Balco 2007).
ELEVATION_EXPONENT: Final = 2.3
#: Spallation attenuation length of rock (Gosse and Phillips 2001; Balco et al. 2008).
ATTENUATION_LENGTH_G_CM2: Final = 160.0
KG_M2_PER_G_CM2: Final = 10.0
ATTENUATION_LENGTH_KG_M2: Final = ATTENUATION_LENGTH_G_CM2 * KG_M2_PER_G_CM2
#: Direction quadrature: cells of equal flux share in elevation times equal azimuth sectors. Against a 64 × 128
#: quadrature, S differs by at most 2.5 % (beside an abutment edge) and mostly by under 1 % at the story site.
ELEVATION_CELLS: Final = 16
AZIMUTH_SECTORS: Final = 32
#: Raster of the shielding factor: node spacing, and the margin around the solids' footprint. From the raster
#: edge a solid of height H appears below the elevation atan(H / margin): with H = 6.8 m (the story bridge
#: deck) and 25 m, that is 15°, and the flux below it is sin^3.3(15°) = 1.2 % of the total, of which only the
#: azimuths the solid covers are shielded.
RASTER_CELL_M: Final = 1.0
RASTER_MARGIN_M: Final = 25.0
#: Rays start this far above the ground, so they do not hit the terrain surface they start on.
RAY_START_OFFSET_M: Final = 1.0e-3
#: The ground is searched downward from this height above the highest solid.
GROUND_SEARCH_ABOVE_M: Final = 1.0
HALF_PI: Final = math.pi / 2.0
#: Raster nodes traced per batch of rays (bounds the memory of the ray columns).
NODES_PER_CHUNK: Final = 256


def elevation_cdf(elevation_rad: FloatArray | float, exponent: float = ELEVATION_EXPONENT) -> FloatArray:
    """Fraction of the flux arriving below an elevation: sin^(m+1)(e) on [0, π/2]."""
    e = np.clip(np.asarray(elevation_rad, dtype=np.float64), 0.0, HALF_PI)
    result: FloatArray = np.sin(e) ** (exponent + 1.0)
    return result


def elevation_inverse_cdf(share: FloatArray | float, exponent: float = ELEVATION_EXPONENT) -> FloatArray:
    """Elevation below which a given share of the flux arrives: arcsin(u^(1/(m+1)))."""
    u = np.clip(np.asarray(share, dtype=np.float64), 0.0, 1.0)
    result: FloatArray = np.arcsin(u ** (1.0 / (exponent + 1.0)))
    return result


def directions(
    elevation_cells: int = ELEVATION_CELLS, azimuth_sectors: int = AZIMUTH_SECTORS, exponent: float = ELEVATION_EXPONENT
) -> FloatArray:
    """Unit directions towards the sky (D, 3), each carrying the same share of the flux."""
    elevation = elevation_inverse_cdf((np.arange(elevation_cells) + 0.5) / elevation_cells, exponent)
    azimuth = (np.arange(azimuth_sectors) + 0.5) * (2.0 * math.pi / azimuth_sectors)
    e, phi = np.meshgrid(elevation, azimuth, indexing="ij")
    result: FloatArray = np.stack(
        [(np.cos(e) * np.cos(phi)).ravel(), (np.cos(e) * np.sin(phi)).ravel(), np.sin(e).ravel()], axis=1
    )
    return result


def shielding_factor(
    mass_thickness_kg_m2: FloatArray, attenuation_length_kg_m2: float = ATTENUATION_LENGTH_KG_M2
) -> FloatArray:
    """S = mean of exp(−X/Λ) over the equal-share directions (last axis)."""
    result: FloatArray = np.mean(np.exp(-np.asarray(mass_thickness_kg_m2) / attenuation_length_kg_m2), axis=-1)
    return result


def footprint_mean(weights: FloatArray, factors: FloatArray) -> float:
    """Σ wᵢ Sᵢ / Σ wᵢ: the footprint mean of the factor (in (0, 1] for factors in (0, 1], Lean)."""
    w = np.asarray(weights, dtype=np.float64)
    return float(np.sum(w * np.asarray(factors, dtype=np.float64)) / np.sum(w))


def mass_thickness_kg_m2(scene: RayScene, origins_m: FloatArray, directions_unit: FloatArray) -> FloatArray:
    """Σ ρ L of the scene's solids along each ray (air excluded: the atmosphere is in f_P, §4.4)."""
    column = transport.build_column(scene.segments(origins_m, directions_unit), scene.solids)
    result: FloatArray = np.where(column.solid >= 0, column.length_m * column.density_kg_m3, 0.0).sum(axis=1)
    return result


@dataclass(frozen=True)
class ShieldingRaster:
    """The shielding factor on a regular grid of nodes; 1 outside it (module docstring)."""

    origin_m: tuple[float, float]
    cell_m: float
    values: FloatArray
    """(nx, ny) factors at the nodes x0 + i·cell, y0 + j·cell."""

    def at(self, x_m: FloatArray, y_m: FloatArray) -> FloatArray:
        """Bilinear interpolation of S at map points; 1 outside the raster."""
        nx, ny = self.values.shape
        u = (np.asarray(x_m, dtype=np.float64) - self.origin_m[0]) / self.cell_m
        v = (np.asarray(y_m, dtype=np.float64) - self.origin_m[1]) / self.cell_m
        inside = (u >= 0.0) & (u <= nx - 1) & (v >= 0.0) & (v <= ny - 1)
        i = np.clip(np.floor(u).astype(np.int64), 0, max(nx - 2, 0))
        j = np.clip(np.floor(v).astype(np.int64), 0, max(ny - 2, 0))
        fu = np.clip(u - i, 0.0, 1.0)
        fv = np.clip(v - j, 0.0, 1.0)
        i1 = np.minimum(i + 1, nx - 1)
        j1 = np.minimum(j + 1, ny - 1)
        value = (
            self.values[i, j] * (1.0 - fu) * (1.0 - fv)
            + self.values[i1, j] * fu * (1.0 - fv)
            + self.values[i, j1] * (1.0 - fu) * fv
            + self.values[i1, j1] * fu * fv
        )
        result: FloatArray = np.where(inside, value, 1.0)
        return result


def shielding_raster(
    solids: Sequence[Solid],
    *,
    ground_paths: frozenset[str] = frozenset(),
    ground_z_m: float | None = None,
    cell_m: float = RASTER_CELL_M,
    margin_m: float = RASTER_MARGIN_M,
) -> ShieldingRaster | None:
    """Tabulate S around the solids that can shield the soil; None if there are none.

    The ground of each node is the first surface of the ``ground_paths`` solids below it (the terrain), or the
    plane ``ground_z_m`` if given; a node without ground keeps S = 1. The ground solids themselves never
    count as shielding.

    Raises:
        ValueError: if neither a ground plane nor ground solids are given.
    """
    if ground_z_m is None and not ground_paths:
        raise ValueError("the shielding raster needs the terrain prims or a ground height")
    shields = [solid for solid in solids if solid.path not in ground_paths]
    if not shields:
        return None
    low = np.min([solid.low_m for solid in shields], axis=0)
    high = np.max([solid.high_m for solid in shields], axis=0)
    x0, y0 = math.floor(low[0] - margin_m), math.floor(low[1] - margin_m)
    nx = math.ceil((high[0] + margin_m - x0) / cell_m) + 1
    ny = math.ceil((high[1] + margin_m - y0) / cell_m) + 1
    gx, gy = np.meshgrid(x0 + np.arange(nx) * cell_m, y0 + np.arange(ny) * cell_m, indexing="ij")
    nodes = np.stack([gx.ravel(), gy.ravel()], axis=1)
    if ground_z_m is not None:
        ground = np.full(len(nodes), ground_z_m)
    else:
        top = float(high[2]) + GROUND_SEARCH_ABOVE_M
        origins = np.column_stack([nodes, np.full(len(nodes), top)])
        down = np.tile([0.0, 0.0, -1.0], (len(nodes), 1))
        ground = top - RayScene(solids).first_hit_m(origins, down, set(ground_paths))
    scene = RayScene(shields)
    sky = directions()
    values = np.ones(len(nodes))
    has_ground = np.flatnonzero(np.isfinite(ground))
    origins = np.column_stack([nodes[has_ground], ground[has_ground] + RAY_START_OFFSET_M])
    for start in range(0, len(origins), NODES_PER_CHUNK):
        chunk = origins[start : start + NODES_PER_CHUNK]
        rays_o = np.repeat(chunk, len(sky), axis=0)
        rays_d = np.tile(sky, (len(chunk), 1))
        thickness = mass_thickness_kg_m2(scene, rays_o, rays_d).reshape(len(chunk), len(sky))
        values[has_ground[start : start + NODES_PER_CHUNK]] = shielding_factor(thickness)
    return ShieldingRaster((float(x0), float(y0)), cell_m, values.reshape(nx, ny))
