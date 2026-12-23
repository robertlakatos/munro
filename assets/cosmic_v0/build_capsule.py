"""Build the v0 capsule assembly: capsule shell, mounting deck and the referenced detector head,
with reserved (keep-in) volumes for the vehicle and its sensors.

The capsule is vehicle-type independent: any vehicle that fits the vehicle bay and attaches to the
underside of the deck (frame vehicle_mount) can carry it. The vehicle itself is not modelled.

Outputs: cosmic_capsule_v0.usda (references cosmic_detector_head_v0.usda, keep both in one folder),
cosmic_capsule_v0.glb (flattened, for viewing), cosmic_capsule_v0.stl (geometry only).
Conventions: SI units, Z up, X forward, Y left. Root prim = capsule_footprint (ground point under
the capsule axis when the capsule stands on its vehicle).
"""
import numpy as np
import trimesh
from trimesh.creation import box, annulus, cylinder, uv_sphere
from pxr import Usd, UsdGeom, UsdPhysics, Sdf, Gf, Vt

INTERFACE_VERSION = "0.1.0"
SHELL_OUTER_RADIUS_M = 0.25
SHELL_THICKNESS_M = 0.004
SHELL_BOTTOM_Z_M = 0.03          # ground clearance of the shell edge
SHELL_CYLINDER_TOP_Z_M = 0.73
DOME_APEX_Z_M = SHELL_CYLINDER_TOP_Z_M + SHELL_OUTER_RADIUS_M  # 0.98
VEHICLE_BAY_RADIUS_M = 0.23
VEHICLE_BAY_HEIGHT_M = 0.215     # ground to deck underside
DECK_RADIUS_M = 0.244
DECK_THICKNESS_M = 0.010
TOP_SENSOR_ZONE_M = (0.05, 0.08)            # radius, height above the apex
FRONT_SENSOR_ZONE_M = (0.06, 0.10, 0.06)    # x, y, z size
FRONT_SENSOR_CENTER_M = (0.17, 0.0, 0.80)

MATERIALS = {
    "polycarbonate": (1200.0, 0.3455, 0.5270, 0.0555),
    "aluminium": (2699.0, 0.08897, 0.4818, 0.0),
}
COLORS = {"polycarbonate": (0.85, 0.86, 0.88, 0.22), "aluminium": (0.70, 0.72, 0.75, 1.0),
          "reserved_vehicle": (0.94, 0.62, 0.15, 0.28), "reserved_sensor": (0.11, 0.62, 0.46, 0.30)}

# Frames under capsule_footprint: name -> (parent, translation)
FRAMES = {
    "vehicle_mount": ("capsule_footprint", (0.0, 0.0, VEHICLE_BAY_HEIGHT_M)),
    "detector_mount": ("vehicle_mount", (0.0, 0.0, DECK_THICKNESS_M)),
    "top_sensor_mount": ("capsule_footprint", (0.0, 0.0, DOME_APEX_Z_M)),
    "front_sensor_mount": ("capsule_footprint", FRONT_SENSOR_CENTER_M),
}


def origin(name):
    if name == "capsule_footprint":
        return np.zeros(3)
    parent, t = FRAMES[name]
    return origin(parent) + np.array(t)


def translated(mesh, xyz):
    m = mesh.copy(); m.apply_translation(xyz); return m


# (frame, path, mesh, material or reserved kind, is_reserved)
items = []
cyl_h = SHELL_CYLINDER_TOP_Z_M - SHELL_BOTTOM_Z_M
items.append(("capsule_footprint", "shell/cylinder",
              translated(annulus(SHELL_OUTER_RADIUS_M - SHELL_THICKNESS_M, SHELL_OUTER_RADIUS_M, cyl_h, sections=72),
                         (0, 0, SHELL_BOTTOM_Z_M + cyl_h / 2)), "polycarbonate", False))
