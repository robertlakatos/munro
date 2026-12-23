"""Load a USD stage and resolve its ``cosmic:*`` attributes (spec sections 3 and 6).

* Attributes on a prim apply to all its descendants unless a descendant sets its own (rule 1); each
  attribute is looked up separately, nearest authored value first.
* Only ``cosmic:materialId`` is mandatory; missing numeric attributes come from the material library
  (rule 2).
* Prims whose computed purpose is ``guide`` are reserved volumes and are ignored (rule 4).
* Geometry is returned as world-space triangle meshes at a given time code, so moving objects can be
  sampled at any time (CLAUDE.md section 3: the API does not assume a static scene).

Only ``UsdGeom.Mesh`` prims are read; other geometric prims (``Cube``, ``Sphere``, ...) are listed as
unsupported, so a scene author converts them to meshes instead of having them silently ignored.

The stage is opened read-only in the sense that nothing is ever written back.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import numpy as np
import numpy.typing as npt
from pxr import Sdf, Usd, UsdGeom, UsdPhysics

from cosmic_scene import materials
from cosmic_scene.materials import Material

#: Attribute on the default prim naming the environment file (spec section 7).
ENVIRONMENT_CONFIG: Final = "cosmic:environmentConfig"
# Terrain attributes of spec section 6.
SOIL_MOISTURE_MAP: Final = "cosmic:soilMoistureMap"
SOIL_MOISTURE_MAP_RESOLUTION: Final = "cosmic:soilMoistureMapResolution_m"
SOIL_MOISTURE_DEFAULT: Final = "cosmic:soilMoistureDefault"
SOIL_BULK_DENSITY: Final = "cosmic:soilBulkDensity_kg_m3"
LATTICE_WATER: Final = "cosmic:latticeWater_kg_kg"
TERRAIN_ATTRIBUTES: Final = (
    SOIL_MOISTURE_MAP,
    SOIL_MOISTURE_MAP_RESOLUTION,
    SOIL_MOISTURE_DEFAULT,
    SOIL_BULK_DENSITY,
    LATTICE_WATER,
)
TRIANGLE: Final = 3
MATRIX_SIZE: Final = 4

FloatArray = npt.NDArray[np.float64]
IndexArray = npt.NDArray[np.int64]


@dataclass(frozen=True)
class GeometryPrim:
    """One mesh prim with its resolved material and world-space triangles."""

    path: str
    material_id: str | None
    """Resolved ``cosmic:materialId`` (``None``: untagged)."""
    material: Material | None
    """Library entry with the authored overrides applied (``None``: untagged or unknown id)."""
    shell_thickness_m: float | None
    vertices_m: FloatArray
    faces: IndexArray
    sources: Mapping[str, str] = field(default_factory=dict)
    """Attribute name -> path of the prim it was inherited from (authored attributes only)."""
    authored_values: Mapping[str, object] = field(default_factory=dict)
    """Resolved authored ``cosmic:*`` values before validation."""
    mesh_problem: str | None = None
    """Why the topology could not be read (then ``faces`` is empty)."""


@dataclass(frozen=True)
class Terrain:
    """A prim that carries terrain attributes (spec section 6)."""

    path: str
    moisture_map: str | None
    """The authored asset path of ``cosmic:soilMoistureMap``."""
    moisture_map_resolved: Path | None
    """The resolved file, or ``None`` if it was not found."""
    resolution_m: float | None
    default_m3_m3: float | None
    bulk_density_kg_m3: float | None
    lattice_water_kg_kg: float | None
    local_extent_m: tuple[float, float, float, float] | None
    """``(x_min, y_min, x_max, y_max)`` of the prim's geometry in its own frame."""
    local_to_world: FloatArray


@dataclass(frozen=True)
class MaterialMesh:
    """All triangles of one material (and shell thickness), merged in world space."""

    material: Material
    shell_thickness_m: float | None
    vertices_m: FloatArray
    faces: IndexArray
    prim_paths: tuple[str, ...]


@dataclass(frozen=True)
class Scene:
    """What the emulator needs from a stage."""

    path: Path
    meters_per_unit: float | None
    """Authored ``metersPerUnit`` (``None``: not authored, USD then assumes centimetres)."""
    up_axis: str | None
    """Authored ``upAxis`` (``None``: not authored, USD then assumes Y)."""
    kilograms_per_unit: float
    default_prim: str | None
    environment_config: str | None
    """The authored asset path of ``cosmic:environmentConfig`` on the default prim."""
    environment_config_resolved: Path | None
    geometry: tuple[GeometryPrim, ...]
    unsupported: tuple[tuple[str, str], ...]
    """``(path, type name)`` of geometric prims that are not meshes."""
    terrains: tuple[Terrain, ...]

    def meshes_by_material(self) -> list[MaterialMesh]:
        """Merge the tagged geometry per (material, shell thickness), in prim order."""
        groups: dict[tuple[Material, float | None], list[GeometryPrim]] = {}
        for prim in self.geometry:
            if prim.material is not None and prim.mesh_problem is None:
                groups.setdefault((prim.material, prim.shell_thickness_m), []).append(prim)
        merged = []
        for (material, thickness_m), prims in groups.items():
            offsets = np.cumsum([0] + [len(prim.vertices_m) for prim in prims[:-1]])
            vertices = np.concatenate([prim.vertices_m for prim in prims]).reshape(-1, TRIANGLE)
            faces = np.concatenate([prim.faces + offset for prim, offset in zip(prims, offsets, strict=True)]).reshape(
                -1, TRIANGLE
            )
            merged.append(MaterialMesh(material, thickness_m, vertices, faces, tuple(p.path for p in prims)))
        return merged


