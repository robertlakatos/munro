"""Foxglove output of a live run: channels, message builders and the static scene.

Topics (the Foxglove layout ``layouts/live_demo.json`` uses them):

| Topic | Schema | Content |
| --- | --- | --- |
| ``/tf`` | FrameTransforms | ``map → <p>/capsule_footprint`` per pod, ``map → carrier`` |
| ``/scene/structures`` | SceneUpdate | The structures of the scene (translucent), the simulated world |
| ``/scene/pods`` | SceneUpdate | Pods and the placeholder carrier (display sizes only) |
| ``/maps/muon`` | Grid | Relative muon transmission excess at the structure height (``excess``, ``weight``) |
| ``/maps/moisture`` | Grid | Soil moisture (``theta_m3_m3``, ``confidence``) |
| ``/maps/neutron_trail`` | SceneUpdate | Where each pod reported which neutron rate |
| ``/pods/<p>/transmission`` | RawImage | Transmission heat map of the pod's current position (as in T12) |
| ``/pods/<p>/summary``, ``/pods/<p>/rates`` | JSON | Summary numbers; housekeeping rates for the plots |
| ``/demo/status`` | JSON | Simulation time, speed, events, measurement positions |
| ``/sim/truth/soil_moisture`` | Grid | The scene's moisture raster: simulation truth, for comparison only |

Every message carries the simulation time as its log time.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from typing import Any, Final

import numpy as np
from foxglove import Channel
from foxglove.channels import FrameTransformsChannel, GridChannel, RawImageChannel, SceneUpdateChannel
from foxglove.messages import (
    Color,
    CubePrimitive,
    CylinderPrimitive,
    FrameTransform,
    FrameTransforms,
    Grid,
    PackedElementField,
    PackedElementFieldNumericType,
    Point3,
    Pose,
    Quaternion,
    RawImage,
    SceneEntity,
    SceneUpdate,
    SpherePrimitive,
    TextPrimitive,
    Timestamp,
    TriangleListPrimitive,
    Vector2,
    Vector3,
)

from cosmic_analysis.mapping import GridSpec
from cosmic_analysis.render import RgbImage
from cosmic_analysis.telescope import FloatArray
from cosmic_analysis.viewer import TrailMarker
from cosmic_core.frames import CAPSULE_FOOTPRINT, ROOT_FRAME, prefixed
from cosmic_scene.raster import MoistureRaster
from cosmic_scene.usd import Scene

NS_PER_S: Final = 1_000_000_000
CARRIER_FRAME: Final = "carrier"
FLOAT32_BYTES: Final = 4
#: Display sizes (not the asset geometry): pod as a cylinder, carrier as a box.
POD_DIAMETER_M: Final = 0.35
POD_HEIGHT_M: Final = 0.825
CARRIER_SIZE_M: Final = (1.2, 0.8, 0.4)
LABEL_SIZE_M: Final = 0.25
TRAIL_POINT_M: Final = 3.0
STRUCTURE_RGBA: Final = (0.62, 0.62, 0.60, 0.25)
POD_RGBA: Final = (0.14, 0.44, 0.80, 1.0)
CARRIER_RGBA: Final = (0.95, 0.55, 0.15, 1.0)
LABEL_RGBA: Final = (0.1, 0.1, 0.1, 1.0)
#: The moisture grid floats this far above the ground so that it is not hidden in the terrain.
MOISTURE_MAP_Z_M: Final = 0.05
IDENTITY: Final = (0.0, 0.0, 0.0, 1.0)


def timestamp(time_ns: int) -> Timestamp:
    """Foxglove timestamp of a simulation time."""
    sec, nsec = divmod(time_ns, NS_PER_S)
    return Timestamp(sec, nsec)


def _pose(xyz: tuple[float, float, float], xyzw: tuple[float, float, float, float] = IDENTITY) -> Pose:
    return Pose(
        position=Vector3(x=xyz[0], y=xyz[1], z=xyz[2]),
        orientation=Quaternion(x=xyzw[0], y=xyzw[1], z=xyzw[2], w=xyzw[3]),
    )


def _color(rgba: tuple[float, float, float, float]) -> Color:
    return Color(r=rgba[0], g=rgba[1], b=rgba[2], a=rgba[3])


def structures_update(scene: Scene) -> SceneUpdate:
    """The tagged structure meshes of the scene, without the terrain, as translucent triangle lists."""
    terrains = {terrain.path for terrain in scene.terrains}
    entities = []
    for prim in scene.geometry:
        if prim.material is None or prim.path in terrains or prim.mesh_problem is not None:
            continue
        points = [Point3(x=float(x), y=float(y), z=float(z)) for x, y, z in prim.vertices_m]
        entities.append(
            SceneEntity(
                frame_id=ROOT_FRAME,
                id=prim.path,
                triangles=[
                    TriangleListPrimitive(
                        pose=_pose((0.0, 0.0, 0.0)),
                        points=points,
                        indices=[int(i) for i in prim.faces.reshape(-1)],
                        color=_color(STRUCTURE_RGBA),
                    )
                ],
            )
        )
    return SceneUpdate(entities=entities)


def transforms(
    poses: Mapping[str, tuple[tuple[float, float, float], tuple[float, float, float, float]]],
    carrier: tuple[float, float, float] | None,
    time_ns: int,
) -> FrameTransforms:
    """``map → <p>/capsule_footprint`` for every pod and ``map → carrier``."""
    stamp = timestamp(time_ns)
    result = [
        FrameTransform(
            timestamp=stamp,
            parent_frame_id=ROOT_FRAME,
            child_frame_id=prefixed(CAPSULE_FOOTPRINT, capsule_id),
            translation=Vector3(x=xyz[0], y=xyz[1], z=xyz[2]),
            rotation=Quaternion(x=q[0], y=q[1], z=q[2], w=q[3]),
        )
        for capsule_id, (xyz, q) in sorted(poses.items())
    ]
    if carrier is not None:
        result.append(
            FrameTransform(
                timestamp=stamp,
                parent_frame_id=ROOT_FRAME,
                child_frame_id=CARRIER_FRAME,
                translation=Vector3(x=carrier[0], y=carrier[1], z=carrier[2]),
                rotation=Quaternion(x=0.0, y=0.0, z=0.0, w=1.0),
            )
        )
    return FrameTransforms(transforms=result)


def pods_update(capsule_ids: tuple[str, ...], carrier_heading_rad: float | None, time_ns: int) -> SceneUpdate:
    """Pods (in their own frames) and the placeholder carrier (in ``carrier``)."""
    stamp = timestamp(time_ns)
    entities = [
        SceneEntity(
            timestamp=stamp,
            frame_id=prefixed(CAPSULE_FOOTPRINT, capsule_id),
            id=f"pod/{capsule_id}",
            frame_locked=True,
            cylinders=[
                CylinderPrimitive(
                    pose=_pose((0.0, 0.0, POD_HEIGHT_M / 2.0)),
                    size=Vector3(x=POD_DIAMETER_M, y=POD_DIAMETER_M, z=POD_HEIGHT_M),
                    bottom_scale=1.0,
                    top_scale=1.0,
                    color=_color(POD_RGBA),
                )
            ],
            texts=[
                TextPrimitive(
                    pose=_pose((0.0, 0.0, POD_HEIGHT_M + LABEL_SIZE_M)),
                    billboard=True,
                    font_size=LABEL_SIZE_M,
                    color=_color(LABEL_RGBA),
                    text=capsule_id or "pod",
                )
            ],
        )
        for capsule_id in capsule_ids
    ]
    if carrier_heading_rad is not None:
        half = carrier_heading_rad / 2.0
        entities.append(
            SceneEntity(
                timestamp=stamp,
                frame_id=CARRIER_FRAME,
                id="carrier",
                frame_locked=True,
                cubes=[
                    CubePrimitive(
                        pose=_pose((0.0, 0.0, -CARRIER_SIZE_M[2] / 2.0), (0.0, 0.0, math.sin(half), math.cos(half))),
                        size=Vector3(x=CARRIER_SIZE_M[0], y=CARRIER_SIZE_M[1], z=CARRIER_SIZE_M[2]),
                        color=_color(CARRIER_RGBA),
                    )
                ],
            )
        )
    return SceneUpdate(entities=entities)


def pack_fields(fields: Mapping[str, FloatArray]) -> tuple[bytes, int]:
    """Interleaved float32 bytes of arrays indexed [ix, iy] (rows along +Y, columns along +X) and the cell stride."""
    names = list(fields)
    stacked = np.stack([np.asarray(fields[name], dtype=np.float32).T for name in names], axis=-1)
    return np.ascontiguousarray(stacked).tobytes(), FLOAT32_BYTES * len(names)


def grid_message(
    grid: GridSpec, fields: Mapping[str, FloatArray], *, z_m: float, time_ns: int, frame_id: str = ROOT_FRAME
) -> Grid:
    """A Foxglove grid of float32 fields; arrays are indexed [ix, iy] like :class:`GridSpec`."""
    data, cell_stride = pack_fields(fields)
    return Grid(
        timestamp=timestamp(time_ns),
        frame_id=frame_id,
        pose=_pose((grid.origin_x_m, grid.origin_y_m, z_m)),
        column_count=grid.nx,
        cell_size=Vector2(x=grid.cell_m, y=grid.cell_m),
        row_stride=cell_stride * grid.nx,
        cell_stride=cell_stride,
        fields=[
            PackedElementField(name=name, offset=FLOAT32_BYTES * index, type=PackedElementFieldNumericType.Float32)
            for index, name in enumerate(fields)
        ],
        data=data,
    )


def raster_grid(raster: MoistureRaster, time_ns: int) -> Grid:
    """The scene's moisture raster as a grid (simulation truth)."""
    # QUESTION(Q54): the truth raster is shown (hidden by default) for comparison; the mappers never see it.
    ny, nx = raster.vwc_m3_m3.shape
    spec = GridSpec(float(raster.origin_m[0]), float(raster.origin_m[1]), float(raster.resolution_m), nx, ny)
    return grid_message(spec, {"theta_m3_m3": raster.vwc_m3_m3.T}, z_m=MOISTURE_MAP_Z_M, time_ns=time_ns)


