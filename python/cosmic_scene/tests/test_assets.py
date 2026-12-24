"""Pod and detector head assets (ADR-0004, spec sections 3 and 4)."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import trimesh
from pxr import UsdGeom

from cosmic_core import frames
from cosmic_scene import assets, usd
from cosmic_scene.assets import detector_head, pod
from cosmic_scene.validate import Kind, validate_stage

GENERATED = (
    detector_head.USD_NAME,
    detector_head.GLB_NAME,
    detector_head.STL_NAME,
    pod.USD_NAME,
    pod.GLB_NAME,
    pod.STL_NAME,
)


@pytest.fixture(scope="module")
def generated(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Generate the assets once into a temporary directory."""
    out_dir = tmp_path_factory.mktemp("assets")
    assets.write_all(out_dir)
    return out_dir


@pytest.mark.parametrize("name", GENERATED)
def test_assets_regenerate_byte_identically(generated: Path, repo_root: Path, name: str) -> None:
    committed = repo_root / "assets" / "cosmic_v0" / name
    assert (generated / name).read_bytes() == committed.read_bytes(), (
        f"regenerate {name} with cosmic-scene build-assets"
    )


def test_detector_head_matches_the_0_1_0_files(repo_root: Path) -> None:
    # The head is unchanged since 0.1.0: the committed files are the ones build_detector_head.py made.
    usda = (repo_root / "assets" / "cosmic_v0" / detector_head.USD_NAME).read_text(encoding="utf-8")
    assert 'string interfaceVersion = "0.1.0"' in usda
    assert (repo_root / "assets" / "cosmic_v0" / "build_detector_head.py").is_file()
    assert (repo_root / "assets" / "cosmic_v0" / "cosmic_capsule_v0.usda").is_file()


def test_pod_frames_match_cosmic_core(generated: Path) -> None:
    stage = usd.open_stage(generated / pod.USD_NAME)
    cache = UsdGeom.XformCache()
    found = {}
    for prim in stage.Traverse():
        if prim.GetName() in frames.POD_FRAMES:
            found[prim.GetName()] = np.array(cache.GetLocalToWorldTransform(prim).ExtractTranslation())
    assert set(found) == set(frames.POD_FRAMES)
    for name, origin in found.items():
        expected = (
            (0.0, 0.0, 0.0)
            if name == frames.CAPSULE_FOOTPRINT
            else frames.translation_m(name, frames.CAPSULE_FOOTPRINT)
        )
        assert origin == pytest.approx(expected, abs=1e-12), name


def _bounds(scene: usd.Scene, suffix: str) -> tuple[np.ndarray, np.ndarray]:
    [prim] = [p for p in scene.geometry if p.path.endswith(suffix)]
    return prim.vertices_m.min(axis=0), prim.vertices_m.max(axis=0)


def test_pod_geometry_matches_spec(generated: Path) -> None:
    scene = usd.load_scene(generated / pod.USD_NAME)
    tol = 1e-6
    low, high = _bounds(scene, "/shell/dome")
    assert high[2] == pytest.approx(0.825, abs=1e-6)  # dome apex = pod height
    assert low[2] == pytest.approx(0.575, abs=tol)
    low, high = _bounds(scene, "/shell/cylinder")
    assert (low[2], high[2]) == pytest.approx((0.060, 0.575), abs=tol)
    assert high[0] == pytest.approx(0.25, abs=tol)
    low, high = _bounds(scene, "/base/skirt")
    assert (low[2], high[2]) == pytest.approx((0.0, 0.060), abs=tol)
    assert high[0] <= 0.25 + tol  # within the 0.50 m shell outline
    low, high = _bounds(scene, "/deck")
    assert (low[2], high[2]) == pytest.approx((0.060, 0.070), abs=tol)
    assert high[0] == pytest.approx(0.244, abs=tol)
    low, high = _bounds(scene, "/grip_band")
    assert (low[2], high[2]) == pytest.approx((0.42, 0.48), abs=tol)
    low, high = _bounds(scene, "muon_detector_link/tracker/plane_0/support_plate")
    assert low[2] == pytest.approx(0.210, abs=tol)


def test_detector_envelope_below_the_dome(generated: Path) -> None:
    scene = usd.load_scene(generated / pod.USD_NAME)
    head_top_m = max(float(p.vertices_m[:, 2].max()) for p in scene.geometry if "/detector_mount/" in p.path)
    assert head_top_m == pytest.approx(0.553, abs=1e-6)  # spec section 4
    assert head_top_m < pod.SHELL_CYLINDER_TOP_Z_M


def test_pod_parts_and_mass() -> None:
    built = pod.build()
    assert [part.path for part in built.parts] == ["shell/cylinder", "shell/dome", "base/skirt", "grip_band", "deck"]
    open_parts = [part.path for part in built.parts if not part.mesh.is_watertight]
    assert open_parts == ["shell/dome"]
    assert math.isclose(built.head.mass_kg, 19.23, abs_tol=0.01)  # spec section 4: ≈ 19.2 kg
    assert 30.0 < built.mass_kg < 40.0
    assert math.isclose(built.mass_kg, sum(pod.part_mass_kg(p) for p in built.parts) + built.head.mass_kg)


def test_assets_pass_the_validator(generated: Path, repo_root: Path) -> None:
    for path in (generated / pod.USD_NAME, generated / detector_head.USD_NAME):
        assert validate_stage(path, Kind.ASSET) == []
    assert validate_stage(repo_root / "assets" / "cosmic_v0" / "cosmic_capsule_v0.usda", Kind.ASSET) == []


def test_dome_is_an_open_shell_with_thickness(generated: Path) -> None:
    scene = usd.load_scene(generated / pod.USD_NAME)
    [dome] = [p for p in scene.geometry if p.path.endswith("/shell/dome")]
    assert dome.shell_thickness_m == pytest.approx(pod.SHELL_THICKNESS_M)
    assert dome.material is not None
    assert dome.material.material_id == "polycarbonate"


def test_non_watertight_head_part_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    def open_box(_size: object) -> trimesh.Trimesh:
        mesh = trimesh.creation.box((1.0, 1.0, 1.0))
        return trimesh.Trimesh(vertices=mesh.vertices, faces=mesh.faces[:-1])

    monkeypatch.setattr(detector_head, "box", open_box)
    with pytest.raises(ValueError, match="is not watertight"):
        detector_head.build()