sphere = uv_sphere(radius=SHELL_OUTER_RADIUS_M, count=[48, 48])
dome = trimesh.Trimesh(vertices=sphere.vertices, faces=sphere.faces[sphere.triangles_center[:, 2] > 0.0])
dome.remove_unreferenced_vertices()
items.append(("capsule_footprint", "shell/dome", translated(dome, (0, 0, SHELL_CYLINDER_TOP_Z_M)), "polycarbonate", False))
items.append(("vehicle_mount", "deck",
              translated(cylinder(radius=DECK_RADIUS_M, height=DECK_THICKNESS_M, sections=72), (0, 0, DECK_THICKNESS_M / 2)),
              "aluminium", False))
items.append(("capsule_footprint", "reserved/vehicle_bay",
              translated(cylinder(radius=VEHICLE_BAY_RADIUS_M, height=VEHICLE_BAY_HEIGHT_M, sections=72),
                         (0, 0, VEHICLE_BAY_HEIGHT_M / 2)), "reserved_vehicle", True))
r, h = TOP_SENSOR_ZONE_M
items.append(("top_sensor_mount", "reserved/top_sensor_zone",
              translated(cylinder(radius=r, height=h, sections=48), (0, 0, h / 2)), "reserved_sensor", True))
items.append(("front_sensor_mount", "reserved/front_sensor_zone", box(FRONT_SENSOR_ZONE_M), "reserved_sensor", True))

# ---------------------------------------------------------------------------
# USD (master): capsule parts + reference to the detector head asset
# ---------------------------------------------------------------------------
stage = Usd.Stage.CreateNew("cosmic_capsule_v0.usda")
UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
UsdGeom.SetStageMetersPerUnit(stage, 1.0)
UsdPhysics.SetStageKilogramsPerUnit(stage, 1.0)
root = UsdGeom.Xform.Define(stage, "/capsule_footprint")
stage.SetDefaultPrim(root.GetPrim())
root.GetPrim().SetCustomDataByKey("cosmic:interfaceVersion", INTERFACE_VERSION)
root.GetPrim().SetDocumentation(
    "Cosmic sensor capsule v0: shell, deck and detector head, vehicle-type independent. "
    "The vehicle attaches to the underside of the deck (vehicle_mount) and must fit the guide volume "
    "reserved/vehicle_bay. Guide-purpose prims are reserved volumes, ignored by physics and the emulator.")
for name, value in (("cosmic:vehicleBayRadius_m", VEHICLE_BAY_RADIUS_M), ("cosmic:vehicleBayHeight_m", VEHICLE_BAY_HEIGHT_M)):
    root.GetPrim().CreateAttribute(name, Sdf.ValueTypeNames.Float).Set(value)

paths = {"capsule_footprint": "/capsule_footprint"}


def fpath(name):
    if name in paths:
        return paths[name]
    parent, t = FRAMES[name]
    p = f"{fpath(parent)}/{name}"
    UsdGeom.Xform.Define(stage, p).AddTranslateOp().Set(Gf.Vec3d(*t))
    paths[name] = p
    return p


for f in FRAMES:
    fpath(f)
det = stage.GetPrimAtPath(paths["detector_mount"])
det.GetReferences().AddReference("./cosmic_detector_head_v0.usda")
veh = UsdGeom.Xform.Define(stage, paths["vehicle_mount"] + "/vehicle")
veh.GetPrim().SetDocumentation(
    "Placeholder: reference the vehicle asset here. Its root must be the centre of its top mounting face, "
    "Z up, X forward; all its geometry must stay inside reserved/vehicle_bay.")