def trail_update(trails: Mapping[str, TrailMarker], time_ns: int) -> SceneUpdate:
    """One sphere per housekeeping message, coloured by neutron rate (shared scale over pods)."""
    entities = []
    for capsule_id, trail in sorted(trails.items()):
        entities.append(
            SceneEntity(
                timestamp=timestamp(time_ns),
                frame_id=ROOT_FRAME,
                id=f"neutron_trail/{capsule_id}",
                spheres=[
                    SpherePrimitive(
                        pose=_pose((point.x_m, point.y_m, MOISTURE_MAP_Z_M)),
                        size=Vector3(x=TRAIL_POINT_M, y=TRAIL_POINT_M, z=TRAIL_POINT_M),
                        color=_color((float(r), float(g), float(b), 1.0)),
                    )
                    for point, (r, g, b) in zip(trail.points, trail.rgb.tolist(), strict=True)
                ],
            )
        )
    return SceneUpdate(entities=entities)


def raw_image(image: RgbImage, time_ns: int, frame_id: str) -> RawImage:
    """An rgb8 image."""
    height, width, channels = image.shape
    return RawImage(
        timestamp=timestamp(time_ns),
        frame_id=frame_id,
        width=width,
        height=height,
        encoding="rgb8",
        step=width * channels,
        data=image.tobytes(),
    )


