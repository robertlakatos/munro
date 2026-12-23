"""Build the v0 detector head of the cosmic sensor robot as one rigid USD asset (master),
plus GLB (viewing) and STL (geometry only) copies.

The asset contains only the detector: muon tracker, neutron module, DAQ board, IMU and the
supporting frame. The vehicle is NOT part of it; a platform team references this asset into
its own robot and sets the transform base_link -> detector_mount.

Conventions: SI units (metres, kilograms), Z up, X forward, Y left (REP 103).
Root prim = detector_mount: centre of the bottom face of the mounting plate.
"""
import numpy as np
import trimesh
from trimesh.creation import box, cylinder
from pxr import Usd, UsdGeom, UsdPhysics, Sdf, Gf, Vt

INTERFACE_VERSION = "0.1.0"

# Material library (SI): density [kg/m3], radiation length [m], Z/A, hydrogen mass fraction.
MATERIALS = {
    "polystyrene_scintillator": (1060.0, 0.4131, 0.5377, 0.0774),
    "hdpe": (950.0, 0.4713, 0.5703, 0.1437),
    "aluminium": (2699.0, 0.08897, 0.4818, 0.0),
    "lif_zns_scintillator": (2600.0, 0.10, 0.48, 0.0),  # approximate, refined in step 8
    "fr4_pcb": (1850.0, 0.1747, 0.52, 0.03),  # approximate
}
COLORS = {  # RGBA 0..1, for viewing only
    "polystyrene_scintillator": (0.80, 0.78, 0.98, 1.0),
    "hdpe": (0.95, 0.95, 0.92, 0.55),
    "aluminium": (0.70, 0.72, 0.75, 1.0),
    "lif_zns_scintillator": (0.98, 0.78, 0.46, 1.0),
    "fr4_pcb": (0.35, 0.65, 0.25, 1.0),
}

# Key dimensions [m]
MOUNT_PLATE_RADIUS_M = 0.242
MOUNT_PLATE_THICKNESS_M = 0.006
MODERATOR_OUTER_M = (0.30, 0.30, 0.10)
MODERATOR_WALL_M = 0.025
SENSOR_LAYER_SIZE_M = 0.25
SENSOR_LAYER_THICKNESS_M = 0.0023
BAR_WIDTH_M = 0.025
BAR_THICKNESS_M = 0.010
BARS_PER_LAYER = 13
PLANE_SIZE_M = BAR_WIDTH_M * BARS_PER_LAYER  # 0.325
PLANE_PITCH_M = 0.15
SUPPORT_PLATE_THICKNESS_M = 0.003
NUM_PLANES = 3
GAP_ABOVE_MODERATOR_M = 0.034
POST_OFFSET_M = 0.167
POST_RADIUS_M = 0.004
FE_BOARD_LENGTH_M = 0.31
FE_BOARD_CENTER_M = -0.0025

NEUTRON_CENTER_Z_M = MOUNT_PLATE_THICKNESS_M + MODERATOR_OUTER_M[2] / 2  # 0.056
MUON_DETECTOR_Z_M = MOUNT_PLATE_THICKNESS_M + MODERATOR_OUTER_M[2] + GAP_ABOVE_MODERATOR_M  # 0.14
TRACKER_TOP_Z_M = MUON_DETECTOR_Z_M + (NUM_PLANES - 1) * PLANE_PITCH_M + SUPPORT_PLATE_THICKNESS_M + 2 * BAR_THICKNESS_M
ASSEMBLY_HEIGHT_M = TRACKER_TOP_Z_M + 0.02  # posts extend 2 cm above the top plane

# Frames: name -> (parent, translation relative to parent)
FRAMES = {
    "neutron_detector_link": ("detector_mount", (0.0, 0.0, NEUTRON_CENTER_Z_M)),
    "muon_detector_link": ("detector_mount", (0.0, 0.0, MUON_DETECTOR_Z_M)),
    "imu_link": ("muon_detector_link", (-0.14, -0.14, -0.005)),
}


def frame_origin(name):
    """Translation of a frame in detector_mount coordinates."""
    if name == "detector_mount":
        return np.zeros(3)
    parent, t = FRAMES[name]
    return frame_origin(parent) + np.array(t)


parts = []  # (frame, relative usd path, mesh in frame coordinates, material id)


def add_part(frame, path, mesh, material_id):
    parts.append((frame, path, mesh, material_id))


def translated(mesh, xyz):
    m = mesh.copy()
    m.apply_translation(xyz)
    return m


# --- Structure (detector_mount frame) -------------------------------------------
add_part("detector_mount", "structure/mount_plate",
         translated(cylinder(radius=MOUNT_PLATE_RADIUS_M, height=MOUNT_PLATE_THICKNESS_M, sections=64),
                    (0, 0, MOUNT_PLATE_THICKNESS_M / 2)), "aluminium")
