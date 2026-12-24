"""Record → message conversion: with stand-in classes everywhere, with the real classes under ROS 2."""

from __future__ import annotations

import math
from typing import Any

import pytest

from cosmic_emulator import records
from cosmic_emulator.imu import ImuSample
from cosmic_emulator_node.convert import TOPIC_QOS, TOPIC_TYPES, MessageTypes, imu_message, to_message

HEADER = records.Header(1_500_000_001, "c01/muon_detector_link")
HIT = records.MuonHit(channel_id=27, plane=1, layer=0, bar=1, amplitude_pe=21.0, time_offset_ps=-15)
RECORDS: tuple[records.Record, ...] = (
    records.MuonEvent(HEADER, 3, 150_000_000_100, (HIT,)),
    records.NeutronPulse(records.Header(5, "c01/neutron_detector_link"), 7, 500, 1, 98.5, 0.61),
    records.DetectorHousekeeping(
        records.Header(0, "c01/detector_mount"), "0.3.0", "c01", 15.0, 101325.0, math.nan, 8.0, 0.0, 100.0, 5.1, 0.2
    ),
    records.MuonTruth(
        records.Header(1, "map"),
        2**63 + 4,
        (0.0, 0.6, -0.8),
        3.5,
        (1.0, 2.0, 0.3),
        9200.0,
        False,
        ("air", "concrete"),
        (2.2, 0.4),
    ),
    records.NeutronTruth(records.Header(2, "map"), 0.17, 0.12, 160.0),
)


class Stand:
    """Stand-in for a generated message class: keyword fields become attributes."""

    def __init__(self, **fields: Any) -> None:
        """Store the fields as attributes."""
        self.__dict__.update(fields)


def stand_types() -> MessageTypes:
    return MessageTypes(**{name: type(name, (Stand,), {}) for name in MessageTypes.__dataclass_fields__})


def ros_types() -> MessageTypes:
    pytest.importorskip("cosmic_sensor_msgs.msg")
    return MessageTypes.from_ros()


@pytest.fixture(params=["stand-in", "ros"])
def types(request: pytest.FixtureRequest) -> MessageTypes:
    return stand_types() if request.param == "stand-in" else ros_types()


def fields_of(message: Any) -> dict[str, Any]:
    if hasattr(message, "get_fields_and_field_types"):
        return {name: getattr(message, name) for name in message.get_fields_and_field_types()}
    return dict(vars(message))


def test_every_record_field_is_copied(types: MessageTypes) -> None:
    for record in RECORDS:
        message = to_message(types, record)
        assert type(message).__name__ == type(record).__name__
        copied = fields_of(message)
        assert list(copied) == list(record.__dataclass_fields__)
        assert message.header.frame_id == record.header.frame_id
        stamp = message.header.stamp
        assert stamp.sec * 1_000_000_000 + stamp.nanosec == record.header.stamp_ns


def test_values(types: MessageTypes) -> None:
    event, _, housekeeping, truth, _ = (to_message(types, record) for record in RECORDS)
    assert event.event_id == 3
    assert event.exposure_time_ns == 150_000_000_100
    assert len(event.hits) == 1
    assert (event.hits[0].channel_id, event.hits[0].time_offset_ps) == (27, -15)
    assert math.isnan(housekeeping.relative_humidity)
    assert housekeeping.capsule_id == "c01"
    assert truth.event_id == 2**63 + 4
    assert (truth.direction.y, truth.entry_point.x) == (0.6, 1.0)
    assert list(truth.material_ids) == ["air", "concrete"]
    assert list(truth.path_lengths_m) == pytest.approx([2.2, 0.4])
    assert truth.reached_detector is False


def test_imu(types: MessageTypes) -> None:
    sample = ImuSample(10_000_000, "c02/imu_link", (0.0, 0.0, 0.0, 1.0), (0.0, 0.0, 0.5), (0.1, 0.0, 9.80665))
    message = imu_message(types, sample)
    assert message.header.frame_id == "c02/imu_link"
    assert message.header.stamp.nanosec == 10_000_000
    assert message.angular_velocity.z == 0.5
    assert message.linear_acceleration.z == 9.80665
    assert message.orientation.w == 1.0


def test_qos_and_types_cover_every_topic() -> None:
    assert set(TOPIC_QOS) == set(records.TOPIC_SUFFIXES) == set(TOPIC_TYPES)
    assert TOPIC_QOS[records.IMU] == (False, 10)
    assert stand_types().type_of(records.MUON_TRUTH).__name__ == "MuonTruth"
