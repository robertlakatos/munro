"""Scene validator: every error class is triggered by a deliberately broken scene."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import trimesh
from pxr import Sdf, UsdGeom, UsdPhysics

from cosmic_scene import materials, usd
from cosmic_scene.raster import MoistureRaster, write_raster
from cosmic_scene.validate import Code, Issue, Kind, Severity, has_errors, validate_stage


def codes(issues: list[Issue]) -> set[Code]:
    return {issue.code for issue in issues}


def open_box() -> trimesh.Trimesh:
    mesh = trimesh.creation.box((1.0, 1.0, 1.0))
    return trimesh.Trimesh(vertices=mesh.vertices, faces=mesh.faces[:-2])


def broken_scene(make_stage) -> Path:  # type: ignore[no-untyped-def]
    """A scene that contains one instance of every content error."""
    builder = make_stage("broken")
    builder.mesh("/World/untagged", material_id=None)
    builder.mesh("/World/unknown", material_id="unobtainium")
    builder.mesh("/World/negative_density", density_kg_m3=-5.0)
    builder.mesh("/World/open", open_box())
    bad = UsdGeom.Mesh.Define(builder.stage, "/World/bad_topology")
    bad.CreateFaceVertexCountsAttr([2])
    bad.GetPrim().CreateAttribute(materials.MATERIAL_ID, Sdf.ValueTypeNames.Token).Set("steel")
    UsdGeom.Sphere.Define(builder.stage, "/World/sphere")
    group = builder.xform("/World/group")
    group.CreateAttribute(materials.DENSITY, Sdf.ValueTypeNames.Float).Set(9000.0)
    builder.mesh("/World/group/child", material_id="aluminium")
    # Terrain with a misaligned raster (too large and with another cell size).
    ground = builder.mesh("/World/ground", trimesh.creation.box((10.0, 10.0, 1.0)), "soil_dry")
    ground.CreateAttribute(usd.SOIL_MOISTURE_DEFAULT, Sdf.ValueTypeNames.Float).Set(0.2)
    ground.CreateAttribute(usd.SOIL_BULK_DENSITY, Sdf.ValueTypeNames.Float).Set(1400.0)
    ground.CreateAttribute(usd.LATTICE_WATER, Sdf.ValueTypeNames.Float).Set(0.02)
    ground.CreateAttribute(usd.SOIL_MOISTURE_MAP, Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath("./moisture.npz"))
    ground.CreateAttribute(usd.SOIL_MOISTURE_MAP_RESOLUTION, Sdf.ValueTypeNames.Float).Set(1.0)
    write_raster(builder.directory / "moisture.npz", MoistureRaster(np.full((6, 6), 0.2), (-6.0, -6.0), 2.0))
    # A second terrain: missing attributes, raster that does not exist.
    other = builder.mesh("/World/other_ground", trimesh.creation.box((4.0, 4.0, 1.0)), "soil_dry")
    other.CreateAttribute(usd.SOIL_MOISTURE_MAP, Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath("./nowhere.npz"))
    # A third terrain whose raster is unreadable.
    (builder.directory / "junk.npz").write_bytes(b"junk")
    third = builder.mesh("/World/third_ground", trimesh.creation.box((4.0, 4.0, 1.0)), "soil_dry")
    for name, value in ((usd.SOIL_MOISTURE_DEFAULT, 0.1), (usd.SOIL_BULK_DENSITY, 1.0), (usd.LATTICE_WATER, 0.0)):
        third.CreateAttribute(name, Sdf.ValueTypeNames.Float).Set(value)
    third.CreateAttribute(usd.SOIL_MOISTURE_MAP, Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath("./junk.npz"))
    third.CreateAttribute(usd.SOIL_MOISTURE_MAP_RESOLUTION, Sdf.ValueTypeNames.Float).Set(1.0)
    # Wrong stage metadata and a broken environment file.
    UsdGeom.SetStageUpAxis(builder.stage, UsdGeom.Tokens.y)
    UsdPhysics.SetStageKilogramsPerUnit(builder.stage, 0.001)
    (builder.directory / "cosmic_environment.yaml").write_text("interface_version: 7\n", encoding="utf-8")
    path: Path = builder.save()
    return path


def test_a_broken_scene_triggers_every_content_error(make_stage) -> None:  # type: ignore[no-untyped-def]
    issues = validate_stage(broken_scene(make_stage))
    expected = set(Code) - {Code.UNREADABLE_STAGE, Code.MISSING_DEFAULT_PRIM, Code.MISSING_ENVIRONMENT_FILE}
    assert codes(issues) == expected
    assert has_errors(issues)
    by_path = {(issue.code, issue.path) for issue in issues}
    assert (Code.UNTAGGED_GEOMETRY, "/World/untagged") in by_path
    assert (Code.UNKNOWN_MATERIAL, "/World/unknown") in by_path
    assert (Code.INVALID_ATTRIBUTE, "/World/negative_density") in by_path
    assert (Code.OPEN_MESH_WITHOUT_THICKNESS, "/World/open") in by_path
    assert (Code.INVALID_MESH, "/World/bad_topology") in by_path
    assert (Code.UNSUPPORTED_GEOMETRY, "/World/sphere") in by_path
    assert (Code.OVERRIDE_FROM_OTHER_MATERIAL, "/World/group/child") in by_path
    assert (Code.RASTER_MISALIGNED, "/World/ground") in by_path
    assert (Code.MISSING_RASTER, "/World/other_ground") in by_path
    assert (Code.INVALID_TERRAIN, "/World/other_ground") in by_path
    assert (Code.INVALID_RASTER, "/World/third_ground") in by_path
    misaligned = [issue.message for issue in issues if issue.code is Code.RASTER_MISALIGNED]
    assert any("cell size" in message for message in misaligned)
    assert any("not inside the terrain extent" in message for message in misaligned)


def test_stage_level_errors(make_stage, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("no_default")
    builder.stage.ClearDefaultPrim()
    builder.stage.SetMetadata("metersPerUnit", 0.01)
    issues = validate_stage(builder.save())
    assert codes(issues) == {Code.MISSING_DEFAULT_PRIM, Code.MISSING_ENVIRONMENT_FILE, Code.BAD_UNITS}
    assert validate_stage(tmp_path / "missing.usda")[0].code is Code.UNREADABLE_STAGE


def test_missing_metadata_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "bare.usda"
    path.write_text('#usda 1.0\n(\n    defaultPrim = "World"\n)\n\ndef Xform "World"\n{\n}\n', encoding="utf-8")
    issues = validate_stage(path, Kind.ASSET)
    assert [str(issue) for issue in issues] == [
        "error bad_units <stage>: metersPerUnit must be 1, got not authored (USD assumes 0.01)",
        "error bad_up_axis <stage>: upAxis must be Z, got not authored (USD assumes Y)",
    ]


def test_environment_file_errors(make_stage) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("environment")
    root = builder.stage.GetDefaultPrim()
    root.GetAttribute("cosmic:environmentConfig").Set(Sdf.AssetPath("./elsewhere.yaml"))
    [issue] = validate_stage(builder.save())
    assert issue.code is Code.MISSING_ENVIRONMENT_FILE
    assert "not found" in issue.message
    root.RemoveProperty("cosmic:environmentConfig")
    [issue] = validate_stage(builder.save())
    assert issue.message == "cosmic:environmentConfig (asset) is not set"
    assert validate_stage(builder.save(), Kind.ASSET) == []


def test_clean_scene_and_warnings(make_stage) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("clean")
    builder.mesh("/World/box")
    shell = builder.mesh("/World/shell", open_box(), "polycarbonate")
    shell.CreateAttribute(materials.SHELL_THICKNESS, Sdf.ValueTypeNames.Float).Set(0.004)
    assert validate_stage(builder.save()) == []
    group = builder.xform("/World/group")
    group.CreateAttribute(materials.DENSITY, Sdf.ValueTypeNames.Float).Set(9000.0)
    builder.mesh("/World/group/child", material_id="aluminium")
    issues = validate_stage(builder.save())
    assert [issue.severity for issue in issues] == [Severity.WARNING]
    assert not has_errors(issues)


@pytest.mark.parametrize(
    ("name", "value"),
    [("zOverA", 1.5), ("hydrogenMassFraction", -0.1), ("radiationLength_m", 0.0), ("shellThickness_m", -1.0)],
)
def test_invalid_numeric_values(make_stage, name: str, value: float) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("values")
    builder.mesh("/World/box", **{name: value})
    issues = validate_stage(builder.save())
    assert Code.INVALID_ATTRIBUTE in codes(issues)


def test_wrongly_typed_attributes(make_stage) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("types")
    prim = builder.mesh("/World/box", material_id=None)
    prim.CreateAttribute(materials.MATERIAL_ID, Sdf.ValueTypeNames.Float).Set(1.0)
    prim.CreateAttribute(materials.DENSITY, Sdf.ValueTypeNames.String).Set("heavy")
    messages = [issue.message for issue in validate_stage(builder.save()) if issue.code is Code.INVALID_ATTRIBUTE]
    assert "cosmic:materialId must be a token" in messages
    assert any("cosmic:density_kg_m3 = 'heavy'" in message for message in messages)


def test_raster_problems_and_bad_resolution(make_stage) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("raster")
    ground = builder.mesh("/World/ground", trimesh.creation.box((10.0, 10.0, 1.0)), "soil_dry")
    for name, value in ((usd.SOIL_MOISTURE_DEFAULT, 1.5), (usd.SOIL_BULK_DENSITY, 1400.0), (usd.LATTICE_WATER, 0.0)):
        ground.CreateAttribute(name, Sdf.ValueTypeNames.Float).Set(value)
    ground.CreateAttribute(usd.SOIL_MOISTURE_MAP, Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath("./m.npz"))
    ground.CreateAttribute(usd.SOIL_MOISTURE_MAP_RESOLUTION, Sdf.ValueTypeNames.Float).Set(-1.0)
    write_raster(builder.directory / "m.npz", MoistureRaster(np.full((2, 2), 3.0), (-1.0, -1.0), 1.0))
    messages = [str(issue) for issue in validate_stage(builder.save())]
    assert any("cosmic:soilMoistureDefault" in m for m in messages)
    assert any("cosmic:soilMoistureMapResolution_m must be positive" in m for m in messages)
    assert any("invalid_raster" in m and "must lie in" in m for m in messages)


def test_terrain_without_geometry(make_stage) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("empty_terrain")
    ground = builder.xform("/World/ground")
    for name, value in ((usd.SOIL_MOISTURE_DEFAULT, 0.2), (usd.SOIL_BULK_DENSITY, 1400.0), (usd.LATTICE_WATER, 0.0)):
        ground.CreateAttribute(name, Sdf.ValueTypeNames.Float).Set(value)
    ground.CreateAttribute(usd.SOIL_MOISTURE_MAP, Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath("./m.npz"))
    ground.CreateAttribute(usd.SOIL_MOISTURE_MAP_RESOLUTION, Sdf.ValueTypeNames.Float).Set(1.0)
    write_raster(builder.directory / "m.npz", MoistureRaster(np.full((2, 2), 0.2), (-1.0, -1.0), 1.0))
    [issue] = validate_stage(builder.save())
    assert issue.code is Code.RASTER_MISALIGNED
    assert issue.message == "the terrain prim has no geometry"