post_len = ASSEMBLY_HEIGHT_M - MOUNT_PLATE_THICKNESS_M
for i, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
    add_part("detector_mount", f"structure/post_{i}",
             translated(cylinder(radius=POST_RADIUS_M, height=post_len, sections=24),
                        (POST_OFFSET_M * sx, POST_OFFSET_M * sy, MOUNT_PLATE_THICKNESS_M + post_len / 2)),
             "aluminium")
add_part("detector_mount", "electronics/daq_board",
         translated(box((0.002, 0.24, 0.20)), (-0.168, 0.0, MUON_DETECTOR_Z_M + 0.12)), "fr4_pcb")

# --- Neutron module (neutron_detector_link frame) --------------------------------
ox, oy, oz = MODERATOR_OUTER_M
w = MODERATOR_WALL_M
for name, m, t in [
    ("top", box((ox, oy, w)), (0, 0, oz / 2 - w / 2)),
    ("bottom", box((ox, oy, w)), (0, 0, -oz / 2 + w / 2)),
    ("side_px", box((w, oy, oz - 2 * w)), (ox / 2 - w / 2, 0, 0)),
    ("side_nx", box((w, oy, oz - 2 * w)), (-ox / 2 + w / 2, 0, 0)),
    ("side_py", box((ox - 2 * w, w, oz - 2 * w)), (0, oy / 2 - w / 2, 0)),
    ("side_ny", box((ox - 2 * w, w, oz - 2 * w)), (0, -oy / 2 + w / 2, 0)),
]:
    add_part("neutron_detector_link", f"neutron_module/moderator_{name}", translated(m, t), "hdpe")
for i, z in enumerate((-0.010, 0.010)):
    add_part("neutron_detector_link", f"neutron_module/sensor_layer_{i}",
             translated(box((SENSOR_LAYER_SIZE_M, SENSOR_LAYER_SIZE_M, SENSOR_LAYER_THICKNESS_M)), (0, 0, z)),
             "lif_zns_scintillator")

# --- Muon tracker (muon_detector_link frame) --------------------------------------
half = PLANE_SIZE_M / 2
for p in range(NUM_PLANES):
    z0 = p * PLANE_PITCH_M
    add_part("muon_detector_link", f"tracker/plane_{p}/support_plate",
             translated(box((PLANE_SIZE_M, PLANE_SIZE_M, SUPPORT_PLATE_THICKNESS_M)),
                        (0, 0, z0 + SUPPORT_PLATE_THICKNESS_M / 2)), "aluminium")
    zl0 = z0 + SUPPORT_PLATE_THICKNESS_M + BAR_THICKNESS_M / 2
    for b in range(BARS_PER_LAYER):  # layer 0 measures X: bars along Y, SiPM at +Y end
        x = -half + (b + 0.5) * BAR_WIDTH_M
        add_part("muon_detector_link", f"tracker/plane_{p}/layer_0/bar_{b:02d}",
                 translated(box((BAR_WIDTH_M * 0.98, PLANE_SIZE_M, BAR_THICKNESS_M)), (x, 0, zl0)),
                 "polystyrene_scintillator")
    zl1 = zl0 + BAR_THICKNESS_M
    for b in range(BARS_PER_LAYER):  # layer 1 measures Y: bars along X, SiPM at +X end
        y = -half + (b + 0.5) * BAR_WIDTH_M
        add_part("muon_detector_link", f"tracker/plane_{p}/layer_1/bar_{b:02d}",
                 translated(box((PLANE_SIZE_M, BAR_WIDTH_M * 0.98, BAR_THICKNESS_M)), (0, y, zl1)),
                 "polystyrene_scintillator")
    # Front-end boards are 0.31 m long so they clear the corner posts.
    add_part("muon_detector_link", f"tracker/plane_{p}/front_end_layer_0",
             translated(box((FE_BOARD_LENGTH_M, 0.002, 0.05)), (FE_BOARD_CENTER_M, 0.166, z0 + 0.012)), "fr4_pcb")
    add_part("muon_detector_link", f"tracker/plane_{p}/front_end_layer_1",
             translated(box((0.002, FE_BOARD_LENGTH_M, 0.05)), (0.166, FE_BOARD_CENTER_M, z0 + 0.012)), "fr4_pcb")
add_part("imu_link", "imu_board", box((0.02, 0.02, 0.005)), "fr4_pcb")

# --- USD export (master) ------------------------------------------------------------
stage = Usd.Stage.CreateNew("cosmic_detector_head_v0.usda")
UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
UsdGeom.SetStageMetersPerUnit(stage, 1.0)
UsdPhysics.SetStageKilogramsPerUnit(stage, 1.0)
root = UsdGeom.Xform.Define(stage, "/detector_mount")
stage.SetDefaultPrim(root.GetPrim())
root.GetPrim().SetCustomDataByKey("cosmic:interfaceVersion", INTERFACE_VERSION)
root.GetPrim().SetDocumentation(
    "Cosmic sensor detector head v0, one rigid assembly. SI units, Z up, X forward. "
    "Root = detector_mount (bottom face centre of the mounting plate). "
    "Reference this asset into a robot and set base_link -> detector_mount.")
