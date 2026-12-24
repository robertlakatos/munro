"""Tests of the ROS-free helpers of the ROS 2 node (T07): schedule, IMU, scenarios, topic list."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from cosmic_emulator import records
from cosmic_emulator.imu import ImuEmulator, body_rate_rad_s
from cosmic_emulator.models.neutron import STANDARD_GRAVITY_M_S2
from cosmic_emulator.poses import Pose
from cosmic_emulator.scenario import ScenarioError, load_scenario, scenario_from_document, yaw_pose
from cosmic_emulator.schedule import Schedule

MS = 1_000_000
REPO = Path(__file__).resolve().parents[3]


# --- schedule -----------------------------------------------------------------------------------------
def test_schedule_hands_out_each_grid_time_once_in_order() -> None:
    schedule = Schedule({"step": 100 * MS, "imu": 10 * MS})
    assert schedule.due(25 * MS) == []
    assert schedule.due(25 * MS) == []
    later = schedule.due(100 * MS)
    assert later == [(t * MS, "imu") for t in (30, 40, 50, 60, 70, 80, 90)] + [(100 * MS, "step"), (100 * MS, "imu")]


def test_schedule_starts_on_the_grid_and_resets() -> None:
    schedule = Schedule({"step": 100 * MS})
    assert schedule.due(0) == [(0, "step")]
    assert schedule.due(250 * MS) == [(100 * MS, "step"), (200 * MS, "step")]
    schedule.reset()
    assert schedule.due(150 * MS) == []
    assert schedule.due(200 * MS) == [(200 * MS, "step")]


@pytest.mark.parametrize("periods", [{}, {"step": 0}, {"step": -1}])
def test_schedule_rejects_bad_periods(periods: dict[str, int]) -> None:
    with pytest.raises(ValueError, match="positive"):
        Schedule(periods)


@given(st.lists(st.integers(min_value=0, max_value=5_000), min_size=1, max_size=30))
def test_schedule_does_not_depend_on_the_clock_cadence(clock_ms: list[int]) -> None:
    """Whatever clock messages arrive, the union of due times is the grid between first and last."""
    ticks = sorted(clock_ms)
    schedule = Schedule({"step": 100 * MS, "imu": 10 * MS})
    handed = [entry for tick in ticks for entry in schedule.due(tick * MS)]
    reference = Schedule({"step": 100 * MS, "imu": 10 * MS})
    expected = reference.due(ticks[0] * MS) + reference.due(ticks[-1] * MS)
    assert handed == expected
    assert handed == sorted(handed, key=lambda entry: (entry[0], entry[1] != "step"))


# --- IMU ----------------------------------------------------------------------------------------------
def test_imu_at_rest_measures_gravity() -> None:
    imu = ImuEmulator("c01")
    samples = [imu.sample(t * 10 * MS, Pose((1.0, 2.0, 0.0))) for t in range(4)]
    assert samples[0].frame_id == "c01/imu_link"
    for sample in samples:
        assert sample.angular_velocity_rad_s == (0.0, 0.0, 0.0)
        assert sample.linear_acceleration_m_s2 == pytest.approx((0.0, 0.0, STANDARD_GRAVITY_M_S2))
        assert sample.orientation_xyzw == (0.0, 0.0, 0.0, 1.0)


def test_imu_turning_and_accelerating() -> None:
    imu = ImuEmulator("")
    rate_rad_s = 0.5
    accel_m_s2 = 2.0
    dt_s = 0.01
    sample = None
    for k in range(5):
        t_s = k * dt_s
        pose = yaw_pose((0.5 * accel_m_s2 * t_s**2, 0.0, 0.0), math.degrees(rate_rad_s * t_s))
        sample = imu.sample(round(t_s * 1e9), pose)
    assert sample is not None
    assert sample.frame_id == "imu_link"
    assert sample.angular_velocity_rad_s == pytest.approx((0.0, 0.0, rate_rad_s), rel=1e-9)
    # Specific force in the body frame: the translation acceleration rotated by -yaw, plus the
    # centripetal acceleration of the lever arm (-0.14, -0.14) of imu_link, plus gravity.
    yaw = rate_rad_s * 4 * dt_s
    lever = np.array([-0.14, -0.14])
    expected_xy = np.array([accel_m_s2 * math.cos(yaw), -accel_m_s2 * math.sin(yaw)]) - rate_rad_s**2 * lever
    # The backward second difference belongs to the middle sample: an error of order ω Δt |a| = 1e-2.
    lag_tolerance_m_s2 = rate_rad_s * dt_s * accel_m_s2 * 0.05
    assert sample.linear_acceleration_m_s2[:2] == pytest.approx(tuple(expected_xy), abs=lag_tolerance_m_s2)
    assert sample.linear_acceleration_m_s2[2] == pytest.approx(STANDARD_GRAVITY_M_S2)


def test_imu_tilt_and_errors() -> None:
    tilt = Pose((0.0, 0.0, 0.0), (math.sin(0.05), 0.0, 0.0, math.cos(0.05)))
    imu = ImuEmulator("c02")
    sample = imu.sample(0, tilt)
    assert sample.linear_acceleration_m_s2[1] == pytest.approx(STANDARD_GRAVITY_M_S2 * math.sin(0.1))
    with pytest.raises(ValueError, match="increasing"):
        imu.sample(0, tilt)
    imu.reset()
    assert imu.sample(0, tilt) == sample


def test_body_rate_takes_the_short_way() -> None:
    a = yaw_pose((0.0, 0.0, 0.0), 179.0)
    b = Pose((0.0, 0.0, 0.0), tuple(-c for c in yaw_pose((0.0, 0.0, 0.0), -179.0).rotation_xyzw))  # type: ignore[arg-type]
    assert body_rate_rad_s(a, b, 1.0) == pytest.approx((0.0, 0.0, math.radians(2.0)))


# --- scenarios ----------------------------------------------------------------------------------------
def test_shipped_scenarios_are_valid() -> None:
    paths = sorted((REPO / "ros2" / "cosmic_pose_scripts" / "scenarios").glob("*.yaml"))
    assert {path.stem for path in paths} >= {"static_pods", "carry_and_place", "field_drive"}
    for path in paths:
        scenario = load_scenario(path)
        assert scenario.clock_period_ns > 0
        assert scenario.capsules


def test_scenario_document() -> None:
    scenario = scenario_from_document(
        {
            "clock_period_s": 0.01,
            "capsules": {
                "c01": {"static": True, "waypoints": [{"time_s": 0, "position_m": [1, 2, 0]}]},
                "c02": {
                    "waypoints": [
                        {"time_s": 0, "position_m": [0, 0, 0.4], "yaw_deg": 90},
                        {"time_s": 2, "position_m": [2, 0, 0.4], "yaw_deg": 90},
                    ]
                },
            },
        }
    )
    assert scenario.duration_ns is None
    assert scenario.clock_period_ns == 10 * MS
    assert scenario.capsules["c01"].static
    pose = scenario.capsules["c02"].trajectory.at(1_000_000_000)
    assert pose.translation_m == pytest.approx((1.0, 0.0, 0.4))
    assert pose.rotation_xyzw == pytest.approx((0.0, 0.0, math.sqrt(0.5), math.sqrt(0.5)))


GOOD_WAYPOINT = {"time_s": 0, "position_m": [0, 0, 0]}


@pytest.mark.parametrize(
    ("document", "message"),
    [
        ([], "mapping"),
        ({"clock_period_s": 0.01, "capsules": {}, "extra": 1}, "unknown keys"),
        ({"clock_period_s": "fast", "capsules": {}}, "finite number"),
        ({"clock_period_s": True, "capsules": {}}, "finite number"),
        ({"clock_period_s": 0.0, "capsules": {}}, "clock_period_s must be"),
        ({"clock_period_s": 0.01, "duration_s": -1, "capsules": {}}, "clock_period_s must be"),
        ({"clock_period_s": 0.01, "capsules": {}}, "non-empty mapping"),
        ({"clock_period_s": 0.01, "capsules": {"x1": {"waypoints": [GOOD_WAYPOINT]}}}, "invalid capsule id"),
        ({"clock_period_s": 0.01, "capsules": {"c01": {"static": "yes", "waypoints": [GOOD_WAYPOINT]}}}, "true or"),
        ({"clock_period_s": 0.01, "capsules": {"c01": {"waypoints": []}}}, "non-empty list"),
        (
            {"clock_period_s": 0.01, "capsules": {"c01": {"static": True, "waypoints": [GOOD_WAYPOINT] * 2}}},
            "exactly one",
        ),
        ({"clock_period_s": 0.01, "capsules": {"c01": {"waypoints": [GOOD_WAYPOINT] * 2}}}, "increase strictly"),
        ({"clock_period_s": 0.01, "capsules": {"c01": {"waypoints": [{"time_s": 0}]}}}, "required"),
        (
            {"clock_period_s": 0.01, "capsules": {"c01": {"waypoints": [{"time_s": 0, "position_m": [0, 0]}]}}},
            "list of 3",
        ),
        (
            {"clock_period_s": 0.01, "capsules": {"c01": {"waypoints": [{"time_s": -1, "position_m": [0, 0, 0]}]}}},
            ">= 0",
        ),
        ({"clock_period_s": 0.01, "capsules": {"c01": {"waypoints": [{**GOOD_WAYPOINT, "roll": 1}]}}}, "unknown"),
    ],
)
def test_scenario_errors(document: object, message: str) -> None:
    with pytest.raises(ScenarioError, match=message):
        scenario_from_document(document)


def test_scenario_file_errors(tmp_path: Path) -> None:
    broken = tmp_path / "broken.yaml"
    broken.write_text("clock_period_s: [", encoding="utf-8")
    with pytest.raises(ScenarioError, match=r"broken\.yaml"):
        load_scenario(broken)
    invalid = tmp_path / "invalid.yaml"
    invalid.write_text("clock_period_s: 0.01\n", encoding="utf-8")
    with pytest.raises(ScenarioError, match=r"invalid\.yaml: capsules"):
        load_scenario(invalid)


# --- topics -------------------------------------------------------------------------------------------
def test_all_topics_follow_the_spec_table() -> None:
    assert records.all_topics(("",)) == sorted(
        [
            "/cosmic/muon/events",
            "/cosmic/neutron/pulses",
            "/cosmic/housekeeping",
            "/cosmic/imu",
            "/cosmic/sim/truth/muon",
            "/cosmic/sim/truth/neutron",
        ]
    )
    assert len(records.all_topics(("c01", "c02"))) == 2 * len(records.TOPIC_SUFFIXES)
    assert "/c02/cosmic/sim/truth/neutron" in records.all_topics(("c01", "c02"))
