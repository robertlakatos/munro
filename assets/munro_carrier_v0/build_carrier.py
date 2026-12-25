"""Build the v0 concept model of the Munro carrier robot (round, differential drive, front-turret arm).

Matches the one-pager renders. Concept geometry for visualisation and layout, not a manufacturing drawing.
Conventions: SI units (metres), Z up, X forward, Y left. Origin = base_footprint (ground point under the body axis).
Outputs:
  munro_carrier_v0.stl          one merged, closed solid (metres)
  munro_carrier_v0_mm.stl       the same in millimetres, for viewers and CAD tools that assume mm
  munro_carrier_v0.glb          coloured parts with names, for viewing
  parts/*.stl                   every part as its own solid (metres)
  munro_pod_placeholder_v0.stl  simplified detector pod resting on the deck, for context only (not part of the robot)
  munro_carrier_with_pod_v0.glb robot plus the semi-transparent pod placeholder
"""
from pathlib import Path

import numpy as np
import trimesh
from trimesh.creation import box, cylinder, icosphere

# --- Key dimensions [m] -------------------------------------------------------------------------
BODY_RADIUS_M = 0.45
BODY_BOTTOM_Z_M = 0.20
BODY_TOP_Z_M = 0.47
BUMPER_Z_M = (0.22, 0.27)
BUMPER_THICKNESS_M = 0.012
DECK_RADIUS_M = 0.40
DECK_THICKNESS_M = 0.004
WHEEL_RADIUS_M = 0.15
WHEEL_WIDTH_M = 0.07
WHEEL_Y_M = 0.40
WHEEL_WELL_M = (0.38, 0.11, 0.20)        # x, y, z size of each wheel well
CASTER_RADIUS_M = 0.05
CASTER_X_M = 0.30
POD_CENTER_X_M = -0.12                    # pod resting position on the deck (neutron mode)
POD_SKIRT_RADIUS_M = 0.235
CRADLE_RING_M = (0.24, 0.265, 0.03)       # inner radius, outer radius, height
MAST_XY_M = (0.05, 0.33)
LIDAR_Z_M = (0.78, 0.85)
TURRET_XY_M = (0.30, 0.0)
SHOULDER_Z_M = 0.58
ELBOW_M = (0.42, 0.0, 1.15)
WRIST_M = (0.15, 0.0, 0.921)              # gripper contact point on the pod's grip band
GRIPPER_RING_M = (0.255, 0.285, 0.06)     # inner radius, outer radius, height
GRIPPER_OPENING_DEG = 100.0               # open sector facing away from the wrist

COLORS = {"body": (13, 92, 82), "accent": (242, 128, 26), "dark": (24, 26, 27), "rubber": (12, 12, 12)}


def cyl(r, z0, z1, xy=(0.0, 0.0), sections=96):
    m = cylinder(radius=r, height=z1 - z0, sections=sections)
    m.apply_translation([xy[0], xy[1], (z0 + z1) / 2])
    return m


def rod(p0, p1, r, sections=48):
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    return cylinder(radius=r, segment=[p0, p1], sections=sections)


def ring(r_in, r_out, z0, z1, xy=(0.0, 0.0)):
    return cyl(r_out, z0, z1, xy).difference(cyl(r_in, z0 - 0.01, z1 + 0.01, xy))


parts: dict[str, tuple[trimesh.Trimesh, str]] = {}

# Chassis with two wheel wells
body = cyl(BODY_RADIUS_M, BODY_BOTTOM_Z_M, BODY_TOP_Z_M)
for y in (WHEEL_Y_M, -WHEEL_Y_M):
    well = box(WHEEL_WELL_M)
    well.apply_translation([0, y, BODY_BOTTOM_Z_M + WHEEL_WELL_M[2] / 2 - 0.02])
    body = body.difference(well)
parts["chassis"] = (body, "body")
parts["bumper_ring"] = (ring(BODY_RADIUS_M - 0.002, BODY_RADIUS_M + BUMPER_THICKNESS_M, *BUMPER_Z_M), "accent")
parts["top_trim_ring"] = (ring(BODY_RADIUS_M - 0.002, BODY_RADIUS_M + 0.006, BODY_TOP_Z_M - 0.015, BODY_TOP_Z_M), "accent")
parts["deck"] = (cyl(DECK_RADIUS_M, BODY_TOP_Z_M, BODY_TOP_Z_M + DECK_THICKNESS_M), "dark")
deck_top = BODY_TOP_Z_M + DECK_THICKNESS_M
parts["pod_cradle_ring"] = (ring(CRADLE_RING_M[0], CRADLE_RING_M[1], deck_top, deck_top + CRADLE_RING_M[2],
                                 (POD_CENTER_X_M, 0.0)), "accent")

# Drive wheels (turn on the spot) and casters
for side, y in (("left", WHEEL_Y_M), ("right", -WHEEL_Y_M)):
    a, b = [0, y - WHEEL_WIDTH_M / 2, WHEEL_RADIUS_M], [0, y + WHEEL_WIDTH_M / 2, WHEEL_RADIUS_M]
    parts[f"wheel_{side}"] = (rod(a, b, WHEEL_RADIUS_M, 96), "rubber")
    outer = y + np.sign(y) * (WHEEL_WIDTH_M / 2 + 0.004)
    parts[f"hub_{side}"] = (rod([0, y, WHEEL_RADIUS_M], [0, outer, WHEEL_RADIUS_M], 0.075), "accent")
    parts[f"axle_mount_{side}"] = (box([0.08, 0.06, 0.08]), "dark")
    parts[f"axle_mount_{side}"][0].apply_translation([0, y - np.sign(y) * 0.06, BODY_BOTTOM_Z_M + 0.02])