def _time_code(time_s: float | None) -> Any:
    return Usd.TimeCode.Default() if time_s is None else Usd.TimeCode(time_s)


def _authored(prim: Any, name: str, time: Any) -> tuple[bool, object]:
    attribute = prim.GetAttribute(name)
    if attribute and attribute.HasAuthoredValue():
        return True, attribute.Get(time)
    return False, None


def _inherited(prim: Any, name: str, time: Any) -> tuple[str, object] | None:
    """Return ``(source path, value)`` of the nearest authored value on ``prim`` or an ancestor."""
    current = prim
    while current and not current.IsPseudoRoot():
        found, value = _authored(current, name, time)
        if found:
            return str(current.GetPath()), value
        current = current.GetParent()
    return None


def _as_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _resolve_material(prim: Any, time: Any) -> tuple[str | None, Material | None, dict[str, str], dict[str, object]]:
    sources: dict[str, str] = {}
    values: dict[str, object] = {}
    names = (materials.MATERIAL_ID, *materials.NUMERIC_ATTRIBUTES, materials.SHELL_THICKNESS)
    for name in names:
        found = _inherited(prim, name, time)
        if found is not None:
            sources[name], values[name] = found
    raw_id = values.get(materials.MATERIAL_ID)
    material_id = str(raw_id) if raw_id is not None else None
    library = materials.library_material(material_id) if material_id is not None else None
    if library is None:
        return material_id, None, sources, values
    overrides = {
        field_name: float(number)
        for name, field_name in materials.NUMERIC_ATTRIBUTES.items()
        if (number := _as_float(values.get(name))) is not None
    }
    resolved = Material(
        library.material_id,
        overrides.get("density_kg_m3", library.density_kg_m3),
        overrides.get("radiation_length_m", library.radiation_length_m),
        overrides.get("z_over_a", library.z_over_a),
        overrides.get("hydrogen_mass_fraction", library.hydrogen_mass_fraction),
        estimate=library.estimate,
    )
    return material_id, resolved, sources, values


def _triangles(mesh: Any, time: Any) -> tuple[FloatArray, IndexArray, str | None]:
    points = mesh.GetPointsAttr().Get(time)
    counts = mesh.GetFaceVertexCountsAttr().Get(time)
    indices = mesh.GetFaceVertexIndicesAttr().Get(time)
    vertices = np.array(points if points is not None else [], dtype=np.float64).reshape(-1, TRIANGLE)
    counts_array = np.array(counts if counts is not None else [], dtype=np.int64)
    index_array = np.array(indices if indices is not None else [], dtype=np.int64)
    empty: IndexArray = np.zeros((0, TRIANGLE), dtype=np.int64)
    if counts_array.size == 0:
        return vertices, empty, "mesh has no faces"
    if np.any(counts_array < TRIANGLE):
        return vertices, empty, "faces with fewer than 3 vertices"
    if int(counts_array.sum()) != index_array.size:
        return vertices, empty, "faceVertexCounts do not match faceVertexIndices"
    if index_array.size and (index_array.min() < 0 or index_array.max() >= len(vertices)):
        return vertices, empty, "faceVertexIndices out of range"
    holes = mesh.GetHoleIndicesAttr().Get(time)
    if holes is not None and len(holes) > 0:
        return vertices, empty, "holeIndices are not supported"
    triangles: list[tuple[int, int, int]] = []
    start = 0
    for count in counts_array.tolist():
        face = index_array[start : start + count].tolist()
        triangles.extend((face[0], face[k], face[k + 1]) for k in range(1, count - 1))  # fan triangulation
        start += count
    faces = np.array(triangles, dtype=np.int64).reshape(-1, TRIANGLE)
    if mesh.GetOrientationAttr().Get(time) == UsdGeom.Tokens.leftHanded:
        faces = faces[:, ::-1].copy()
    return vertices, faces, None


def _matrix(gf_matrix: Any) -> FloatArray:
    return np.array(gf_matrix, dtype=np.float64).reshape(MATRIX_SIZE, MATRIX_SIZE)


