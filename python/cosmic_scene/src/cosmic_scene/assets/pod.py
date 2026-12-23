"""Pod v0 (ADR-0004, spec section 4): shell, dome, base skirt with foot, grip band, deck, detector head.

The pod stands on its flat foot; the root prim ``capsule_footprint`` is the contact point of the pod
axis with the surface below the foot. The detector head is referenced, unchanged, at
``detector_mount`` = (0, 0, 0.070) m.

QUESTION(Q15): spec section 4 leaves the exact skirt, foot and grip band geometry to T04 "with the
robot team". Until the robot team decides, the skirt is a 10 mm aluminium ring whose bottom face is
the annular foot, and the grip band is a 6 mm aluminium ring on the outside of the shell. Both are
watertight solids that touch the neighbouring parts only at faces, so ray crossings pair up.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Final

import numpy as np
import trimesh
from pxr import Sdf
from trimesh.creation import annulus, cylinder, revolve

from cosmic_core import INTERFACE_VERSION, frames
from cosmic_scene import materials
from cosmic_scene.assets import detector_head
from cosmic_scene.assets.common import (
    FrameTree,
    Part,
    Rgba,
    define_frames,
    define_mesh,
    gltf_scene,
    new_stage,
    pbr,
    set_float,
    set_material,
    translated,
)

USD_NAME: Final = "cosmic_pod_v0.usda"
GLB_NAME: Final = "cosmic_pod_v0.glb"
STL_NAME: Final = "cosmic_pod_v0.stl"
ROOT: Final = frames.CAPSULE_FOOTPRINT

# Spec section 4 (heights above the foot).
SHELL_OUTER_RADIUS_M: Final = 0.25
SHELL_THICKNESS_M: Final = 0.004
SKIRT_HEIGHT_M: Final = 0.060
SHELL_CYLINDER_TOP_Z_M: Final = 0.575
DOME_APEX_Z_M: Final = SHELL_CYLINDER_TOP_Z_M + SHELL_OUTER_RADIUS_M
DECK_RADIUS_M: Final = 0.244
DECK_THICKNESS_M: Final = 0.010
DECK_UNDERSIDE_Z_M: Final = SKIRT_HEIGHT_M
GRIP_BAND_BOTTOM_Z_M: Final = 0.42
GRIP_BAND_TOP_Z_M: Final = 0.48
# QUESTION(Q15): chosen in T04 until the robot team decides.
SKIRT_WALL_M: Final = 0.010
GRIP_BAND_THICKNESS_M: Final = 0.006

#: Tessellation (ring sections as in 0.1.0).
RING_SECTIONS: Final = 72
DOME_PROFILE_SEGMENTS: Final = 24
MASS_DIGITS: Final = 2

COLOURS: Final[Mapping[str, Rgba]] = MappingProxyType(
    {"polycarbonate": (0.85, 0.86, 0.88, 0.22), "aluminium": (0.70, 0.72, 0.75, 1.0)}
)

#: ``detector_mount`` as in the frame table of spec section 3 (top face of the deck).
_MOUNT: Final = frames.POD_FRAMES[frames.DETECTOR_MOUNT]
assert _MOUNT.translation_m is not None  # noqa: S101  (fixed in cosmic_core.frames)
FRAMES: Final = FrameTree(ROOT, MappingProxyType({frames.DETECTOR_MOUNT: (ROOT, _MOUNT.translation_m)}))


@dataclass(frozen=True)
class Pod:
    """Pod parts (in ``capsule_footprint`` coordinates), the detector head and the total mass."""

    parts: tuple[Part, ...]
    head: detector_head.DetectorHead
    mass_kg: float


def _ring(inner_m: float, outer_m: float, bottom_m: float, top_m: float) -> trimesh.Trimesh:
    height_m = top_m - bottom_m
    return translated(annulus(inner_m, outer_m, height_m, sections=RING_SECTIONS), (0, 0, bottom_m + height_m / 2))


def _dome() -> trimesh.Trimesh:
    """Open hemisphere of the outer shell radius (single surface, carries ``cosmic:shellThickness_m``).

    A surface of revolution of a quarter circle, so its rim lies exactly on the top of the shell cylinder
    with the same 72 sections. (The 0.1.0 capsule cut a UV sphere by face centre, which left the rim
    8 mm below the cylinder top and made dome and cylinder overlap.)
    """
    angles_rad = np.linspace(0.0, np.pi / 2, DOME_PROFILE_SEGMENTS + 1)
    profile = np.column_stack([SHELL_OUTER_RADIUS_M * np.cos(angles_rad), SHELL_OUTER_RADIUS_M * np.sin(angles_rad)])
    profile[-1, 0] = 0.0  # the apex lies exactly on the axis
    dome = revolve(profile, sections=RING_SECTIONS)
    return translated(dome, (0, 0, SHELL_CYLINDER_TOP_Z_M))


def _parts() -> tuple[Part, ...]:
    shell_inner_m = SHELL_OUTER_RADIUS_M - SHELL_THICKNESS_M
    deck = cylinder(radius=DECK_RADIUS_M, height=DECK_THICKNESS_M, sections=RING_SECTIONS)
    return (
        Part(
            ROOT,
            "shell/cylinder",
            _ring(shell_inner_m, SHELL_OUTER_RADIUS_M, SKIRT_HEIGHT_M, SHELL_CYLINDER_TOP_Z_M),
            "polycarbonate",
        ),
        Part(ROOT, "shell/dome", _dome(), "polycarbonate"),
        Part(
            ROOT,
            "base/skirt",
            _ring(SHELL_OUTER_RADIUS_M - SKIRT_WALL_M, SHELL_OUTER_RADIUS_M, 0.0, SKIRT_HEIGHT_M),
            "aluminium",
        ),
        Part(
            ROOT,
            "grip_band",
            _ring(
                SHELL_OUTER_RADIUS_M,
                SHELL_OUTER_RADIUS_M + GRIP_BAND_THICKNESS_M,
                GRIP_BAND_BOTTOM_Z_M,
                GRIP_BAND_TOP_Z_M,
            ),
            "aluminium",
        ),
        Part(ROOT, "deck", translated(deck, (0, 0, DECK_UNDERSIDE_Z_M + DECK_THICKNESS_M / 2)), "aluminium"),
    )


def part_mass_kg(part: Part) -> float:
    """Return the mass of a pod part; an open shell counts as area times shell thickness."""
    density = materials.LIBRARY[part.kind].density_kg_m3
    volume_m3 = part.mesh.volume if part.mesh.is_watertight else part.mesh.area * SHELL_THICKNESS_M
    return float(volume_m3 * density)


def build() -> Pod:
    """Return the pod parts, the detector head and the total mass."""
    parts = _parts()
    head = detector_head.build()
    mass_kg = sum(part_mass_kg(part) for part in parts) + head.mass_kg
    return Pod(parts, head, mass_kg)


def write_usd(pod: Pod, path: Path) -> None:
    """Write the master USD file; it references the detector head by relative path."""
    stage, root = new_stage(str(path), ROOT)
    root.SetCustomDataByKey("cosmic:interfaceVersion", INTERFACE_VERSION)
    root.SetDocumentation(
        "Cosmic detector pod v0 (ADR-0004): shell, dome, base skirt with flat foot, grip band, deck and "
        "the referenced detector head. Root = capsule_footprint, the contact point of the pod axis with the "
        "surface below the foot. SI units, Z up, X forward. Grip the pod only at the grip band."
    )
    set_float(root, "cosmic:podHeight_m", DOME_APEX_Z_M)
    set_float(root, "cosmic:gripBandBottom_m", GRIP_BAND_BOTTOM_Z_M)
    set_float(root, "cosmic:gripBandTop_m", GRIP_BAND_TOP_Z_M)
    paths = define_frames(stage, FRAMES, f"/{ROOT}")
    stage.GetPrimAtPath(paths[frames.DETECTOR_MOUNT]).GetReferences().AddReference(f"./{detector_head.USD_NAME}")
    for part in pod.parts:
        prim = define_mesh(stage, paths[part.frame], part.path, part.mesh, COLOURS[part.kind])
        set_material(prim, materials.LIBRARY[part.kind])
        if not part.mesh.is_watertight:
            prim.CreateAttribute(materials.SHELL_THICKNESS, Sdf.ValueTypeNames.Float).Set(SHELL_THICKNESS_M)
    set_float(root, "cosmic:assemblyMass_kg", round(pod.mass_kg, MASS_DIGITS))
    stage.GetRootLayer().Save()


def write(out_dir: Path) -> Pod:
    """Generate the USD, GLB and STL files of the pod into ``out_dir`` (the head must be there too)."""
    pod = build()
    write_usd(pod, out_dir / USD_NAME)
    scene = gltf_scene([FRAMES, detector_head.FRAMES])
    for part in pod.parts:
        mesh = part.mesh.copy()
        mesh.visual = pbr(COLOURS[part.kind], part.kind)
        node = part.path.replace("/", "__")
        scene.add_geometry(mesh, node_name=node, geom_name=node, parent_node_name=part.frame)
    detector_head.add_to_scene(scene, pod.head, prefix="detector__")
    scene.export(str(out_dir / GLB_NAME))
    mount = FRAMES.origin(frames.DETECTOR_MOUNT)
    solids = [part.mesh for part in pod.parts]
    solids += detector_head.solids_in(pod.head, (float(mount[0]), float(mount[1]), float(mount[2])))
    trimesh.util.concatenate(solids).export(str(out_dir / STL_NAME))
    return pod
