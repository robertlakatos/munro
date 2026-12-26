"""Test scenes in ``scenes/`` (T04): every later test and the Isaac Sim smoke test use them.

Each scene directory holds ``scene.usda``, ``cosmic_environment.yaml`` and, for the soil scenes, the
soil-moisture raster ``soil_moisture.npz``. Pods are not part of the scenes: their poses come from /tf
(spec section 3), in tests from ``cosmic_pose_scripts`` (T07); the README lists suggested positions.

Geometry carries only ``cosmic:materialId``, so all numeric values come from the material library
(spec section 6, rule 2). All values below are test-scene parameters, not physics constants.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

import numpy as np
import numpy.typing as npt
import trimesh
from pxr import Sdf
from trimesh.creation import box, cylinder

from cosmic_core import INTERFACE_VERSION
from cosmic_scene import materials, usd
from cosmic_scene.assets.common import Rgba, define_mesh, new_stage, translated
from cosmic_scene.raster import MoistureRaster, write_raster

SCENE_FILE: Final = "scene.usda"
ENVIRONMENT_FILE: Final = "cosmic_environment.yaml"
RASTER_FILE: Final = "soil_moisture.npz"
README_FILE: Final = "README.md"
ROOT: Final = "World"

# --- Terrain ------------------------------------------------------------------------------------------
TERRAIN_DEPTH_M: Final = 2.0
#: Imaging scenes: the terrain only has to carry the pods and the structure.
IMAGING_TERRAIN_SIZE_M: Final = 40.0
#: Soil scenes: ±200 m around the pod, the order of the cosmic-ray neutron footprint radius. The
#: footprint model and its truncation are specified in T05; the emulator uses the default value
#: outside the raster.
SOIL_TERRAIN_SIZE_M: Final = 400.0
RASTER_RESOLUTION_M: Final = 4.0
TERRAIN_MATERIAL: Final = "soil_dry"
SOIL_BULK_DENSITY_KG_M3: Final = 1400.0
LATTICE_WATER_KG_KG: Final = 0.02
DEFAULT_MOISTURE_M3_M3: Final = 0.20
DRY_MOISTURE_M3_M3: Final = 0.05
WET_MOISTURE_M3_M3: Final = 0.40

# --- Structures ---------------------------------------------------------------------------------------
SLAB_SIZE_M: Final = (6.0, 6.0, 0.40)
SLAB_BOTTOM_Z_M: Final = 2.6
COLUMN_SIZE_M: Final = 0.4
COLUMN_OFFSET_M: Final = 2.6
VOID_SIZE_M: Final = (1.0, 0.5, 0.2)
VOID_CENTRE_M: Final = (0.5, 0.25, SLAB_BOTTOM_Z_M + SLAB_SIZE_M[2] / 2)
BRIDGE_DECK_SIZE_M: Final = (10.0, 14.0, 0.8)
BRIDGE_CLEARANCE_M: Final = 5.0
ABUTMENT_THICKNESS_M: Final = 1.0

# --- People -------------------------------------------------------------------------------------------
# QUESTION(Q17): the material library has no body tissue; a person is a water cylinder of ≈ 66 kg.
PERSON_RADIUS_M: Final = 0.11
PERSON_HEIGHT_M: Final = 1.75
PERSON_SECTIONS: Final = 32
PERSON_MATERIAL: Final = "water"
PERSON_NEAR_DETECTOR_M: Final = (1.0, 0.0)
CROWD_RING_RADII_M: Final = (2.0, 4.0, 6.0, 8.0)
CROWD_PER_RING: Final = 5

COLOURS: Final = {
    "soil_dry": (0.55, 0.42, 0.30, 1.0),
    "concrete": (0.62, 0.62, 0.60, 1.0),
    "water": (0.20, 0.45, 0.85, 1.0),
    "steel": (0.45, 0.47, 0.50, 1.0),
}

# --- Story demo site (T14) ----------------------------------------------------------------------------
# A bridge deck over a parking garage whose roof sticks out to the south, defects of every kind in the deck
# and the roof (some stacked above each other), and a park of varied soil moisture around them. All values
# are test-scene parameters (sizes, positions, the densities of degraded zones), not physics constants.
SITE_BRIDGE_DECK_LOW_M: Final = (-18.0, -5.0, 6.0)
SITE_BRIDGE_DECK_HIGH_M: Final = (18.0, 5.0, 6.8)
SITE_ABUTMENT_THICKNESS_M: Final = 1.0
SITE_GARAGE_ROOF_LOW_M: Final = (2.0, -11.0, 3.0)
SITE_GARAGE_ROOF_HIGH_M: Final = (16.0, 3.0, 3.3)
SITE_GARAGE_COLUMNS_X_M: Final = (2.3, 9.0, 15.7)
SITE_GARAGE_COLUMNS_Y_M: Final = (-10.7, -4.0, 2.7)
#: Degraded (honeycombed) concrete: a lower density on the library's concrete (spec section 6, rule 1).
SITE_DEGRADED_DECK_KG_M3: Final = 1600.0
SITE_DEGRADED_ROOF_KG_M3: Final = 1500.0


@dataclass(frozen=True)
class Defect:
    """A defect of the story site: a cavity in a structure, empty (air) or filled with another material."""

    name: str
    structure: str
    size_m: tuple[float, float, float]
    centre_m: tuple[float, float, float]
    fill_material: str | None = None
    fill_density_kg_m3: float | None = None
    kind: str = "void"


SITE_DEFECTS: Final[tuple[Defect, ...]] = (
    Defect("deck_void", "bridge_deck", (1.6, 1.2, 0.4), (-10.0, 1.0, 6.4)),
    Defect("deck_honeycomb", "bridge_deck", (2.0, 2.0, 0.5), (-3.0, -2.5, 6.4), "concrete", SITE_DEGRADED_DECK_KG_M3,
           "low_density"),
    Defect("deck_steel_plate", "bridge_deck", (1.2, 1.2, 0.08), (-14.0, -3.0, 6.3), "steel", None, "dense_inclusion"),
    Defect("deck_water_pocket", "bridge_deck", (1.4, 1.0, 0.35), (6.0, 0.0, 6.4), "water", None, "water_filled"),
    Defect("deck_delamination", "bridge_deck", (2.5, 2.0, 0.06), (12.0, -2.0, 6.55), kind="delamination"),
    Defect("roof_void_under_bridge", "garage_roof", (1.2, 1.2, 0.2), (6.0, 0.0, 3.15)),
    Defect("roof_void_outside", "garage_roof", (1.5, 1.0, 0.2), (9.0, -8.5, 3.15)),
    Defect("roof_honeycomb", "garage_roof", (1.6, 1.6, 0.25), (13.5, 1.0, 3.15), "concrete", SITE_DEGRADED_ROOF_KG_M3,
           "low_density"),
)  # fmt: skip


def _park(x_m: npt.NDArray[np.float64], y_m: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """Park soil moisture: a dry sandy west, a wet stream band, a wet meadow and wet soil under the bridge (m³/m³)."""
    values = np.full_like(x_m, PARK_BASE_M3_M3)
    values = np.where(x_m < PARK_SANDY_WEST_X_M, PARK_DRY_M3_M3, values)
    values = np.where((np.abs(y_m - PARK_STREAM_Y_M) < PARK_STREAM_HALF_WIDTH_M) & (x_m > PARK_STREAM_START_X_M),
                      PARK_STREAM_M3_M3, values)  # fmt: skip
    meadow_x, meadow_y = PARK_MEADOW_CENTRE_M
    values = np.where(np.hypot(x_m - meadow_x, y_m - meadow_y) < PARK_MEADOW_RADIUS_M, PARK_MEADOW_M3_M3, values)
    (low_x, low_y), (high_x, high_y) = PARK_UNDER_BRIDGE_LOW_M, PARK_UNDER_BRIDGE_HIGH_M
    under = (x_m >= low_x) & (x_m <= high_x) & (y_m >= low_y) & (y_m <= high_y)
    return np.where(under, PARK_UNDER_BRIDGE_M3_M3, values)


Raster = Callable[[npt.NDArray[np.float64], npt.NDArray[np.float64]], npt.NDArray[np.float64]]


@dataclass(frozen=True)
class Solid:
    """One geometry prim of a scene; ``density_kg_m3`` overrides the library value (spec section 6)."""

    path: str
    mesh: trimesh.Trimesh
    material_id: str
    density_kg_m3: float | None = None


@dataclass(frozen=True)
class SceneSpec:
    """Definition of one test scene."""

    name: str
    purpose: str
    capsules: tuple[str, ...]
    pod_positions_m: tuple[tuple[float, float], ...]
    terrain_size_m: float = IMAGING_TERRAIN_SIZE_M
    moisture: Raster | None = None
    default_moisture_m3_m3: float = DEFAULT_MOISTURE_M3_M3
    solids: tuple[Solid, ...] = field(default_factory=tuple)


def _block(size_m: Sequence[float], centre_m: Sequence[float]) -> trimesh.Trimesh:
    return translated(box(size_m), centre_m)


def _terrain(size_m: float) -> trimesh.Trimesh:
    return _block((size_m, size_m, TERRAIN_DEPTH_M), (0.0, 0.0, -TERRAIN_DEPTH_M / 2))


def _slab_solids(with_void: bool) -> tuple[Solid, ...]:
    slab = _block(SLAB_SIZE_M, (0.0, 0.0, SLAB_BOTTOM_Z_M + SLAB_SIZE_M[2] / 2))
    if with_void:
        # A closed cavity: the inner box with inverted faces, so entry and exit points still pair up.
        cavity = _block(VOID_SIZE_M, VOID_CENTRE_M)
        cavity.invert()
        merged = trimesh.util.concatenate([slab, cavity])
        if not isinstance(merged, trimesh.Trimesh):
            raise TypeError("concatenating two meshes must give a mesh")
        slab = merged
    solids = [Solid("structures/slab", slab, "concrete")]
    for index, (sign_x, sign_y) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        column = _block(
            (COLUMN_SIZE_M, COLUMN_SIZE_M, SLAB_BOTTOM_Z_M),
            (COLUMN_OFFSET_M * sign_x, COLUMN_OFFSET_M * sign_y, SLAB_BOTTOM_Z_M / 2),
        )
        solids.append(Solid(f"structures/column_{index}", column, "concrete"))
    return tuple(solids)


def _bridge_solids() -> tuple[Solid, ...]:
    length_x, width_y, thickness = BRIDGE_DECK_SIZE_M
    deck = _block(BRIDGE_DECK_SIZE_M, (0.0, 0.0, BRIDGE_CLEARANCE_M + thickness / 2))
    solids = [Solid("structures/deck", deck, "concrete")]
    for name, sign in (("abutment_north", 1), ("abutment_south", -1)):
        centre_y = sign * (width_y / 2 - ABUTMENT_THICKNESS_M / 2)
        wall = _block((length_x, ABUTMENT_THICKNESS_M, BRIDGE_CLEARANCE_M), (0.0, centre_y, BRIDGE_CLEARANCE_M / 2))
        solids.append(Solid(f"structures/{name}", wall, "concrete"))
    return tuple(solids)


def _with_cavities(solid: trimesh.Trimesh, cavities: Sequence[Defect]) -> trimesh.Trimesh:
    """The solid with closed cavities: inner boxes with inverted faces, so entry and exit points pair up."""
    parts = [solid]
    for defect in cavities:
        cavity = _block(defect.size_m, defect.centre_m)
        cavity.invert()
        parts.append(cavity)
    merged = trimesh.util.concatenate(parts)
    if not isinstance(merged, trimesh.Trimesh):
        raise TypeError("concatenating meshes must give a mesh")
    return merged


def _box_between(low_m: Sequence[float], high_m: Sequence[float]) -> trimesh.Trimesh:
    size = [h - lo for lo, h in zip(low_m, high_m, strict=True)]
    return _block(size, [(lo + h) / 2 for lo, h in zip(low_m, high_m, strict=True)])


def site_solids(defects: Sequence[Defect] = SITE_DEFECTS) -> tuple[Solid, ...]:
    """Bridge deck on two abutments, the garage roof on nine columns, and the defects' fillings."""
    by_structure = {name: [d for d in defects if d.structure == name] for name in ("bridge_deck", "garage_roof")}
    deck = _with_cavities(_box_between(SITE_BRIDGE_DECK_LOW_M, SITE_BRIDGE_DECK_HIGH_M), by_structure["bridge_deck"])
    roof = _with_cavities(_box_between(SITE_GARAGE_ROOF_LOW_M, SITE_GARAGE_ROOF_HIGH_M), by_structure["garage_roof"])
    solids = [Solid("structures/bridge_deck", deck, "concrete"), Solid("structures/garage_roof", roof, "concrete")]
    deck_low, deck_high = SITE_BRIDGE_DECK_LOW_M, SITE_BRIDGE_DECK_HIGH_M
    for name, x_m in (("abutment_west", deck_low[0]), ("abutment_east", deck_high[0] - SITE_ABUTMENT_THICKNESS_M)):
        low = (x_m, deck_low[1], 0.0)
        high = (x_m + SITE_ABUTMENT_THICKNESS_M, deck_high[1], deck_low[2])
        solids.append(Solid(f"structures/{name}", _box_between(low, high), "concrete"))
    half = COLUMN_SIZE_M / 2
    roof_bottom = SITE_GARAGE_ROOF_LOW_M[2]
    for ix, x_m in enumerate(SITE_GARAGE_COLUMNS_X_M):
        for iy, y_m in enumerate(SITE_GARAGE_COLUMNS_Y_M):
            column = _box_between((x_m - half, y_m - half, 0.0), (x_m + half, y_m + half, roof_bottom))
            solids.append(Solid(f"structures/garage_column_{ix}{iy}", column, "concrete"))
    for defect in defects:
        if defect.fill_material is not None:
            filler = _block(defect.size_m, defect.centre_m)
            solids.append(Solid(f"defects/{defect.name}", filler, defect.fill_material, defect.fill_density_kg_m3))
    return tuple(solids)


