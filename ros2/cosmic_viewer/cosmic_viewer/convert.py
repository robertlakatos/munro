"""Viewer state ↔ ROS 2 messages, without importing ROS.

As in ``cosmic_emulator_node.convert`` the message classes are passed in (:class:`MessageTypes`), so the
conversion is tested with stand-in classes as well as with the generated ones.

The viewer publishes outside the frozen ``*/cosmic/*`` namespace (QUESTIONS.md Q49):
``/viewer/<capsule_id>/transmission`` (``sensor_msgs/Image``), ``/viewer/<capsule_id>/summary``
(``std_msgs/String`` with JSON) and ``/viewer/neutron_trail`` (``visualization_msgs/MarkerArray`` in ``map``).
"""

from __future__ import annotations

import array
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from cosmic_analysis.render import RgbImage
from cosmic_analysis.telescope import Hit
from cosmic_analysis.viewer import TrailMarker
from cosmic_core.frames import ROOT_FRAME
from cosmic_core.units import NS_PER_S
from cosmic_emulator import records

# QUESTION(Q49): viewer outputs live outside the frozen */cosmic/* namespace.
VIEWER_NAMESPACE: Final = "viewer"
TRANSMISSION: Final = "transmission"
SUMMARY: Final = "summary"
NEUTRON_TRAIL_TOPIC: Final = f"/{VIEWER_NAMESPACE}/neutron_trail"
RGB_CHANNELS: Final = 3
#: visualization_msgs/Marker constants (the message definition).
SPHERE_LIST: Final = 7
ADD: Final = 0
TRAIL_NAMESPACE: Final = "neutron_trail"
#: Diameter of a trail sphere in the 3D view.
TRAIL_POINT_SIZE_M: Final = 0.15
OPAQUE: Final = 1.0


def viewer_topic(capsule_id: str, suffix: str) -> str:
    """Viewer topic of a pod, e.g. ``/viewer/c01/transmission`` (``/viewer/transmission`` for ``""``)."""
    return f"/{VIEWER_NAMESPACE}/{records.prefix(capsule_id)}{suffix}"


@dataclass(frozen=True)
class MessageTypes:
    """The message classes used by the conversion."""

    Time: Any
    Header: Any
    Image: Any
    String: Any
    Point: Any
    Pose: Any
    Quaternion: Any
    Vector3: Any
    ColorRGBA: Any
    Marker: Any
    MarkerArray: Any

    @classmethod
    def from_ros(cls) -> MessageTypes:
        """Return the generated ROS 2 classes (needs a sourced ROS 2 environment)."""
        from builtin_interfaces.msg import Time  # noqa: PLC0415 - ROS is imported only here
        from geometry_msgs.msg import Point, Pose, Quaternion, Vector3  # noqa: PLC0415
        from sensor_msgs.msg import Image  # noqa: PLC0415
        from std_msgs.msg import ColorRGBA, Header, String  # noqa: PLC0415
        from visualization_msgs.msg import Marker, MarkerArray  # noqa: PLC0415

        return cls(
            Time=Time,
            Header=Header,
            Image=Image,
            String=String,
            Point=Point,
            Pose=Pose,
            Quaternion=Quaternion,
            Vector3=Vector3,
            ColorRGBA=ColorRGBA,
            Marker=Marker,
            MarkerArray=MarkerArray,
        )


def stamp_ns(header: Any) -> int:
    """Nanoseconds of a message header stamp."""
    return int(header.stamp.sec) * NS_PER_S + int(header.stamp.nanosec)


def hits(event: Any) -> list[Hit]:
    """The hits of a ``cosmic_sensor_msgs/MuonEvent``."""
    return [Hit(int(hit.plane), int(hit.layer), int(hit.bar), float(hit.amplitude_pe)) for hit in event.hits]


def _header(types: MessageTypes, time_ns: int, frame_id: str) -> Any:
    sec, nanosec = divmod(time_ns, NS_PER_S)
    return types.Header(stamp=types.Time(sec=sec, nanosec=nanosec), frame_id=frame_id)


def image_message(types: MessageTypes, image: RgbImage, time_ns: int, frame_id: str) -> Any:
    """A ``sensor_msgs/Image`` (rgb8) of an RGB image array of shape (height, width, 3)."""
    height, width, _ = image.shape
    return types.Image(
        header=_header(types, time_ns, frame_id),
        height=height,
        width=width,
        encoding="rgb8",
        is_bigendian=0,
        step=width * RGB_CHANNELS,
        # array('B') is taken as is by the generated class; bytes would be checked element by element.
        data=array.array("B", image.tobytes()),
    )


def summary_message(types: MessageTypes, capsule_id: str, summary: Mapping[str, float | int]) -> Any:
    """A ``std_msgs/String`` with the summary as JSON (NaN becomes null, which JSON allows)."""
    values = {key: None if isinstance(value, float) and math.isnan(value) else value for key, value in summary.items()}
    return types.String(data=json.dumps({"capsule_id": capsule_id, **values}, sort_keys=True))


def trail_message(types: MessageTypes, trails: Mapping[str, TrailMarker], time_ns: int) -> Any:
    """A ``visualization_msgs/MarkerArray``: one sphere list per pod, in ``map``, coloured by neutron rate."""
    markers = []
    for marker_id, (capsule_id, trail) in enumerate(sorted(trails.items())):
        markers.append(
            types.Marker(
                header=_header(types, time_ns, ROOT_FRAME),
                ns=f"{TRAIL_NAMESPACE}/{capsule_id}" if capsule_id else TRAIL_NAMESPACE,
                id=marker_id,
                type=SPHERE_LIST,
                action=ADD,
                pose=types.Pose(orientation=types.Quaternion(x=0.0, y=0.0, z=0.0, w=1.0)),
                scale=types.Vector3(x=TRAIL_POINT_SIZE_M, y=TRAIL_POINT_SIZE_M, z=TRAIL_POINT_SIZE_M),
                points=[types.Point(x=point.x_m, y=point.y_m, z=0.0) for point in trail.points],
                colors=[
                    types.ColorRGBA(r=float(r), g=float(g), b=float(b), a=OPAQUE) for r, g, b in trail.rgb.tolist()
                ],
            )
        )
    return types.MarkerArray(markers=markers)