def to_world(vertices: FloatArray, local_to_world: FloatArray) -> FloatArray:
    """Transform points with a USD (row-vector) local-to-world matrix."""
    return vertices @ local_to_world[:TRIANGLE, :TRIANGLE] + local_to_world[TRIANGLE, :TRIANGLE]


def _asset(value: object) -> tuple[str | None, Path | None]:
    if not isinstance(value, Sdf.AssetPath):
        return None, None
    resolved = Path(value.resolvedPath) if value.resolvedPath else None
    return value.path, resolved if resolved is not None and resolved.is_file() else None


def _prims(stage: Any) -> Iterator[Any]:
    yield from stage.Traverse(Usd.TraverseInstanceProxies(Usd.PrimDefaultPredicate))


def _is_guide(prim: Any) -> bool:
    imageable = UsdGeom.Imageable(prim)
    return bool(imageable) and imageable.ComputePurpose() == UsdGeom.Tokens.guide


def _terrain(prim: Any, time: Any, xform_cache: Any, bbox_cache: Any) -> Terrain:
    values = {name: _authored(prim, name, time)[1] for name in TERRAIN_ATTRIBUTES}
    moisture_map, resolved = _asset(values[SOIL_MOISTURE_MAP])
    box = bbox_cache.ComputeUntransformedBound(prim).ComputeAlignedRange()
    extent = None
    if not box.IsEmpty():
        low, high = box.GetMin(), box.GetMax()
        extent = (float(low[0]), float(low[1]), float(high[0]), float(high[1]))
    return Terrain(
        path=str(prim.GetPath()),
        moisture_map=moisture_map,
        moisture_map_resolved=resolved,
        resolution_m=_as_float(values[SOIL_MOISTURE_MAP_RESOLUTION]),
        default_m3_m3=_as_float(values[SOIL_MOISTURE_DEFAULT]),
        bulk_density_kg_m3=_as_float(values[SOIL_BULK_DENSITY]),
        lattice_water_kg_kg=_as_float(values[LATTICE_WATER]),
        local_extent_m=extent,
        local_to_world=_matrix(xform_cache.GetLocalToWorldTransform(prim)),
    )


def open_stage(path: Path) -> Any:
    """Open a stage with all payloads loaded.

    Raises:
        ValueError: if the file cannot be opened as a USD stage.
    """
    try:
        stage = Usd.Stage.Open(str(path), Usd.Stage.LoadAll)
    except Exception as error:  # pxr raises Tf.ErrorException, which is not importable as a type
        raise ValueError(f"cannot open USD stage {path}: {error}") from error
    if stage is None:
        raise ValueError(f"cannot open USD stage {path}")
    return stage


def load_scene(path: Path, time_s: float | None = None) -> Scene:
    """Load a stage and resolve everything the emulator and the validator need.

    Args:
        path: the USD file.
        time_s: time code to sample (``None``: the default time).

    Raises:
        ValueError: if the file cannot be opened as a USD stage.
    """
    stage = open_stage(path)
    time = _time_code(time_s)
    xform_cache = UsdGeom.XformCache(time)
    bbox_cache = UsdGeom.BBoxCache(time, [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
    geometry: list[GeometryPrim] = []
    unsupported: list[tuple[str, str]] = []
    terrains: list[Terrain] = []
    for prim in _prims(stage):
        if any(_authored(prim, name, time)[0] for name in TERRAIN_ATTRIBUTES):
            terrains.append(_terrain(prim, time, xform_cache, bbox_cache))
        if not prim.IsA(UsdGeom.Gprim) or _is_guide(prim):
            continue
        if not prim.IsA(UsdGeom.Mesh):
            unsupported.append((str(prim.GetPath()), str(prim.GetTypeName())))
            continue
        material_id, material, sources, values = _resolve_material(prim, time)
        vertices, faces, problem = _triangles(UsdGeom.Mesh(prim), time)
        world = to_world(vertices, _matrix(xform_cache.GetLocalToWorldTransform(prim)))
        thickness = _as_float(values.get(materials.SHELL_THICKNESS))
        geometry.append(
            GeometryPrim(str(prim.GetPath()), material_id, material, thickness, world, faces, sources, values, problem)
        )
    root = stage.GetDefaultPrim()
    config, config_resolved = (None, None)
    if root:
        config, config_resolved = _asset(_authored(root, ENVIRONMENT_CONFIG, time)[1])
    return Scene(
        path=path,
        meters_per_unit=float(stage.GetMetadata("metersPerUnit"))
        if stage.HasAuthoredMetadata("metersPerUnit")
        else None,
        up_axis=str(stage.GetMetadata("upAxis")) if stage.HasAuthoredMetadata("upAxis") else None,
        kilograms_per_unit=float(UsdPhysics.GetStageKilogramsPerUnit(stage)),
        default_prim=str(root.GetPath()) if root else None,
        environment_config=config,
        environment_config_resolved=config_resolved,
        geometry=tuple(geometry),
        unsupported=tuple(unsupported),
        terrains=tuple(terrains),
    )