def _person(index: int, x_m: float, y_m: float) -> Solid:
    body = cylinder(radius=PERSON_RADIUS_M, height=PERSON_HEIGHT_M, sections=PERSON_SECTIONS)
    return Solid(f"people/person_{index:02d}", translated(body, (x_m, y_m, PERSON_HEIGHT_M / 2)), PERSON_MATERIAL)


def _crowd() -> tuple[Solid, ...]:
    people = []
    for ring, radius_m in enumerate(CROWD_RING_RADII_M):
        for k in range(CROWD_PER_RING):
            angle_rad = 2 * np.pi * (k + 0.5 * ring) / CROWD_PER_RING
            index = ring * CROWD_PER_RING + k
            people.append(_person(index, radius_m * float(np.cos(angle_rad)), radius_m * float(np.sin(angle_rad))))
    return tuple(people)


def _uniform(value_m3_m3: float) -> Raster:
    def raster(x_m: npt.NDArray[np.float64], _y_m: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
        return np.full_like(x_m, value_m3_m3)

    return raster


# Patchy field: a moist east half, a wet pond-side disc and a dry gravel strip.
PATCHY_BASE_M3_M3: Final = 0.10
PATCHY_EAST_M3_M3: Final = 0.30
PATCHY_DISC_M3_M3: Final = 0.45
PATCHY_DISC_CENTRE_M: Final = (-80.0, 80.0)
PATCHY_DISC_RADIUS_M: Final = 40.0
PATCHY_STRIP_M3_M3: Final = 0.03
PATCHY_STRIP_Y_M: Final = -100.0
PATCHY_STRIP_HALF_WIDTH_M: Final = 10.0


#: The story park (T15): 200 m x 200 m with four zones, large against the 10 m map cells.
SITE_TERRAIN_SIZE_M: Final = 200.0
PARK_BASE_M3_M3: Final = 0.18
PARK_DRY_M3_M3: Final = 0.07
PARK_SANDY_WEST_X_M: Final = -40.0
PARK_STREAM_M3_M3: Final = 0.32
PARK_STREAM_Y_M: Final = -65.0
PARK_STREAM_HALF_WIDTH_M: Final = 10.0
PARK_STREAM_START_X_M: Final = -40.0
PARK_MEADOW_M3_M3: Final = 0.38
PARK_MEADOW_CENTRE_M: Final = (60.0, 55.0)
PARK_MEADOW_RADIUS_M: Final = 30.0
#: Wet soil under the west half of the bridge deck, where no garage roof is in between (the deck spans
#: x -18…18 m, y -5…5 m; the garage roof starts at x = 2 m).
PARK_UNDER_BRIDGE_M3_M3: Final = 0.35
PARK_UNDER_BRIDGE_LOW_M: Final = (-18.0, -5.0)
PARK_UNDER_BRIDGE_HIGH_M: Final = (2.0, 5.0)


def _patchy(x_m: npt.NDArray[np.float64], y_m: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    values = np.where(x_m > 0.0, PATCHY_EAST_M3_M3, PATCHY_BASE_M3_M3)
    disc_x, disc_y = PATCHY_DISC_CENTRE_M
    values = np.where(np.hypot(x_m - disc_x, y_m - disc_y) < PATCHY_DISC_RADIUS_M, PATCHY_DISC_M3_M3, values)
    return np.where(np.abs(y_m - PATCHY_STRIP_Y_M) < PATCHY_STRIP_HALF_WIDTH_M, PATCHY_STRIP_M3_M3, values)


ORIGIN: Final = ((0.0, 0.0),)
SCENES: Final[tuple[SceneSpec, ...]] = (
    SceneSpec("open_sky", "Open sky over flat soil: reference muon rate and angular distribution.", ("c01",), ORIGIN),
    SceneSpec(
        "slab",
        "0.40 m concrete slab on four columns, 2.6 m above the ground: uniform opacity reference.",
        ("c01", "c02"),
        ((0.0, 0.0), (1.0, 0.0)),
        solids=_slab_solids(with_void=False),
    ),
    SceneSpec(
        "slab_void",
        "The slab with a 1.0 x 0.5 x 0.2 m void centred at (0.5, 0.25, 2.8) m: void detection.",
        ("c01", "c02"),
        ((0.0, 0.0), (1.0, 0.0)),
        solids=_slab_solids(with_void=True),
    ),
    SceneSpec(
        "bridge_underpass",
        "Concrete bridge deck (0.8 m) on two abutments, 5 m clearance: pods placed under a bridge.",
        ("c01", "c02", "c03"),
        ((-2.0, 0.0), (0.0, 0.0), (2.0, 0.0)),
        solids=_bridge_solids(),
    ),
    SceneSpec(
        "soil_dry",
        "400 m field, uniform 0.05 m³/m³: dry-soil neutron rate.",
        ("c01",),
        ORIGIN,
        terrain_size_m=SOIL_TERRAIN_SIZE_M,
        moisture=_uniform(DRY_MOISTURE_M3_M3),
        default_moisture_m3_m3=DRY_MOISTURE_M3_M3,
    ),
    SceneSpec(
        "soil_wet",
        "400 m field, uniform 0.40 m³/m³: wet-soil neutron rate.",
        ("c01",),
        ORIGIN,
        terrain_size_m=SOIL_TERRAIN_SIZE_M,
        moisture=_uniform(WET_MOISTURE_M3_M3),
        default_moisture_m3_m3=WET_MOISTURE_M3_M3,
    ),
    SceneSpec(
        "soil_patchy",
        "400 m field with a moist east half, a wet disc and a dry strip: footprint weighting while driving.",
        ("c01",),
        ORIGIN,
        terrain_size_m=SOIL_TERRAIN_SIZE_M,
        moisture=_patchy,
        default_moisture_m3_m3=PATCHY_BASE_M3_M3,
    ),
    SceneSpec(
        "bridge_garage_park",
        "Story demo site (T14): a 36 m bridge deck over a parking garage that sticks out to the south, eight"
        " defects in deck and roof (two stacked), in a 200 m park of varied soil moisture with wet soil under the"
        " bridge; four imaging pods and one neutron pod.",
        ("c01", "c02", "c03", "c04", "c05"),
        ((-10.0, 0.0), (6.0, 0.0), (9.0, -8.5), (13.5, 1.0), (40.0, 40.0)),
        terrain_size_m=SITE_TERRAIN_SIZE_M,
        moisture=_park,
        default_moisture_m3_m3=PARK_BASE_M3_M3,
        solids=site_solids(),
    ),
    SceneSpec(
        "person_near_detector",
        "One person (water cylinder) 1 m from the pod: hydrogen near the neutron module.",
        ("c01",),
        ORIGIN,
        solids=(_person(0, *PERSON_NEAR_DETECTOR_M),),
    ),
    SceneSpec(
        "crowd",
        "Twenty people on rings 2-8 m around the pod: many moving-scene objects (static in v0).",
        ("c01",),
        ORIGIN,
        solids=_crowd(),
    ),
)


def moisture_raster(spec: SceneSpec) -> MoistureRaster | None:
    """Return the raster of a soil scene, covering its terrain exactly."""
    if spec.moisture is None:
        return None
    cells = round(spec.terrain_size_m / RASTER_RESOLUTION_M)
    origin_m = -spec.terrain_size_m / 2
    centres = origin_m + RASTER_RESOLUTION_M * (np.arange(cells, dtype=np.float64) + 0.5)
    x_m, y_m = np.meshgrid(centres, centres)  # [iy, ix]
    metadata = {
        "provenance": "synthetic",
        "description": f"test scene {spec.name}: {spec.purpose}",
        "frame": "terrain prim (= map in the test scenes)",
    }
    return MoistureRaster(spec.moisture(x_m, y_m), (origin_m, origin_m), RASTER_RESOLUTION_M, metadata)


def _colour(material_id: str) -> Rgba:
    red, green, blue, alpha = COLOURS[material_id]
    return (red, green, blue, alpha)


def environment_yaml(spec: SceneSpec) -> str:
    """Return the environment file of a scene (the example of spec section 7 with this scene's pods)."""
    capsules = "".join(f'  - capsule_id: "{capsule}"\n' for capsule in spec.capsules)
    return f"""# cosmic_environment.yaml - interface version {INTERFACE_VERSION}
# Test scene {spec.name}: {spec.purpose}
interface_version: "{INTERFACE_VERSION}"

site:
  latitude_deg: 47.5
  longitude_deg: 19.0
  altitude_m: 150.0
  reference_pressure_pa: 101325.0

atmosphere:
  pressure_pa: 101325.0
  temperature_c: 15.0
  absolute_humidity_g_m3: 8.0

capsules:
{capsules}
cosmic_ray:
  intensity_scale: 1.0
  muon_generator: "ecomug_sea_level"
  muon_theta_max_deg: 80.0
  muon_energy_min_gev: 0.1
  muon_energy_max_gev: 1000.0

neutron:
  kernel_table: "tables/neutron_kernel_v0.h5"
  n0_counts_per_hour: 1000.0     # placeholder, needs_measurement

muon_detector:
  response_table: "tables/muon_response_v0.h5"
  energy_threshold_table: "tables/muon_emin_v0.h5"

simulation:
  time_acceleration: 100.0
  rng_seed: 20261123
  deterministic: true
"""


def write_scene(spec: SceneSpec, out_dir: Path) -> None:
    """Generate one scene directory."""
    out_dir.mkdir(parents=True, exist_ok=True)
    raster = moisture_raster(spec)
    stage, root = new_stage(str(out_dir / SCENE_FILE), ROOT)
    root.SetCustomDataByKey("cosmic:interfaceVersion", INTERFACE_VERSION)
    root.SetDocumentation(f"Munro test scene {spec.name}: {spec.purpose}")
    root.CreateAttribute(usd.ENVIRONMENT_CONFIG, Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath(f"./{ENVIRONMENT_FILE}"))
    base = f"/{ROOT}"
    terrain = define_mesh(stage, base, "terrain", _terrain(spec.terrain_size_m), _colour(TERRAIN_MATERIAL))
    terrain.CreateAttribute(materials.MATERIAL_ID, Sdf.ValueTypeNames.Token).Set(TERRAIN_MATERIAL)
    terrain.CreateAttribute(usd.SOIL_MOISTURE_DEFAULT, Sdf.ValueTypeNames.Float).Set(spec.default_moisture_m3_m3)
    terrain.CreateAttribute(usd.SOIL_BULK_DENSITY, Sdf.ValueTypeNames.Float).Set(SOIL_BULK_DENSITY_KG_M3)
    terrain.CreateAttribute(usd.LATTICE_WATER, Sdf.ValueTypeNames.Float).Set(LATTICE_WATER_KG_KG)
    if raster is not None:
        terrain.CreateAttribute(usd.SOIL_MOISTURE_MAP, Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath(f"./{RASTER_FILE}"))
        terrain.CreateAttribute(usd.SOIL_MOISTURE_MAP_RESOLUTION, Sdf.ValueTypeNames.Float).Set(raster.resolution_m)
        write_raster(out_dir / RASTER_FILE, raster)
    for solid in spec.solids:
        prim = define_mesh(stage, base, solid.path, solid.mesh, _colour(solid.material_id))
        prim.CreateAttribute(materials.MATERIAL_ID, Sdf.ValueTypeNames.Token).Set(solid.material_id)
        if solid.density_kg_m3 is not None:
            prim.CreateAttribute(materials.DENSITY, Sdf.ValueTypeNames.Float).Set(solid.density_kg_m3)
    stage.GetRootLayer().Save()
    (out_dir / ENVIRONMENT_FILE).write_text(environment_yaml(spec), encoding="utf-8")


def readme(specs: Sequence[SceneSpec]) -> str:
    """Return ``scenes/README.md``."""
    rows = []
    for spec in specs:
        positions = ", ".join(
            f"{capsule} ({x:g}, {y:g})" for capsule, (x, y) in zip(spec.capsules, spec.pod_positions_m, strict=True)
        )
        files = f"`{SCENE_FILE}`, `{ENVIRONMENT_FILE}`" + (f", `{RASTER_FILE}`" if spec.moisture else "")
        rows.append(f"| `{spec.name}` | {spec.purpose} | {positions} | {files} |")
    table = "\n".join(rows)
    return f"""# Test scenes

Generated by `cosmic-scene build-scenes scenes` (`python/cosmic_scene/src/cosmic_scene/scenes.py`); do not edit by
hand. CI regenerates them and fails on any difference, and checks each with `cosmic-scene check`.

Pods are not part of the scenes: their poses come from /tf (spec section 3), in tests from
`cosmic_pose_scripts` (T07). The suggested pod positions are `map` coordinates (x, y) in metres of
`capsule_footprint` on the ground (z = 0). The terrain is a {TERRAIN_DEPTH_M:g} m deep `soil_dry` block whose top face
is at z = 0; its frame is `map`. Soil moisture rasters use the `.npz` layout of `cosmic_scene.raster`
(QUESTIONS.md Q16); people are water cylinders (Q17).

| Scene | Purpose | Suggested pod positions (m) | Files |
| --- | --- | --- | --- |
{table}
"""


def write_all(out_dir: Path, specs: Sequence[SceneSpec] = SCENES) -> None:
    """Generate every scene and the README into ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for spec in specs:
        write_scene(spec, out_dir / spec.name)
    (out_dir / README_FILE).write_text(readme(specs), encoding="utf-8")