for frame, rel, mesh, kind, reserved in items:
    base = fpath(frame)
    segs = rel.split("/")
    for i in range(1, len(segs)):
        p = base + "/" + "/".join(segs[:i])
        if not stage.GetPrimAtPath(p):
            UsdGeom.Xform.Define(stage, p)
    m = UsdGeom.Mesh.Define(stage, base + "/" + rel)
    m.CreatePointsAttr(Vt.Vec3fArray([Gf.Vec3f(*map(float, v)) for v in mesh.vertices]))
    m.CreateFaceVertexCountsAttr(Vt.IntArray([3] * len(mesh.faces)))
    m.CreateFaceVertexIndicesAttr(Vt.IntArray([int(i) for i in mesh.faces.flatten()]))
    m.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    rgba = COLORS[kind]
    m.CreateDisplayColorAttr([Gf.Vec3f(*rgba[:3])])
    m.CreateDisplayOpacityAttr([rgba[3]])
    prim = m.GetPrim()
    if reserved:
        m.CreatePurposeAttr(UsdGeom.Tokens.guide)
        prim.CreateAttribute("cosmic:reservedFor", Sdf.ValueTypeNames.Token).Set(
            "vehicle" if kind == "reserved_vehicle" else "vehicle_sensor")
        continue
    density, x0, zoa, hfrac = MATERIALS[kind]
    prim.CreateAttribute("cosmic:materialId", Sdf.ValueTypeNames.Token).Set(kind)
    prim.CreateAttribute("cosmic:density_kg_m3", Sdf.ValueTypeNames.Float).Set(density)
    prim.CreateAttribute("cosmic:radiationLength_m", Sdf.ValueTypeNames.Float).Set(x0)
    prim.CreateAttribute("cosmic:zOverA", Sdf.ValueTypeNames.Float).Set(zoa)
    prim.CreateAttribute("cosmic:hydrogenMassFraction", Sdf.ValueTypeNames.Float).Set(hfrac)
    if not mesh.is_watertight:
        prim.CreateAttribute("cosmic:shellThickness_m", Sdf.ValueTypeNames.Float).Set(SHELL_THICKNESS_M)
stage.GetRootLayer().Save()

# ---------------------------------------------------------------------------
# GLB (flattened, viewing) and STL, including the detector head parts
# ---------------------------------------------------------------------------
head_src = open("build_detector_head.py").read().split("# --- USD export")[0]
head = {}
exec(head_src, head)
scene = trimesh.Scene()
scene.graph.update(frame_to="capsule_footprint", frame_from=scene.graph.base_frame,
                   matrix=trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
for f, (parent, t) in FRAMES.items():
    scene.graph.update(frame_to=f, frame_from=parent, matrix=trimesh.transformations.translation_matrix(t))
for f, (parent, t) in head["FRAMES"].items():
    scene.graph.update(frame_to=f, frame_from=parent, matrix=trimesh.transformations.translation_matrix(t))


def pbr(rgba, name):
    return trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
        name=name, baseColorFactor=[int(c * 255) for c in rgba],
        alphaMode="BLEND" if rgba[3] < 1 else "OPAQUE", metallicFactor=0.1, roughnessFactor=0.7))


solid = []
mass = 0.0
for frame, rel, mesh, kind, reserved in items:
    m = mesh.copy(); m.visual = pbr(COLORS[kind], kind)
    node = rel.replace("/", "__")
    scene.add_geometry(m, node_name=node, geom_name=node, parent_node_name=frame)
    if not reserved:
        w = mesh.copy(); w.apply_translation(origin(frame)); solid.append(w)
        vol = mesh.volume if mesh.is_watertight else mesh.area * SHELL_THICKNESS_M
        mass += vol * MATERIALS[kind][0]
det_origin = origin("detector_mount")
for frame, rel, mesh, mat in head["parts"]:
    m = mesh.copy(); m.visual = pbr(head["COLORS"][mat], mat)
    node = "detector__" + rel.replace("/", "__")
    scene.add_geometry(m, node_name=node, geom_name=node, parent_node_name=frame)
    w = mesh.copy(); w.apply_translation(det_origin + head["frame_origin"](frame)); solid.append(w)
    mass += mesh.volume * head["MATERIALS"][mat][0]
scene.export("cosmic_capsule_v0.glb")
trimesh.util.concatenate(solid).export("cosmic_capsule_v0.stl")
print("capsule + detector mass_kg:", round(mass, 1))
for f in FRAMES:
    print(f, np.round(origin(f), 3))
print("detector top z:", round(det_origin[2] + head["ASSEMBLY_HEIGHT_M"], 3), "dome start:", SHELL_CYLINDER_TOP_Z_M)