root.GetPrim().CreateAttribute("cosmic:envelopeRadius_m", Sdf.ValueTypeNames.Float).Set(MOUNT_PLATE_RADIUS_M)
root.GetPrim().CreateAttribute("cosmic:envelopeHeight_m", Sdf.ValueTypeNames.Float).Set(round(ASSEMBLY_HEIGHT_M, 3))

frame_paths = {"detector_mount": "/detector_mount"}


def frame_path(name):
    if name in frame_paths:
        return frame_paths[name]
    parent, t = FRAMES[name]
    path = f"{frame_path(parent)}/{name}"
    UsdGeom.Xform.Define(stage, path).AddTranslateOp().Set(Gf.Vec3d(*t))
    frame_paths[name] = path
    return path


for f in FRAMES:
    frame_path(f)

total_mass = 0.0
for frame, rel, mesh, mat in parts:
    base = frame_path(frame)
    segs = rel.split("/")
    for i in range(1, len(segs)):
        p = base + "/" + "/".join(segs[:i])
        if not stage.GetPrimAtPath(p):
            UsdGeom.Xform.Define(stage, p)
    usd_mesh = UsdGeom.Mesh.Define(stage, base + "/" + rel)
    usd_mesh.CreatePointsAttr(Vt.Vec3fArray([Gf.Vec3f(*map(float, v)) for v in mesh.vertices]))
    usd_mesh.CreateFaceVertexCountsAttr(Vt.IntArray([3] * len(mesh.faces)))
    usd_mesh.CreateFaceVertexIndicesAttr(Vt.IntArray([int(i) for i in mesh.faces.flatten()]))
    usd_mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    rgba = COLORS[mat]
    usd_mesh.CreateDisplayColorAttr([Gf.Vec3f(*rgba[:3])])
    usd_mesh.CreateDisplayOpacityAttr([rgba[3]])
    density, x0, zoa, hfrac = MATERIALS[mat]
    prim = usd_mesh.GetPrim()
    prim.CreateAttribute("cosmic:materialId", Sdf.ValueTypeNames.Token).Set(mat)
    prim.CreateAttribute("cosmic:density_kg_m3", Sdf.ValueTypeNames.Float).Set(density)
    prim.CreateAttribute("cosmic:radiationLength_m", Sdf.ValueTypeNames.Float).Set(x0)
    prim.CreateAttribute("cosmic:zOverA", Sdf.ValueTypeNames.Float).Set(zoa)
    prim.CreateAttribute("cosmic:hydrogenMassFraction", Sdf.ValueTypeNames.Float).Set(hfrac)
    assert mesh.is_watertight, rel
    total_mass += mesh.volume * density

md = stage.GetPrimAtPath(frame_paths["muon_detector_link"])
md.CreateAttribute("cosmic:numPlanes", Sdf.ValueTypeNames.Int).Set(NUM_PLANES)
md.CreateAttribute("cosmic:barsPerLayer", Sdf.ValueTypeNames.Int).Set(BARS_PER_LAYER)
md.CreateAttribute("cosmic:barWidth_m", Sdf.ValueTypeNames.Float).Set(BAR_WIDTH_M)
md.CreateAttribute("cosmic:planePitch_m", Sdf.ValueTypeNames.Float).Set(PLANE_PITCH_M)
stage.GetPrimAtPath(frame_paths["neutron_detector_link"]).CreateAttribute(
    "cosmic:numChannels", Sdf.ValueTypeNames.Int).Set(2)
root_prim = root.GetPrim()
root_prim.CreateAttribute("cosmic:assemblyMass_kg", Sdf.ValueTypeNames.Float).Set(round(total_mass, 2))
stage.GetRootLayer().Save()

# --- GLB export (viewing; glTF is Y-up, so the root is rotated -90 deg about X) ----------
scene = trimesh.Scene()
scene.graph.update(frame_to="detector_mount", frame_from=scene.graph.base_frame,
                   matrix=trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
for f, (parent, t) in FRAMES.items():
    scene.graph.update(frame_to=f, frame_from=parent, matrix=trimesh.transformations.translation_matrix(t))
merged = []
for frame, rel, mesh, mat in parts:
    m = mesh.copy()
    rgba = COLORS[mat]
    m.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
        name=mat, baseColorFactor=[int(c * 255) for c in rgba],
        alphaMode="BLEND" if rgba[3] < 1 else "OPAQUE", metallicFactor=0.1, roughnessFactor=0.7))
    node = rel.replace("/", "__")
    scene.add_geometry(m, node_name=node, geom_name=node, parent_node_name=frame)
    wm = mesh.copy(); wm.apply_translation(frame_origin(frame)); merged.append(wm)
scene.export("cosmic_detector_head_v0.glb")
trimesh.util.concatenate(merged).export("cosmic_detector_head_v0.stl")

print("parts:", len(parts), "mass_kg:", round(total_mass, 2))
print("envelope_m: radius", MOUNT_PLATE_RADIUS_M, "height", round(ASSEMBLY_HEIGHT_M, 3))
for f in FRAMES:
    print(f, np.round(frame_origin(f), 4))
