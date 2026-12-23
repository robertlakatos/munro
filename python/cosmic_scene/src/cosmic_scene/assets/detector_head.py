"""Detector head v0: muon tracker, neutron module, DAQ board, IMU and frame as one rigid asset.

Typed port of ``assets/cosmic_v0/build_detector_head.py`` (interface 0.1.0). The detector is unchanged
since 0.1.0 (spec section 4), so the generated files are byte-identical to the 0.1.0 ones.

Root prim ``detector_mount``: centre of the bottom face of the mounting plate. SI units, Z up, X forward.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Final

import trimesh
from pxr import Sdf
from trimesh.creation import box, cylinder

from cosmic_core import channels
from cosmic_scene import materials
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

#: The detector head carries the 0.1.0 interface version: it has not changed since.
INTERFACE_VERSION: Final = "0.1.0"
USD_NAME: Final = "cosmic_detector_head_v0.usda"
GLB_NAME: Final = "cosmic_detector_head_v0.glb"
STL_NAME: Final = "cosmic_detector_head_v0.stl"
ROOT: Final = "detector_mount"

#: Values the 0.1.0 head authored where they differ from the library; fr4_pcb X0 ≈ 0.175 m (spec §6).
AUTHORED_OVERRIDES: Final[Mapping[str, Mapping[str, float]]] = MappingProxyType(
    {"fr4_pcb": MappingProxyType({materials.RADIATION_LENGTH: 0.1747})}
)

COLOURS: Final[Mapping[str, Rgba]] = MappingProxyType(
    {
        "polystyrene_scintillator": (0.80, 0.78, 0.98, 1.0),
        "hdpe": (0.95, 0.95, 0.92, 0.55),
        "aluminium": (0.70, 0.72, 0.75, 1.0),
        "lif_zns_scintillator": (0.98, 0.78, 0.46, 1.0),
        "fr4_pcb": (0.35, 0.65, 0.25, 1.0),
    }
)

# Key dimensions (spec section 4).
MOUNT_PLATE_RADIUS_M: Final = 0.242
MOUNT_PLATE_THICKNESS_M: Final = 0.006
MODERATOR_OUTER_M: Final = (0.30, 0.30, 0.10)
MODERATOR_WALL_M: Final = 0.025
SENSOR_LAYER_SIZE_M: Final = 0.25
SENSOR_LAYER_THICKNESS_M: Final = 0.0023
SENSOR_LAYER_Z_M: Final = (-0.010, 0.010)
BAR_WIDTH_M: Final = channels.BAR_WIDTH_M
BAR_THICKNESS_M: Final = channels.BAR_THICKNESS_M
BARS_PER_LAYER: Final = channels.NUM_BARS
#: Bars are modelled 2 % narrower than their pitch, leaving a gap for the wrapping.
BAR_FILL_FRACTION: Final = 0.98
PLANE_SIZE_M: Final = BAR_WIDTH_M * BARS_PER_LAYER
PLANE_PITCH_M: Final = channels.PLANE_PITCH_M
SUPPORT_PLATE_THICKNESS_M: Final = channels.SUPPORT_PLATE_THICKNESS_M
NUM_PLANES: Final = channels.NUM_PLANES
GAP_ABOVE_MODERATOR_M: Final = 0.034
POST_OFFSET_M: Final = 0.167
POST_RADIUS_M: Final = 0.004
#: Posts extend this far above the top plane.
POST_OVERHANG_M: Final = 0.02
FE_BOARD_LENGTH_M: Final = 0.31
FE_BOARD_CENTER_M: Final = -0.0025
FE_BOARD_OFFSET_M: Final = 0.166
FE_BOARD_HEIGHT_M: Final = 0.05
FE_BOARD_Z_M: Final = 0.012
PCB_THICKNESS_M: Final = 0.002
DAQ_BOARD_SIZE_M: Final = (PCB_THICKNESS_M, 0.24, 0.20)
DAQ_BOARD_X_M: Final = -0.168
DAQ_BOARD_Z_ABOVE_TRACKER_M: Final = 0.12
IMU_BOARD_SIZE_M: Final = (0.02, 0.02, 0.005)
IMU_OFFSET_M: Final = (-0.14, -0.14, -0.005)
MOUNT_PLATE_SECTIONS: Final = 64
POST_SECTIONS: Final = 24
#: Corner signs of the four posts, in the 0.1.0 order.
POST_CORNERS: Final = ((1, 1), (-1, 1), (-1, -1), (1, -1))
HEIGHT_DIGITS: Final = 3
MASS_DIGITS: Final = 2

NEUTRON_CENTER_Z_M: Final = MOUNT_PLATE_THICKNESS_M + MODERATOR_OUTER_M[2] / 2
MUON_DETECTOR_Z_M: Final = MOUNT_PLATE_THICKNESS_M + MODERATOR_OUTER_M[2] + GAP_ABOVE_MODERATOR_M
TRACKER_TOP_Z_M: Final = (
    MUON_DETECTOR_Z_M + (NUM_PLANES - 1) * PLANE_PITCH_M + SUPPORT_PLATE_THICKNESS_M + 2 * BAR_THICKNESS_M
)
ASSEMBLY_HEIGHT_M: Final = TRACKER_TOP_Z_M + POST_OVERHANG_M

FRAMES: Final = FrameTree(
    ROOT,
    MappingProxyType(
        {
            "neutron_detector_link": (ROOT, (0.0, 0.0, NEUTRON_CENTER_Z_M)),
            "muon_detector_link": (ROOT, (0.0, 0.0, MUON_DETECTOR_Z_M)),
            "imu_link": ("muon_detector_link", IMU_OFFSET_M),
        }
    ),
)


@dataclass(frozen=True)
class DetectorHead:
    """The parts of the detector head and its mass."""

    parts: tuple[Part, ...]
    mass_kg: float


def material_density_kg_m3(material_id: str) -> float:
    """Return the density the head uses for a material."""
    library = materials.LIBRARY[material_id]
    return AUTHORED_OVERRIDES.get(material_id, {}).get(materials.DENSITY, library.density_kg_m3)


def _structure() -> list[Part]:
    parts = [
        Part(
            ROOT,
            "structure/mount_plate",
            translated(
                cylinder(radius=MOUNT_PLATE_RADIUS_M, height=MOUNT_PLATE_THICKNESS_M, sections=MOUNT_PLATE_SECTIONS),
                (0, 0, MOUNT_PLATE_THICKNESS_M / 2),
            ),
            "aluminium",
        )
    ]
    post_length_m = ASSEMBLY_HEIGHT_M - MOUNT_PLATE_THICKNESS_M
    for index, (sign_x, sign_y) in enumerate(POST_CORNERS):
        post = cylinder(radius=POST_RADIUS_M, height=post_length_m, sections=POST_SECTIONS)
        centre = (POST_OFFSET_M * sign_x, POST_OFFSET_M * sign_y, MOUNT_PLATE_THICKNESS_M + post_length_m / 2)
        parts.append(Part(ROOT, f"structure/post_{index}", translated(post, centre), "aluminium"))
    daq_centre = (DAQ_BOARD_X_M, 0.0, MUON_DETECTOR_Z_M + DAQ_BOARD_Z_ABOVE_TRACKER_M)
    parts.append(Part(ROOT, "electronics/daq_board", translated(box(DAQ_BOARD_SIZE_M), daq_centre), "fr4_pcb"))
    return parts


def _neutron_module() -> list[Part]:
    frame = "neutron_detector_link"
    size_x, size_y, size_z = MODERATOR_OUTER_M
    wall = MODERATOR_WALL_M
    walls: list[tuple[str, trimesh.Trimesh, tuple[float, float, float]]] = [
        ("top", box((size_x, size_y, wall)), (0, 0, size_z / 2 - wall / 2)),
        ("bottom", box((size_x, size_y, wall)), (0, 0, -size_z / 2 + wall / 2)),
        ("side_px", box((wall, size_y, size_z - 2 * wall)), (size_x / 2 - wall / 2, 0, 0)),
        ("side_nx", box((wall, size_y, size_z - 2 * wall)), (-size_x / 2 + wall / 2, 0, 0)),
        ("side_py", box((size_x - 2 * wall, wall, size_z - 2 * wall)), (0, size_y / 2 - wall / 2, 0)),
        ("side_ny", box((size_x - 2 * wall, wall, size_z - 2 * wall)), (0, -size_y / 2 + wall / 2, 0)),
    ]
    parts = [Part(frame, f"neutron_module/moderator_{name}", translated(mesh, t), "hdpe") for name, mesh, t in walls]
    layer = (SENSOR_LAYER_SIZE_M, SENSOR_LAYER_SIZE_M, SENSOR_LAYER_THICKNESS_M)
    parts.extend(
        Part(frame, f"neutron_module/sensor_layer_{index}", translated(box(layer), (0, 0, z_m)), "lif_zns_scintillator")
        for index, z_m in enumerate(SENSOR_LAYER_Z_M)
    )
    return parts


def _tracker() -> list[Part]:
    frame = "muon_detector_link"
    half = PLANE_SIZE_M / 2
    bar_x = (BAR_WIDTH_M * BAR_FILL_FRACTION, PLANE_SIZE_M, BAR_THICKNESS_M)  # layer 0: bars along Y
    bar_y = (PLANE_SIZE_M, BAR_WIDTH_M * BAR_FILL_FRACTION, BAR_THICKNESS_M)  # layer 1: bars along X
    parts: list[Part] = []
    for plane in range(NUM_PLANES):
        z0 = plane * PLANE_PITCH_M
        plate = box((PLANE_SIZE_M, PLANE_SIZE_M, SUPPORT_PLATE_THICKNESS_M))
        parts.append(
            Part(
                frame,
                f"tracker/plane_{plane}/support_plate",
                translated(plate, (0, 0, z0 + SUPPORT_PLATE_THICKNESS_M / 2)),
                "aluminium",
            )
        )
        z_layer0 = z0 + SUPPORT_PLATE_THICKNESS_M + BAR_THICKNESS_M / 2
        for bar in range(BARS_PER_LAYER):  # layer 0 measures X, SiPM at the +Y end
            x_m = -half + (bar + 0.5) * BAR_WIDTH_M
            parts.append(
                Part(
                    frame,
                    f"tracker/plane_{plane}/layer_0/bar_{bar:02d}",
                    translated(box(bar_x), (x_m, 0, z_layer0)),
                    "polystyrene_scintillator",
                )
            )
        z_layer1 = z_layer0 + BAR_THICKNESS_M
        for bar in range(BARS_PER_LAYER):  # layer 1 measures Y, SiPM at the +X end
            y_m = -half + (bar + 0.5) * BAR_WIDTH_M
            parts.append(
                Part(
                    frame,
                    f"tracker/plane_{plane}/layer_1/bar_{bar:02d}",
                    translated(box(bar_y), (0, y_m, z_layer1)),
                    "polystyrene_scintillator",
                )
            )
        # Front-end boards are 0.31 m long so they clear the corner posts.
        board_z = z0 + FE_BOARD_Z_M
        board_0 = box((FE_BOARD_LENGTH_M, PCB_THICKNESS_M, FE_BOARD_HEIGHT_M))
        board_1 = box((PCB_THICKNESS_M, FE_BOARD_LENGTH_M, FE_BOARD_HEIGHT_M))
        parts.append(
            Part(
                frame,
                f"tracker/plane_{plane}/front_end_layer_0",
                translated(board_0, (FE_BOARD_CENTER_M, FE_BOARD_OFFSET_M, board_z)),
                "fr4_pcb",
            )
        )
        parts.append(
            Part(
                frame,
                f"tracker/plane_{plane}/front_end_layer_1",
                translated(board_1, (FE_BOARD_OFFSET_M, FE_BOARD_CENTER_M, board_z)),
                "fr4_pcb",
            )
        )
    parts.append(Part("imu_link", "imu_board", box(IMU_BOARD_SIZE_M), "fr4_pcb"))
    return parts


def build() -> DetectorHead:
    """Return the parts of the detector head in the 0.1.0 order and the assembly mass."""
    parts = (*_structure(), *_neutron_module(), *_tracker())
    mass_kg = 0.0
    for part in parts:
        if not part.mesh.is_watertight:
            raise ValueError(f"detector head part {part.path} is not watertight")
        mass_kg += part.mesh.volume * material_density_kg_m3(part.kind)
    return DetectorHead(parts, mass_kg)


def write_usd(head: DetectorHead, path: Path) -> None:
    """Write the master USD file."""
    stage, root = new_stage(str(path), ROOT)
    root.SetCustomDataByKey("cosmic:interfaceVersion", INTERFACE_VERSION)
    root.SetDocumentation(
        "Cosmic sensor detector head v0, one rigid assembly. SI units, Z up, X forward. "
        "Root = detector_mount (bottom face centre of the mounting plate). "
        "Reference this asset into a robot and set base_link -> detector_mount."
    )
    set_float(root, "cosmic:envelopeRadius_m", MOUNT_PLATE_RADIUS_M)
    set_float(root, "cosmic:envelopeHeight_m", round(ASSEMBLY_HEIGHT_M, HEIGHT_DIGITS))
    paths = define_frames(stage, FRAMES, f"/{ROOT}")
    for part in head.parts:
        prim = define_mesh(stage, paths[part.frame], part.path, part.mesh, COLOURS[part.kind])
        set_material(prim, materials.LIBRARY[part.kind], AUTHORED_OVERRIDES.get(part.kind))
    muon = stage.GetPrimAtPath(paths["muon_detector_link"])
    muon.CreateAttribute("cosmic:numPlanes", Sdf.ValueTypeNames.Int).Set(NUM_PLANES)
    muon.CreateAttribute("cosmic:barsPerLayer", Sdf.ValueTypeNames.Int).Set(BARS_PER_LAYER)
    set_float(muon, "cosmic:barWidth_m", BAR_WIDTH_M)
    set_float(muon, "cosmic:planePitch_m", PLANE_PITCH_M)
    stage.GetPrimAtPath(paths["neutron_detector_link"]).CreateAttribute(
        "cosmic:numChannels", Sdf.ValueTypeNames.Int
    ).Set(len(SENSOR_LAYER_Z_M))
    set_float(root, "cosmic:assemblyMass_kg", round(head.mass_kg, MASS_DIGITS))
    stage.GetRootLayer().Save()


def add_to_scene(scene: trimesh.Scene, head: DetectorHead, prefix: str = "") -> None:
    """Add the head parts to a GLB scene whose graph already contains the head frames."""
    for part in head.parts:
        mesh = part.mesh.copy()
        mesh.visual = pbr(COLOURS[part.kind], part.kind)
        node = prefix + part.path.replace("/", "__")
        scene.add_geometry(mesh, node_name=node, geom_name=node, parent_node_name=part.frame)


def solids_in(head: DetectorHead, offset: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> list[trimesh.Trimesh]:
    """Return the head parts in ``detector_mount`` coordinates shifted by ``offset``."""
    return [translated(part.mesh, FRAMES.origin(part.frame) + offset) for part in head.parts]


def write(out_dir: Path) -> DetectorHead:
    """Generate the USD, GLB and STL files of the detector head into ``out_dir``."""
    head = build()
    write_usd(head, out_dir / USD_NAME)
    scene = gltf_scene([FRAMES])
    add_to_scene(scene, head)
    scene.export(str(out_dir / GLB_NAME))
    trimesh.util.concatenate(solids_in(head)).export(str(out_dir / STL_NAME))
    return head
