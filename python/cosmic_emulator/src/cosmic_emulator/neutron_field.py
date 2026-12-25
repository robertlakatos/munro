"""Footprint-weighted soil moisture and the expected neutron rate (``docs/physics_models.md`` section 4).

The cell weights W_i = ∫_cell W_r/(2πr) dA of section 4.3 are computed by quadrature in polar
coordinates around the module: Simpson nodes in r per branch of Eq. 6 times ``AZIMUTH_NODES`` equally
spaced azimuths; every node takes the moisture of the raster cell it falls in (the default outside the
raster). Summing the node weights per cell gives the W_i, and their total equals the analytical
normalisation to the Simpson accuracy (better than 10⁻⁹), so the weighted mean Σ W_i θ_i / Σ W_i is the
mean over the nodes. The average is iterated in W_r(h, θ_eff) as in Schrön et al. (2017), Sect. 2.3.

**Shielding (section 4.8).** A structure above the soil reduces the flux that produces the neutrons there by
the local factor S (:mod:`cosmic_emulator.shielding`). Each node then contributes in proportion to S: the
footprint moisture is Σ W S θ / Σ W S and the expected rate is multiplied by the footprint mean Σ W S. Without
a structure near the footprint (S = 1 at every node) both reduce exactly to the unshielded model.
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_emulator.models import neutron
from cosmic_emulator.shielding import ShieldingRaster, footprint_mean
from cosmic_scene.raster import MoistureRaster
from cosmic_scene.usd import Terrain, to_world

FloatArray = npt.NDArray[np.float64]

#: Simpson intervals per branch of Eq. 6 (0-1 m, 1-50 m, 50-600 m) for the moisture average.
RADIAL_INTERVALS: Final = (32, 392, 1100)
AZIMUTH_NODES: Final = 256
#: Iteration of the weighted average (section 4.3).
ITERATION_TOLERANCE_M3_M3: Final = 1.0e-6
MAX_ITERATIONS: Final = 20
#: Simpson intervals per branch for R86 (as the Lean vectors).
R86_INTERVALS: Final = 4000
VEGETATION_HEIGHT_M: Final = 0.0
KG_M3_PER_G_CM3: Final = 1000.0


@dataclass(frozen=True)
class SoilModel:
    """Terrain soil parameters and moisture field (spec section 6)."""

    default_m3_m3: float
    bulk_density_kg_m3: float
    lattice_water_kg_kg: float
    raster: MoistureRaster | None
    world_to_local: FloatArray

    @classmethod
    def from_terrain(cls, terrain: Terrain, raster: MoistureRaster | None) -> SoilModel:
        """Build the soil model of a terrain prim.

        Raises:
            ValueError: if a terrain attribute needed by the model is missing.
        """
        missing = [
            name
            for name, value in (
                ("cosmic:soilMoistureDefault", terrain.default_m3_m3),
                ("cosmic:soilBulkDensity_kg_m3", terrain.bulk_density_kg_m3),
                ("cosmic:latticeWater_kg_kg", terrain.lattice_water_kg_kg),
            )
            if value is None
        ]
        if missing:
            raise ValueError(f"terrain {terrain.path} lacks {', '.join(missing)}")
        assert terrain.default_m3_m3 is not None  # noqa: S101 - narrowed by the check above
        assert terrain.bulk_density_kg_m3 is not None  # noqa: S101
        assert terrain.lattice_water_kg_kg is not None  # noqa: S101
        return cls(
            terrain.default_m3_m3,
            terrain.bulk_density_kg_m3,
            terrain.lattice_water_kg_kg,
            raster,
            np.linalg.inv(terrain.local_to_world),
        )

    def moisture_at(self, points_map: FloatArray) -> FloatArray:
        """Volumetric water content at map points (N, 3), the default outside the raster."""
        if self.raster is None:
            return np.full(len(points_map), self.default_m3_m3)
        local = to_world(points_map, self.world_to_local)
        x0, y0 = self.raster.origin_m
        ny, nx = self.raster.shape
        ix = np.floor((local[:, 0] - x0) / self.raster.resolution_m).astype(np.int64)
        iy = np.floor((local[:, 1] - y0) / self.raster.resolution_m).astype(np.int64)
        inside = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
        values = np.full(len(points_map), self.default_m3_m3)
        values[inside] = self.raster.vwc_m3_m3[iy[inside], ix[inside]]
        return values


@dataclass(frozen=True)
class NeutronState:
    """Result of the neutron model for one module position."""

    expected_rate_hz: float
    footprint_soil_moisture_m3_m3: float
    footprint_radius_m: float
    water_equivalent_kg_kg: float
    height_m: float
    shielding: float
    """Footprint mean of the shielding factor (section 4.8); 1 without structures."""
    clamped_footprint_domain: bool
    clamped_height: bool
    below_calibration_range: bool


_QUADRATURE: Final = neutron.radial_quadrature(RADIAL_INTERVALS)
_AZIMUTHS: Final = np.arange(AZIMUTH_NODES) * (2.0 * math.pi / AZIMUTH_NODES)


def _ring_points(centre_map: FloatArray) -> FloatArray:
    r = _QUADRATURE.r_m[:, np.newaxis]
    return np.stack(
        [
            (centre_map[0] + r * np.cos(_AZIMUTHS)).ravel(),
            (centre_map[1] + r * np.sin(_AZIMUTHS)).ravel(),
            np.full(r.size * AZIMUTH_NODES, centre_map[2]),
        ],
        axis=1,
    )


def ring_moisture(soil: SoilModel, centre_map: FloatArray) -> FloatArray:
    """Mean moisture on each radial quadrature ring around a point (azimuthal mean)."""
    points = _ring_points(centre_map)
    result: FloatArray = soil.moisture_at(points).reshape(len(_QUADRATURE.r_m), AZIMUTH_NODES).mean(axis=1)
    return result


def shielded_rings(
    soil: SoilModel, centre_map: FloatArray, shielding: ShieldingRaster
) -> tuple[FloatArray, FloatArray] | None:
    """Per ring, the azimuthal means of S·θ and of S (section 4.8); None if S = 1 at every node."""
    points = _ring_points(centre_map)
    factor = shielding.at(points[:, 0], points[:, 1])
    if np.all(factor == 1.0):
        return None
    shape = (len(_QUADRATURE.r_m), AZIMUTH_NODES)
    theta = soil.moisture_at(points)
    return (theta * factor).reshape(shape).mean(axis=1), factor.reshape(shape).mean(axis=1)


def footprint_moisture(
    rings: FloatArray, humidity_g_m3: float, pressure_hpa: float, ring_shielding: FloatArray | None = None
) -> tuple[float, bool]:
    """Iterated footprint-weighted mean θ_eff (section 4.3); the flag says whether h or θ were clamped.

    With ``ring_shielding`` (the ring means of S, section 4.8), ``rings`` holds the ring means of S·θ and
    the mean is Σ W·(Sθ) / Σ W·S.
    """
    area = _QUADRATURE.r_m * _QUADRATURE.weights_m
    shield = np.ones_like(rings) if ring_shielding is None else ring_shielding
    theta = float(np.sum(area * rings) / np.sum(area * shield))
    clamped = False
    for _ in range(MAX_ITERATIONS):
        h, t, changed = neutron.clamp_footprint_domain(humidity_g_m3, theta)
        clamped = clamped or changed
        weights = neutron.quadrature_weights(_QUADRATURE, h, t, pressure_hpa, VEGETATION_HEIGHT_M)
        if ring_shielding is None:
            updated = float(np.sum(weights * rings))
        else:
            updated = float(np.sum(weights * rings) / np.sum(weights * ring_shielding))
        if abs(updated - theta) < ITERATION_TOLERANCE_M3_M3:
            return updated, clamped
        theta = updated
    return theta, clamped


def footprint_shielding(
    ring_shielding: FloatArray, humidity_g_m3: float, soil_moisture_m3_m3: float, pressure_hpa: float
) -> float:
    """Footprint mean Σ W·S of the shielding factor at the footprint moisture (section 4.8)."""
    h, t, _ = neutron.clamp_footprint_domain(humidity_g_m3, soil_moisture_m3_m3)
    weights = neutron.quadrature_weights(_QUADRATURE, h, t, pressure_hpa, VEGETATION_HEIGHT_M)
    return footprint_mean(weights, ring_shielding)


@functools.lru_cache(maxsize=256)
def footprint_radius(humidity_g_m3: float, soil_moisture_m3_m3: float, pressure_hpa: float) -> float:
    """R86 at the clamped parameters (cached: a standing pod asks for the same value every step)."""
    h, t, _ = neutron.clamp_footprint_domain(humidity_g_m3, soil_moisture_m3_m3)
    return neutron.footprint_radius_m(h, t, pressure_hpa, VEGETATION_HEIGHT_M, R86_INTERVALS)


def evaluate(
    soil: SoilModel,
    module_map: FloatArray,
    height_m: float,
    *,
    n0_counts_per_hour: float,
    reference_pressure_pa: float,
    pressure_pa: float,
    humidity_g_m3: float,
    intensity_scale: float,
    shielding: ShieldingRaster | None = None,
) -> NeutronState:
    """Evaluate the expected rate of one neutron module at a map position (sections 4.1 and 4.8)."""
    pressure_hpa = pressure_pa / neutron.PA_PER_HPA
    shielded = None if shielding is None else shielded_rings(soil, module_map, shielding)
    factor = 1.0
    if shielded is None:
        theta_eff, clamped = footprint_moisture(ring_moisture(soil, module_map), humidity_g_m3, pressure_hpa)
    else:
        theta_eff, clamped = footprint_moisture(shielded[0], humidity_g_m3, pressure_hpa, shielded[1])
        factor = footprint_shielding(shielded[1], humidity_g_m3, theta_eff, pressure_hpa)
    water = float(neutron.gravimetric_kg_kg(theta_eff, soil.bulk_density_kg_m3, soil.lattice_water_kg_kg))
    clamped_height_m = min(max(height_m, neutron.HEIGHT_MIN_M), neutron.HEIGHT_MAX_M)
    rate = neutron.expected_rate_hz(
        n0_counts_per_hour,
        water,
        neutron.combined_factor(reference_pressure_pa, pressure_pa, humidity_g_m3, intensity_scale),
        neutron.height_factor(clamped_height_m),
    )
    return NeutronState(
        expected_rate_hz=rate if shielded is None else rate * factor,
        footprint_soil_moisture_m3_m3=theta_eff,
        footprint_radius_m=footprint_radius(humidity_g_m3, theta_eff, pressure_hpa),
        water_equivalent_kg_kg=water,
        height_m=height_m,
        shielding=factor,
        clamped_footprint_domain=clamped,
        clamped_height=clamped_height_m != height_m,
        below_calibration_range=water < neutron.CALIBRATION_MIN_KG_KG,
    )
