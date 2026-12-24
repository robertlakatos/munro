"""Records of ``cosmic_emulator`` → ROS 2 messages, and the QoS table of spec section 5.

This module imports no ROS package: the message classes are passed in as :class:`MessageTypes`, so the
conversion is tested with stand-in classes as well as with the real ones. Generated ROS 2 message classes
take their fields as keyword arguments, and so do the stand-ins.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

from cosmic_core.units import NS_PER_S
from cosmic_emulator import records
from cosmic_emulator.imu import ImuSample

#: QoS per topic suffix (spec section 5): (reliable, keep-last depth).
TOPIC_QOS: Final = {
    records.MUON_EVENTS: (True, 1000),
    records.NEUTRON_PULSES: (True, 1000),
    records.HOUSEKEEPING: (True, 10),
    records.IMU: (False, 10),
    records.MUON_TRUTH: (True, 1000),
    records.NEUTRON_TRUTH: (True, 10),
}
#: Message type name per topic suffix.
TOPIC_TYPES: Final = {
    records.MUON_EVENTS: "MuonEvent",
    records.NEUTRON_PULSES: "NeutronPulse",
    records.HOUSEKEEPING: "DetectorHousekeeping",
    records.IMU: "Imu",
    records.MUON_TRUTH: "MuonTruth",
    records.NEUTRON_TRUTH: "NeutronTruth",
}


@dataclass(frozen=True)
class MessageTypes:
    """The message classes used by the conversion."""

    Time: Any
    Header: Any
    Vector3: Any
    Point: Any
    Quaternion: Any
    Imu: Any
    MuonHit: Any
    MuonEvent: Any
    NeutronPulse: Any
    DetectorHousekeeping: Any
    MuonTruth: Any
    NeutronTruth: Any

    @classmethod
    def from_ros(cls) -> MessageTypes:
        """Return the generated ROS 2 classes (needs a sourced ROS 2 environment)."""
        from builtin_interfaces.msg import Time  # noqa: PLC0415 - ROS is imported only here
        from cosmic_sensor_msgs import msg as cosmic  # noqa: PLC0415
        from geometry_msgs.msg import Point, Quaternion, Vector3  # noqa: PLC0415
        from sensor_msgs.msg import Imu  # noqa: PLC0415
        from std_msgs.msg import Header  # noqa: PLC0415

        return cls(
            Time=Time,
            Header=Header,
            Vector3=Vector3,
            Point=Point,
            Quaternion=Quaternion,
            Imu=Imu,
            MuonHit=cosmic.MuonHit,
            MuonEvent=cosmic.MuonEvent,
            NeutronPulse=cosmic.NeutronPulse,
            DetectorHousekeeping=cosmic.DetectorHousekeeping,
            MuonTruth=cosmic.MuonTruth,
            NeutronTruth=cosmic.NeutronTruth,
        )

    def type_of(self, suffix: str) -> Any:
        """Return the message class published on a topic suffix."""
        return getattr(self, TOPIC_TYPES[suffix])


def stamp(types: MessageTypes, time_ns: int) -> Any:
    """``builtin_interfaces/Time`` of a simulation time in nanoseconds."""
    return types.Time(sec=time_ns // NS_PER_S, nanosec=time_ns % NS_PER_S)


def header(types: MessageTypes, value: records.Header) -> Any:
    """``std_msgs/Header`` of a record header."""
    return types.Header(stamp=stamp(types, value.stamp_ns), frame_id=value.frame_id)


def to_message(types: MessageTypes, record: records.Record) -> Any:
    """Convert one record to its message, field by field (spec section 5)."""
    match record:
        case records.MuonEvent():
            return types.MuonEvent(
                header=header(types, record.header),
                event_id=record.event_id,
                exposure_time_ns=record.exposure_time_ns,
                hits=[
                    types.MuonHit(
                        channel_id=hit.channel_id,
                        plane=hit.plane,
                        layer=hit.layer,
                        bar=hit.bar,
                        amplitude_pe=hit.amplitude_pe,
                        time_offset_ps=hit.time_offset_ps,
                    )
                    for hit in record.hits
                ],
            )
        case records.NeutronPulse():
            return types.NeutronPulse(
                header=header(types, record.header),
                pulse_id=record.pulse_id,
                exposure_time_ns=record.exposure_time_ns,
                channel_id=record.channel_id,
                amplitude_pe=record.amplitude_pe,
                psd_value=record.psd_value,
            )
        case records.DetectorHousekeeping():
            return types.DetectorHousekeeping(
                header=header(types, record.header),
                interface_version=record.interface_version,
                capsule_id=record.capsule_id,
                temperature_c=record.temperature_c,
                pressure_pa=record.pressure_pa,
                relative_humidity=record.relative_humidity,
                absolute_humidity_g_m3=record.absolute_humidity_g_m3,
                sipm_bias_v=record.sipm_bias_v,
                time_acceleration=record.time_acceleration,
                muon_rate_hz=record.muon_rate_hz,
                neutron_rate_hz=record.neutron_rate_hz,
            )
        case records.MuonTruth():
            x, y, z = record.direction
            px, py, pz = record.entry_point
            return types.MuonTruth(
                header=header(types, record.header),
                event_id=record.event_id,
                direction=types.Vector3(x=x, y=y, z=z),
                energy_gev=record.energy_gev,
                entry_point=types.Point(x=px, y=py, z=pz),
                opacity_kg_m2=record.opacity_kg_m2,
                reached_detector=record.reached_detector,
                material_ids=list(record.material_ids),
                path_lengths_m=list(record.path_lengths_m),
            )
        case records.NeutronTruth():
            return types.NeutronTruth(
                header=header(types, record.header),
                expected_rate_hz=record.expected_rate_hz,
                footprint_soil_moisture=record.footprint_soil_moisture,
                footprint_radius_m=record.footprint_radius_m,
            )
    raise TypeError(f"no message for {type(record).__name__}")  # pragma: no cover - exhaustive


def imu_message(types: MessageTypes, sample: ImuSample) -> Any:
    """``sensor_msgs/Imu`` of an ideal IMU reading; zero covariances mean "unknown" (physics_models.md 5.4)."""
    qx, qy, qz, qw = sample.orientation_xyzw
    wx, wy, wz = sample.angular_velocity_rad_s
    ax, ay, az = sample.linear_acceleration_m_s2
    return types.Imu(
        header=types.Header(stamp=stamp(types, sample.stamp_ns), frame_id=sample.frame_id),
        orientation=types.Quaternion(x=qx, y=qy, z=qz, w=qw),
        angular_velocity=types.Vector3(x=wx, y=wy, z=wz),
        linear_acceleration=types.Vector3(x=ax, y=ay, z=az),
    )