for name, x in (("front", CASTER_X_M), ("rear", -CASTER_X_M)):
    ball = icosphere(subdivisions=3, radius=CASTER_RADIUS_M)
    ball.apply_translation([x, 0, CASTER_RADIUS_M])
    parts[f"caster_{name}"] = (ball, "dark")
    parts[f"caster_mount_{name}"] = (cyl(0.04, CASTER_RADIUS_M * 1.6, BODY_BOTTOM_Z_M + 0.01, (x, 0)), "dark")

# Sensors
parts["lidar_mast"] = (cyl(0.022, deck_top, LIDAR_Z_M[0], MAST_XY_M), "dark")
parts["lidar"] = (cyl(0.04, *LIDAR_Z_M, MAST_XY_M), "dark")
for name, y in (("left", 0.12), ("right", -0.12)):
    parts[f"front_camera_{name}"] = (rod([BODY_RADIUS_M - 0.01, y, 0.36], [BODY_RADIUS_M + 0.012, y, 0.36], 0.03), "dark")

# Arm on the front turret (transport pose: holding a pod resting on the deck)
shoulder = np.array([TURRET_XY_M[0], TURRET_XY_M[1], SHOULDER_Z_M])
elbow, wrist = np.array(ELBOW_M), np.array(WRIST_M)
parts["arm_turret"] = (cyl(0.075, BODY_TOP_Z_M, SHOULDER_Z_M, TURRET_XY_M), "accent")
parts["arm_upper"] = (rod(shoulder, elbow, 0.045), "accent")
parts["arm_fore"] = (rod(elbow, wrist, 0.04), "accent")
for name, p in (("shoulder", shoulder), ("elbow", elbow), ("wrist", wrist)):
    j = icosphere(subdivisions=3, radius=0.06)
    j.apply_translation(p)
    parts[f"joint_{name}"] = (j, "dark")
gz = wrist[2]
grip = ring(GRIPPER_RING_M[0], GRIPPER_RING_M[1], gz - GRIPPER_RING_M[2] / 2, gz + GRIPPER_RING_M[2] / 2,
            (POD_CENTER_X_M, 0.0))
opening = box([0.4, 2 * GRIPPER_RING_M[1] * np.sin(np.radians(GRIPPER_OPENING_DEG / 2)), 0.2])
opening.apply_translation([POD_CENTER_X_M - 0.2 - GRIPPER_RING_M[0] * np.cos(np.radians(GRIPPER_OPENING_DEG / 2)), 0, gz])
parts["gripper_ring"] = (grip.difference(opening), "dark")

# --- Export ---------------------------------------------------------------------------------------
out = Path(".")
(out / "parts").mkdir(exist_ok=True)
scene = trimesh.Scene()
zup_to_yup = trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0])
solids = []
for name, (mesh, color) in parts.items():
    assert mesh.is_watertight, name
    mesh.export(out / "parts" / f"{name}.stl")
    m = mesh.copy()
    m.apply_transform(zup_to_yup)
    rgb = COLORS[color]
    m.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
        name=color, baseColorFactor=[*rgb, 255], metallicFactor=0.1, roughnessFactor=0.6))
    scene.add_geometry(m, node_name=name, geom_name=name)
    solids.append(mesh)
scene.export(out / "munro_carrier_v0.glb")

# Context only: simplified pod resting in the cradle (skirt, shell, dome).
pod = trimesh.util.concatenate([
    cyl(POD_SKIRT_RADIUS_M, deck_top, deck_top + 0.06, (POD_CENTER_X_M, 0.0)),
    cyl(0.25, deck_top + 0.06, deck_top + 0.70, (POD_CENTER_X_M, 0.0)),
])
dome = icosphere(subdivisions=4, radius=0.25)
dome.apply_translation([POD_CENTER_X_M, 0.0, deck_top + 0.70])
pod = trimesh.boolean.union([pod, dome], engine="manifold")
pod.export(out / "munro_pod_placeholder_v0.stl")
pod_view = pod.copy()
pod_view.apply_transform(zup_to_yup)
pod_view.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
    name="pod", baseColorFactor=[230, 235, 232, 90], alphaMode="BLEND", metallicFactor=0.0, roughnessFactor=0.5))
scene.add_geometry(pod_view, node_name="pod_placeholder", geom_name="pod_placeholder")
scene.export(out / "munro_carrier_with_pod_v0.glb")
merged = trimesh.boolean.union(solids, engine="manifold")
assert merged.is_watertight
merged.export(out / "munro_carrier_v0.stl")
mm = merged.copy()
mm.apply_scale(1000.0)
mm.export(out / "munro_carrier_v0_mm.stl")
lo, hi = merged.bounds
print("parts:", len(parts), "bounds_m:", np.round(lo, 3), np.round(hi, 3), "volume_m3:", round(merged.volume, 4))