def json_ready(values: Mapping[str, Any]) -> dict[str, Any]:
    """NaN and infinities become null, which JSON allows."""
    return {
        key: None if isinstance(value, float) and not math.isfinite(value) else value for key, value in values.items()
    }


class Publisher:
    """The channels of a run; messages go to every sink of the default context (server, MCAP file)."""

    def __init__(self, capsule_ids: tuple[str, ...]) -> None:
        """Create the channels."""
        self.tf = FrameTransformsChannel("/tf")
        self.structures = SceneUpdateChannel("/scene/structures")
        self.pods = SceneUpdateChannel("/scene/pods")
        self.muon_map = GridChannel("/maps/muon")
        self.moisture_map = GridChannel("/maps/moisture")
        self.trail = SceneUpdateChannel("/maps/neutron_trail")
        self.truth_moisture = GridChannel("/sim/truth/soil_moisture")
        self.status = Channel("/demo/status", message_encoding="json")
        self.images = {c: RawImageChannel(f"/pods/{c or 'pod'}/transmission") for c in capsule_ids}
        self.summaries = {c: Channel(f"/pods/{c or 'pod'}/summary", message_encoding="json") for c in capsule_ids}
        self.rates = {c: Channel(f"/pods/{c or 'pod'}/rates", message_encoding="json") for c in capsule_ids}

    @staticmethod
    def log_json(channel: Channel, values: Mapping[str, Any], time_ns: int) -> None:
        """Log a JSON message."""
        channel.log(json.dumps(json_ready(values), sort_keys=True), log_time=time_ns)
