"""Plain records mirroring ``cosmic_sensor_msgs`` 0.3.0 (spec section 5), without ROS types.

Field names, order and meaning follow the message definitions exactly; the ROS 2 node (T07) copies
them one to one. ``float32`` message fields are held as Python floats and narrowed when written.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from cosmic_core.capsule_ids import prefix
from cosmic_core.frames import (
    DETECTOR_MOUNT,
    MUON_DETECTOR_LINK,
    NEUTRON_DETECTOR_LINK,
    ROOT_FRAME,
    prefixed,
)

INTERFACE_VERSION: Final = "0.3.0"

# Topic suffixes below /<p>cosmic/ (spec section 5).
MUON_EVENTS: Final = "muon/events"
NEUTRON_PULSES: Final = "neutron/pulses"
HOUSEKEEPING: Final = "housekeeping"
IMU: Final = "imu"
MUON_TRUTH: Final = "sim/truth/muon"
NEUTRON_TRUTH: Final = "sim/truth/neutron"
#: Every topic suffix of one pod, in the order of the spec table.
TOPIC_SUFFIXES: Final = (MUON_EVENTS, NEUTRON_PULSES, HOUSEKEEPING, IMU, MUON_TRUTH, NEUTRON_TRUTH)


def topic(capsule_id: str, suffix: str) -> str:
    """Return the full topic name, e.g. ``/c01/cosmic/muon/events`` or ``/cosmic/muon/events``."""
    return f"/{prefix(capsule_id)}cosmic/{suffix}"


@dataclass(frozen=True, slots=True)
class Header:
    """``std_msgs/Header``: simulation time in ns and the frame id."""

    stamp_ns: int
    frame_id: str


@dataclass(frozen=True, slots=True)
class MuonHit:
    """``MuonHit.msg``."""

    channel_id: int
    plane: int
    layer: int
    bar: int
    amplitude_pe: float
    time_offset_ps: int


@dataclass(frozen=True, slots=True)
class MuonEvent:
    """``MuonEvent.msg``."""

    header: Header
    event_id: int
    exposure_time_ns: int
    hits: tuple[MuonHit, ...]


@dataclass(frozen=True, slots=True)
class NeutronPulse:
    """``NeutronPulse.msg``."""

    header: Header
    pulse_id: int
    exposure_time_ns: int
    channel_id: int
    amplitude_pe: float
    psd_value: float


@dataclass(frozen=True, slots=True)
class DetectorHousekeeping:
    """``DetectorHousekeeping.msg``."""

    header: Header
    interface_version: str
    capsule_id: str
    temperature_c: float
    pressure_pa: float
    relative_humidity: float
    absolute_humidity_g_m3: float
    sipm_bias_v: float
    time_acceleration: float
    muon_rate_hz: float
    neutron_rate_hz: float


@dataclass(frozen=True, slots=True)
class MuonTruth:
    """``MuonTruth.msg`` (simulation only)."""

    header: Header
    event_id: int
    direction: tuple[float, float, float]
    energy_gev: float
    entry_point: tuple[float, float, float]
    opacity_kg_m2: float
    reached_detector: bool
    material_ids: tuple[str, ...]
    path_lengths_m: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class NeutronTruth:
    """``NeutronTruth.msg`` (simulation only)."""

    header: Header
    expected_rate_hz: float
    footprint_soil_moisture: float
    footprint_radius_m: float


Record = MuonEvent | NeutronPulse | DetectorHousekeeping | MuonTruth | NeutronTruth


@dataclass(frozen=True, slots=True)
class Message:
    """One published message: its topic and record."""

    topic: str
    record: Record


def all_topics(capsule_ids: Sequence[str]) -> list[str]:
    """Return every topic of the given pods (spec section 5), sorted."""
    return sorted(topic(capsule_id, suffix) for capsule_id in capsule_ids for suffix in TOPIC_SUFFIXES)


def muon_frame(capsule_id: str) -> str:
    """``header.frame_id`` of MuonEvent."""
    return prefixed(MUON_DETECTOR_LINK, capsule_id)


def neutron_frame(capsule_id: str) -> str:
    """``header.frame_id`` of NeutronPulse."""
    return prefixed(NEUTRON_DETECTOR_LINK, capsule_id)


def housekeeping_frame(capsule_id: str) -> str:
    """``header.frame_id`` of DetectorHousekeeping."""
    return prefixed(DETECTOR_MOUNT, capsule_id)


TRUTH_FRAME: Final = ROOT_FRAME
