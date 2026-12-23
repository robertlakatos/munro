"""Coordinate frames of a pod (spec section 3, ADR-0003, ADR-0004).

Axes: X forward, Y left, Z up; the root frame is ``map`` (ENU). Each pod frame carries the prefix
``<capsule_id>/`` (none for the empty id). In v0 all pod frames are axis-aligned, so a transform is a
translation; translations along a frame chain add up.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from cosmic_core.capsule_ids import prefix

#: Translation in metres (x, y, z).
Vector3 = tuple[float, float, float]

ROOT_FRAME: Final = "map"
CAPSULE_FOOTPRINT: Final = "capsule_footprint"
DETECTOR_MOUNT: Final = "detector_mount"
NEUTRON_DETECTOR_LINK: Final = "neutron_detector_link"
MUON_DETECTOR_LINK: Final = "muon_detector_link"
IMU_LINK: Final = "imu_link"


@dataclass(frozen=True, slots=True)
class FrameDefinition:
    """Parent and fixed translation of a pod frame.

    ``translation_m`` is ``None`` for ``capsule_footprint``, whose pose in ``map`` comes from the
    carrier or deployment system over ``/tf``.
    """

    parent: str
    translation_m: Vector3 | None


#: The pod frame tree of spec section 3 (unprefixed names).
POD_FRAMES: Final[Mapping[str, FrameDefinition]] = MappingProxyType(
    {
        CAPSULE_FOOTPRINT: FrameDefinition(ROOT_FRAME, None),
        DETECTOR_MOUNT: FrameDefinition(CAPSULE_FOOTPRINT, (0.0, 0.0, 0.070)),
        NEUTRON_DETECTOR_LINK: FrameDefinition(DETECTOR_MOUNT, (0.0, 0.0, 0.056)),
        MUON_DETECTOR_LINK: FrameDefinition(DETECTOR_MOUNT, (0.0, 0.0, 0.140)),
        IMU_LINK: FrameDefinition(MUON_DETECTOR_LINK, (-0.14, -0.14, -0.005)),
    }
)


def prefixed(frame: str, capsule_id: str) -> str:
    """Return the frame name used on ``/tf`` and in ``header.frame_id``, e.g. ``c01/imu_link``.

    Raises:
        ValueError: if ``frame`` is not a pod frame or ``capsule_id`` is invalid.
    """
    if frame not in POD_FRAMES:
        raise ValueError(f"unknown pod frame {frame!r}; expected one of {sorted(POD_FRAMES)}")
    return prefix(capsule_id) + frame


def translation_m(frame: str, ancestor: str) -> Vector3:
    """Return the origin of ``frame`` expressed in ``ancestor``, both unprefixed pod frames.

    Example: ``translation_m("muon_detector_link", "capsule_footprint")`` is ``(0, 0, 0.210)``.

    Raises:
        ValueError: if a name is not a pod frame, ``ancestor`` is not on the chain from ``frame``
            to ``capsule_footprint``, or ``ancestor`` is ``map`` (that pose is not fixed).
    """
    for name in (frame, ancestor):
        if name not in POD_FRAMES:
            raise ValueError(f"unknown pod frame {name!r}; the pose in {ROOT_FRAME!r} comes from /tf")
    x_m = y_m = z_m = 0.0
    current = frame
    while current != ancestor:
        definition = POD_FRAMES[current]
        if definition.translation_m is None:
            raise ValueError(f"{ancestor!r} is not an ancestor of {frame!r}")
        dx_m, dy_m, dz_m = definition.translation_m
        x_m, y_m, z_m = x_m + dx_m, y_m + dy_m, z_m + dz_m
        current = definition.parent
    return (x_m, y_m, z_m)
