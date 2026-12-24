"""Fixtures for cosmic_scene: a small builder for test stages."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
import trimesh
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics, Vt


class StageBuilder:
    """Builds a scene stage with SI metadata, a default prim and an environment file."""

    def __init__(self, directory: Path, environment_text: str) -> None:
        """Create ``scene.usda`` and ``cosmic_environment.yaml`` in ``directory``."""
        self.directory = directory
        self.path = directory / "scene.usda"
        (directory / "cosmic_environment.yaml").write_text(environment_text, encoding="utf-8")
        self.stage = Usd.Stage.CreateNew(str(self.path))
        UsdGeom.SetStageUpAxis(self.stage, UsdGeom.Tokens.z)
        UsdGeom.SetStageMetersPerUnit(self.stage, 1.0)
        UsdPhysics.SetStageKilogramsPerUnit(self.stage, 1.0)
        root = UsdGeom.Xform.Define(self.stage, "/World").GetPrim()
        self.stage.SetDefaultPrim(root)
        root.CreateAttribute("cosmic:environmentConfig", Sdf.ValueTypeNames.Asset).Set(
            Sdf.AssetPath("./cosmic_environment.yaml")
        )

    def xform(self, path: str, translation_m: Sequence[float] = (0.0, 0.0, 0.0)) -> Any:
        """Define a translated Xform."""
        xform = UsdGeom.Xform.Define(self.stage, path)
        xform.AddTranslateOp().Set(Gf.Vec3d(*translation_m))
        return xform.GetPrim()

    def mesh(
        self,
        path: str,
        mesh: trimesh.Trimesh | None = None,
        material_id: str | None = "concrete",
        **attributes: float,
    ) -> Any:
        """Define a mesh prim (a unit box by default) with a material id and float attributes."""
        mesh = trimesh.creation.box((1.0, 1.0, 1.0)) if mesh is None else mesh
        usd_mesh = UsdGeom.Mesh.Define(self.stage, path)
        usd_mesh.CreatePointsAttr(Vt.Vec3fArray([Gf.Vec3f(*map(float, v)) for v in mesh.vertices]))
        usd_mesh.CreateFaceVertexCountsAttr(Vt.IntArray([3] * len(mesh.faces)))
        usd_mesh.CreateFaceVertexIndicesAttr(Vt.IntArray([int(i) for i in mesh.faces.flatten()]))
        prim = usd_mesh.GetPrim()
        if material_id is not None:
            prim.CreateAttribute("cosmic:materialId", Sdf.ValueTypeNames.Token).Set(material_id)
        for name, value in attributes.items():
            prim.CreateAttribute(f"cosmic:{name}", Sdf.ValueTypeNames.Float).Set(value)
        return prim

    def save(self) -> Path:
        """Save the stage and return its path."""
        self.stage.GetRootLayer().Save()
        return self.path


@pytest.fixture
def environment_text(repo_root: Path) -> str:
    """The valid environment file of the open_sky test scene."""
    return (repo_root / "scenes" / "open_sky" / "cosmic_environment.yaml").read_text(encoding="utf-8")


@pytest.fixture
def make_stage(tmp_path: Path, environment_text: str) -> Callable[[str], StageBuilder]:
    """Return a factory of stage builders, each in its own directory."""

    def factory(name: str) -> StageBuilder:
        directory = tmp_path / name
        directory.mkdir()
        return StageBuilder(directory, environment_text)

    return factory
