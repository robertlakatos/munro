"""Pose player helpers and the shipped scenarios (needs a sourced ROS 2 environment for the messages)."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from cosmic_emulator.poses import Pose
from cosmic_emulator.scenario import load_scenario

SCENARIOS = sorted((Path(__file__).resolve().parents[1] / "scenarios").glob("*.yaml"))


def test_names() -> None:
    from cosmic_pose_scripts.pose_player import _names  # noqa: PLC0415

    assert _names(" a, ,b ,a") == {"a", "b"}
    assert _names("") == set()


def test_transform_message() -> None:
    pytest.importorskip("geometry_msgs.msg")
    from cosmic_pose_scripts.pose_player import transform  # noqa: PLC0415

    half = math.radians(90.0) / 2.0
    message = transform("c02", Pose((1.0, 2.0, 0.4), (0.0, 0.0, math.sin(half), math.cos(half))), 2_500_000_000)
    assert (message.header.frame_id, message.child_frame_id) == ("map", "c02/capsule_footprint")
    assert (message.header.stamp.sec, message.header.stamp.nanosec) == (2, 500_000_000)
    assert message.transform.translation.z == 0.4
    assert message.transform.rotation.z == pytest.approx(math.sqrt(0.5))


@pytest.mark.parametrize("path", SCENARIOS, ids=[path.stem for path in SCENARIOS])
def test_scenarios_load(path: Path) -> None:
    scenario = load_scenario(path)
    assert scenario.capsules
