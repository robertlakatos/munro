"""Scene validator (spec sections 3, 6 and 7).

Every problem is an :class:`Issue` with a stable code from :class:`Code`. Errors make
``cosmic-scene check`` exit with status 1; warnings are reported but do not fail the check.

Two kinds of stage are checked:

* ``scene``: a complete scene; its default prim must name an environment file
  (``cosmic:environmentConfig``) that passes ``cosmic_core.config``;
* ``asset``: a component such as the pod, which is referenced into scenes and has no environment file.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final

import trimesh

from cosmic_core import config
from cosmic_scene import materials
from cosmic_scene.raster import RasterError, read_raster
from cosmic_scene.usd import GeometryPrim, Scene, Terrain, load_scene

#: Stage metadata of spec section 3.
METERS_PER_UNIT: Final = 1.0
KILOGRAMS_PER_UNIT: Final = 1.0
UP_AXIS: Final = "Z"
#: A raster edge may lie this far outside the terrain (float round-off of authored coordinates).
EXTENT_TOLERANCE_M: Final = 1e-6
#: Relative tolerance between the raster cell size and ``cosmic:soilMoistureMapResolution_m``.
RESOLUTION_RTOL: Final = 1e-9


class Code(StrEnum):
    """Issue codes."""

    UNREADABLE_STAGE = "unreadable_stage"
    BAD_UNITS = "bad_units"
    BAD_UP_AXIS = "bad_up_axis"
    MISSING_DEFAULT_PRIM = "missing_default_prim"
    MISSING_ENVIRONMENT_FILE = "missing_environment_file"
    INVALID_ENVIRONMENT_FILE = "invalid_environment_file"
    UNTAGGED_GEOMETRY = "untagged_geometry"
    UNKNOWN_MATERIAL = "unknown_material"
    INVALID_ATTRIBUTE = "invalid_attribute"
    OPEN_MESH_WITHOUT_THICKNESS = "open_mesh_without_thickness"
    INVALID_MESH = "invalid_mesh"
    UNSUPPORTED_GEOMETRY = "unsupported_geometry"
    INVALID_TERRAIN = "invalid_terrain"
    MISSING_RASTER = "missing_raster"
    INVALID_RASTER = "invalid_raster"
    RASTER_MISALIGNED = "raster_misaligned"
    OVERRIDE_FROM_OTHER_MATERIAL = "override_from_other_material"


class Severity(StrEnum):
    """Whether an issue fails the check."""

    ERROR = "error"
    WARNING = "warning"


WARNINGS: Final = frozenset({Code.OVERRIDE_FROM_OTHER_MATERIAL})


class Kind(StrEnum):
    """What is being checked."""

    SCENE = "scene"
    ASSET = "asset"


@dataclass(frozen=True, slots=True)
class Issue:
    """One problem: ``path`` is a prim path or ``<stage>``."""

    code: Code
    path: str
    message: str

    @property
    def severity(self) -> Severity:
        """Error or warning."""
        return Severity.WARNING if self.code in WARNINGS else Severity.ERROR

    def __str__(self) -> str:
        """Return ``severity code path: message``."""
        return f"{self.severity} {self.code} {self.path}: {self.message}"


STAGE: Final = "<stage>"


def _stage_metadata(scene: Scene) -> list[Issue]:
    issues = []
    if scene.meters_per_unit != METERS_PER_UNIT:
        shown = "not authored (USD assumes 0.01)" if scene.meters_per_unit is None else scene.meters_per_unit
        issues.append(Issue(Code.BAD_UNITS, STAGE, f"metersPerUnit must be 1, got {shown}"))
    if scene.kilograms_per_unit != KILOGRAMS_PER_UNIT:
        issues.append(Issue(Code.BAD_UNITS, STAGE, f"kilogramsPerUnit must be 1, got {scene.kilograms_per_unit}"))
    if scene.up_axis != UP_AXIS:
        shown_axis = "not authored (USD assumes Y)" if scene.up_axis is None else scene.up_axis
        issues.append(Issue(Code.BAD_UP_AXIS, STAGE, f"upAxis must be Z, got {shown_axis}"))
    if scene.default_prim is None:
        issues.append(Issue(Code.MISSING_DEFAULT_PRIM, STAGE, "the stage has no default prim"))
    return issues


def _environment(scene: Scene) -> list[Issue]:
    where = scene.default_prim or STAGE
    if scene.environment_config is None:
        return [Issue(Code.MISSING_ENVIRONMENT_FILE, where, "cosmic:environmentConfig (asset) is not set")]
    if scene.environment_config_resolved is None:
        message = f"environment file {scene.environment_config!r} not found"
        return [Issue(Code.MISSING_ENVIRONMENT_FILE, where, message)]
    _, problems = config.check_file(scene.environment_config_resolved)
    return [Issue(Code.INVALID_ENVIRONMENT_FILE, where, f"{scene.environment_config}: {p}") for p in problems]


def _attribute_values(prim: GeometryPrim) -> list[Issue]:
    issues = []
    material_id = prim.authored_values.get(materials.MATERIAL_ID)
    if material_id is not None and not isinstance(material_id, str):
        issues.append(Issue(Code.INVALID_ATTRIBUTE, prim.path, f"{materials.MATERIAL_ID} must be a token"))
    for name in (*materials.NUMERIC_ATTRIBUTES, materials.SHELL_THICKNESS):
        if name not in prim.authored_values:
            continue
        value = prim.authored_values[name]
        number = value if isinstance(value, int | float) and not isinstance(value, bool) else None
        if number is None or not materials.numeric_value_valid(name, float(number)):
            message = f"{name} = {value!r} (from {prim.sources[name]}) is not a valid value"
            issues.append(Issue(Code.INVALID_ATTRIBUTE, prim.path, message))
    return issues


def _inherited_overrides(prim: GeometryPrim) -> list[Issue]:
    """Warn when a numeric value is inherited from above the prim that sets the material id.

    Rule 1 of spec section 6 applies such a value, but it was probably meant for another material.
    """
    id_source = prim.sources.get(materials.MATERIAL_ID)
    if id_source is None:
        return []
    issues = []
    for name in materials.NUMERIC_ATTRIBUTES:
        source = prim.sources.get(name)
        if source is not None and source != id_source and id_source.startswith(source.rstrip("/") + "/"):
            message = f"{name} is inherited from {source}, above the prim {id_source} that sets the material"
            issues.append(Issue(Code.OVERRIDE_FROM_OTHER_MATERIAL, prim.path, message))
    return issues


def _geometry(prim: GeometryPrim) -> list[Issue]:
    issues = _attribute_values(prim)
    if prim.material_id is None:
        issues.append(Issue(Code.UNTAGGED_GEOMETRY, prim.path, "geometry without cosmic:materialId"))
    elif materials.library_material(prim.material_id) is None:
        known = ", ".join(materials.LIBRARY)
        message = f"unknown cosmic:materialId {prim.material_id!r}; known: {known}"
        issues.append(Issue(Code.UNKNOWN_MATERIAL, prim.path, message))
    issues.extend(_inherited_overrides(prim))
    if prim.mesh_problem is not None:
        issues.append(Issue(Code.INVALID_MESH, prim.path, prim.mesh_problem))
        return issues
    if prim.shell_thickness_m is None:
        mesh = trimesh.Trimesh(vertices=prim.vertices_m, faces=prim.faces, process=True)
        if not mesh.is_watertight:
            message = "mesh is not watertight and has no cosmic:shellThickness_m (spec section 6, rule 4)"
            issues.append(Issue(Code.OPEN_MESH_WITHOUT_THICKNESS, prim.path, message))
    return issues


def _positive(value: float | None) -> bool:
    return value is not None and math.isfinite(value) and value > 0.0


def _fraction(value: float | None) -> bool:
    return value is not None and math.isfinite(value) and 0.0 <= value <= 1.0


def _terrain(terrain: Terrain) -> list[Issue]:
    issues: list[Issue] = []
    checks = (
        ("cosmic:soilMoistureDefault (m³/m³) must be in [0, 1]", _fraction(terrain.default_m3_m3)),
        ("cosmic:soilBulkDensity_kg_m3 must be positive", _positive(terrain.bulk_density_kg_m3)),
        ("cosmic:latticeWater_kg_kg must be in [0, 1]", _fraction(terrain.lattice_water_kg_kg)),
    )
    issues.extend(Issue(Code.INVALID_TERRAIN, terrain.path, message) for message, ok in checks if not ok)
    if terrain.moisture_map is None:
        return issues
    if not _positive(terrain.resolution_m):
        issues.append(Issue(Code.INVALID_TERRAIN, terrain.path, "cosmic:soilMoistureMapResolution_m must be positive"))
    if terrain.moisture_map_resolved is None:
        message = f"soil moisture raster {terrain.moisture_map!r} not found"
        return [*issues, Issue(Code.MISSING_RASTER, terrain.path, message)]
    try:
        raster = read_raster(terrain.moisture_map_resolved)
    except RasterError as error:
        return [*issues, Issue(Code.INVALID_RASTER, terrain.path, str(error))]
    problems = raster.problems()
    issues.extend(Issue(Code.INVALID_RASTER, terrain.path, f"{terrain.moisture_map}: {p}") for p in problems)
    if problems:
        return issues
    if terrain.resolution_m is not None and not math.isclose(
        raster.resolution_m, terrain.resolution_m, rel_tol=RESOLUTION_RTOL
    ):
        message = f"raster cell size {raster.resolution_m} m differs from the attribute {terrain.resolution_m} m"
        issues.append(Issue(Code.RASTER_MISALIGNED, terrain.path, message))
    if terrain.local_extent_m is None:
        issues.append(Issue(Code.RASTER_MISALIGNED, terrain.path, "the terrain prim has no geometry"))
        return issues
    x_min, y_min, x_max, y_max = raster.extent_m
    t_min_x, t_min_y, t_max_x, t_max_y = terrain.local_extent_m
    tol = EXTENT_TOLERANCE_M
    inside = x_min >= t_min_x - tol and y_min >= t_min_y - tol and x_max <= t_max_x + tol and y_max <= t_max_y + tol
    if not inside:
        message = (
            f"raster extent {raster.extent_m} m is not inside the terrain extent {terrain.local_extent_m} m "
            "(terrain frame)"
        )
        issues.append(Issue(Code.RASTER_MISALIGNED, terrain.path, message))
    return issues


def validate_scene(scene: Scene, kind: Kind = Kind.SCENE) -> list[Issue]:
    """Return every issue of a loaded scene, in a stable order."""
    issues = _stage_metadata(scene)
    if kind is Kind.SCENE:
        issues.extend(_environment(scene))
    for prim in scene.geometry:
        issues.extend(_geometry(prim))
    issues.extend(
        Issue(Code.UNSUPPORTED_GEOMETRY, path, f"{type_name} prims are not supported; convert to UsdGeom.Mesh")
        for path, type_name in scene.unsupported
    )
    for terrain in scene.terrains:
        issues.extend(_terrain(terrain))
    return issues


def validate_stage(path: Path, kind: Kind = Kind.SCENE) -> list[Issue]:
    """Load and check a stage file."""
    try:
        scene = load_scene(path)
    except ValueError as error:
        return [Issue(Code.UNREADABLE_STAGE, STAGE, str(error))]
    return validate_scene(scene, kind)


def has_errors(issues: list[Issue]) -> bool:
    """Return whether any issue is an error."""
    return any(issue.severity is Severity.ERROR for issue in issues)
