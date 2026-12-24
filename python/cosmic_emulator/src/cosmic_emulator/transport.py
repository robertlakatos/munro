"""Muon transport through the scene (``docs/physics_models.md`` sections 3.1-3.5).

The segments of a ray from the detector upward (:mod:`cosmic_emulator.geometry`) become a material
column ordered from the detector to the top of the scene; the space between solids up to the top of
the scene's bounding box is air (section 3.6, "energy loss in air ... included").

* opacity ϱ = Σ ρᵢ Lᵢ (section 3.1);
* kinetic energy needed at the top, recursively upward from the detector threshold,
  T_k = R_k⁻¹(R_k(T_{k+1}) + ϱ_k) (section 3.2);
* energy at the detector by the same recursion downward, T ← R_k⁻¹(R_k(T) − ϱ_k) (section 3.2);
* Highland width with the thickness-weighted mean of 1/(βp)² at the middle of each segment and the
  logarithm at the total thickness and the detector β (section 3.4, own extension).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_emulator.geometry import NO_SOLID, Segments, Solid
from cosmic_emulator.models import muon
from cosmic_emulator.tables import EnergyThresholdTables
from cosmic_scene.materials import LIBRARY, Material

FloatArray = npt.NDArray[np.float64]
IntArray = npt.NDArray[np.int64]

AIR: Final[Material] = LIBRARY["air"]
#: Validity limit of the transport, kg/m² (section 3.6).
OPACITY_LIMIT_KG_M2: Final = 4.0e5
HALF: Final = 0.5


@dataclass(frozen=True)
class Column:
    """Material column of N rays, K slots each, ordered from the detector upward."""

    material_ids: tuple[str, ...]
    """Material id of each material index."""
    material: IntArray
    length_m: FloatArray
    density_kg_m3: FloatArray
    radiation_length_m: FloatArray
    solid: IntArray
    """Index of the solid of each slot (−1 for air gaps and unused slots)."""

    @property
    def opacity_kg_m2(self) -> FloatArray:
        """Σ ρ L per ray (section 3.1)."""
        result: FloatArray = np.sum(self.density_kg_m3 * self.length_m, axis=1)
        return result

    @property
    def thickness_x0(self) -> FloatArray:
        """Σ L/X₀ per ray (section 3.4, combined scatterer)."""
        result: FloatArray = np.sum(self.length_m / self.radiation_length_m, axis=1)
        return result


def build_column(segments: Segments, solids: Sequence[Solid]) -> Column:
    """Interleave solid segments with air gaps up to the top of the scene."""
    n, k = segments.solid.shape
    material_ids = sorted({AIR.material_id} | {solid.material_id for solid in solids})
    index_of = {material_id: index for index, material_id in enumerate(material_ids)}
    width = 2 * k + 1
    material = np.full((n, width), index_of[AIR.material_id], dtype=np.int64)
    length = np.zeros((n, width))
    density = np.full((n, width), AIR.density_kg_m3)
    x0 = np.full((n, width), AIR.radiation_length_m)
    owner = np.full((n, width), NO_SOLID, dtype=np.int64)
    previous = np.zeros(n)
    solid_material = np.array([index_of[s.material_id] for s in solids] + [0], dtype=np.int64)
    solid_density = np.array([s.density_kg_m3 for s in solids] + [AIR.density_kg_m3])
    solid_x0 = np.array([s.radiation_length_m for s in solids] + [AIR.radiation_length_m])
    for slot in range(k):
        used = segments.solid[:, slot] != NO_SOLID
        start = np.minimum(segments.t_in_m[:, slot], segments.t_top_m)
        length[:, 2 * slot] = np.where(used, np.maximum(start - previous, 0.0), 0.0)
        which = np.where(used, segments.solid[:, slot], len(solids))
        material[:, 2 * slot + 1] = solid_material[which]
        density[:, 2 * slot + 1] = solid_density[which]
        x0[:, 2 * slot + 1] = solid_x0[which]
        owner[:, 2 * slot + 1] = np.where(used, segments.solid[:, slot], NO_SOLID)
        length[:, 2 * slot + 1] = np.where(used, segments.t_out_m[:, slot] - segments.t_in_m[:, slot], 0.0)
        previous = np.where(used, np.maximum(previous, segments.t_out_m[:, slot]), previous)
    length[:, -1] = np.maximum(segments.t_top_m - previous, 0.0)
    return Column(tuple(material_ids), material, length, density, x0, owner)


def _step(column: Column, tables: EnergyThresholdTables, slot: int, energy_mev: FloatArray, sign: float) -> FloatArray:
    """Apply T ← R⁻¹(R(T) ± ϱ) for one slot of every ray, grouped by material."""
    result = energy_mev.copy()
    opacity = column.density_kg_m3[:, slot] * column.length_m[:, slot]
    for index in np.unique(column.material[:, slot]):
        rows = (column.material[:, slot] == index) & (opacity > 0.0) & np.isfinite(energy_mev)
        if not np.any(rows):
            continue
        table = tables.table(column.material_ids[index])
        residual = table.range_at(energy_mev[rows]) + sign * opacity[rows]
        stopped = residual < 0.0
        values = table.energy_at(np.maximum(residual, 0.0))
        values[stopped] = -np.inf
        result[rows] = values
    return result


def energy_needed_mev(column: Column, tables: EnergyThresholdTables, detector_threshold_mev: FloatArray) -> FloatArray:
    """Kinetic energy needed at the top of the scene to reach the bottom plane (section 3.2)."""
    energy = detector_threshold_mev.astype(np.float64)
    for slot in range(column.material.shape[1]):
        energy = _step(column, tables, slot, energy, +1.0)
    return energy


@dataclass(frozen=True)
class Arrival:
    """State of muons at the detector."""

    kinetic_energy_mev: FloatArray
    """At the top face of the tracker (−inf for muons that stopped)."""
    inverse_beta_p_squared_mean: FloatArray
    """Σ (tᵢ/t)/(βᵢpᵢ)² at the middle of each segment, (MeV/c)⁻² (section 3.4)."""


def arrival(column: Column, tables: EnergyThresholdTables, top_energy_mev: FloatArray) -> Arrival:
    """Run the recursion downward from the top energy and collect the scattering weights."""
    energy = top_energy_mev.astype(np.float64)
    weighted = np.zeros(len(energy))
    thickness = column.thickness_x0
    for slot in range(column.material.shape[1] - 1, -1, -1):
        half = Column(
            column.material_ids,
            column.material[:, slot : slot + 1],
            column.length_m[:, slot : slot + 1] * HALF,
            column.density_kg_m3[:, slot : slot + 1],
            column.radiation_length_m[:, slot : slot + 1],
            column.solid[:, slot : slot + 1],
        )
        middle = _step(half, tables, 0, energy, -1.0)
        alive = np.isfinite(middle)
        p, beta = muon.momentum_beta(np.where(alive, middle, 0.0))
        p_arr, beta_arr = np.asarray(p), np.asarray(beta)
        with np.errstate(divide="ignore", invalid="ignore"):
            share = np.where(
                thickness > 0.0, column.length_m[:, slot] / column.radiation_length_m[:, slot] / thickness, 0.0
            )
            weighted += np.where(alive & (share > 0.0), share / (beta_arr * p_arr) ** 2, 0.0)
        energy = _step(column, tables, slot, energy, -1.0)
    return Arrival(energy, weighted)


def detector_threshold_mev(tables: EnergyThresholdTables, cos_to_axis: FloatArray) -> FloatArray:
    """Kinetic energy needed at the top face to reach the bottom plane along a track (section 3.2).

    The tracker column of the table is crossed with path lengths L/|cos α|, α the angle between the
    track and the tracker axis.
    """
    energy = np.zeros(len(cos_to_axis))
    scale = 1.0 / np.abs(cos_to_axis)
    for material_id, thickness_m in reversed(tables.tracker_stack):
        table = tables.table(material_id)
        density = LIBRARY[material_id].density_kg_m3
        energy = table.energy_at(table.range_at(energy) + density * thickness_m * scale)
    return energy


def scattering_width_rad(column: Column, arrival_state: Arrival) -> FloatArray:
    """Projected rms angle θ₀ of each muon at the detector (section 3.4)."""
    alive = np.isfinite(arrival_state.kinetic_energy_mev)
    _, beta = muon.momentum_beta(np.where(alive, arrival_state.kinetic_energy_mev, 1.0))
    width = muon.highland_theta0_varying_rad(arrival_state.inverse_beta_p_squared_mean, beta, column.thickness_x0)
    result: FloatArray = np.where(alive, np.asarray(width), 0.0)
    return result


def rotate_directions(directions: FloatArray, angle_x_rad: FloatArray, angle_y_rad: FloatArray) -> FloatArray:
    """Turn unit directions by two small projected angles about two axes perpendicular to the track."""
    helper = np.where(np.abs(directions[:, 2:3]) < np.sqrt(HALF), [[0.0, 0.0, 1.0]], [[1.0, 0.0, 0.0]])
    axis_u = np.cross(directions, helper)
    axis_u /= np.linalg.norm(axis_u, axis=1, keepdims=True)
    axis_v = np.cross(directions, axis_u)
    turned = directions + np.tan(angle_x_rad)[:, np.newaxis] * axis_u + np.tan(angle_y_rad)[:, np.newaxis] * axis_v
    result: FloatArray = turned / np.linalg.norm(turned, axis=1, keepdims=True)
    return result
