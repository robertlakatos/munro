"""Viewer conversions with stand-in message classes, and the Foxglove layout (no ROS needed)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from cosmic_analysis.session import TrailPoint
from cosmic_analysis.viewer import TrailMarker
from cosmic_viewer.convert import (
    NEUTRON_TRAIL_TOPIC,
    SPHERE_LIST,
    SUMMARY,
    TRANSMISSION,
    MessageTypes,
    hits,
    image_message,
    stamp_ns,
    summary_message,
    trail_message,
    viewer_topic,
)

LAYOUT = Path(__file__).resolve().parents[1] / "layouts" / "munro_demo.json"
DEMO_PODS = ("c01", "c02")
TOPIC_PATTERN = re.compile(r"^(/[A-Za-z0-9_/]+)(\.[A-Za-z0-9_.]+)?$")


class Stand:
    """Stand-in for a generated message class: keeps its keyword arguments as attributes."""

    def __init__(self, **fields: Any) -> None:
        """Keep the fields."""
        self.__dict__.update(fields)


STANDS = MessageTypes(**dict.fromkeys(MessageTypes.__dataclass_fields__, Stand))


def test_viewer_topics() -> None:
    assert viewer_topic("c01", TRANSMISSION) == "/viewer/c01/transmission"
    assert viewer_topic("", SUMMARY) == "/viewer/summary"
    assert NEUTRON_TRAIL_TOPIC == "/viewer/neutron_trail"


def test_hits_and_stamp() -> None:
    event = SimpleNamespace(
        header=SimpleNamespace(stamp=SimpleNamespace(sec=3, nanosec=250)),
        hits=[SimpleNamespace(plane=2, layer=1, bar=7, amplitude_pe=12.5, channel_id=72)],
    )
    assert stamp_ns(event.header) == 3_000_000_250
    (hit,) = hits(event)
    assert (hit.plane, hit.layer, hit.bar, hit.amplitude_pe) == (2, 1, 7, 12.5)


def test_image_message() -> None:
    image = np.arange(2 * 3 * 3, dtype=np.uint8).reshape(2, 3, 3)
    message = image_message(STANDS, image, 1_500_000_000, "c01/muon_detector_link")
    assert (message.height, message.width, message.step, message.encoding) == (2, 3, 9, "rgb8")
    assert bytes(message.data) == image.tobytes()
    assert (message.header.stamp.sec, message.header.stamp.nanosec) == (1, 500_000_000)
    assert message.header.frame_id == "c01/muon_detector_link"


def test_summary_message_is_json_without_nan() -> None:
    message = summary_message(STANDS, "c01", {"exposure_s": 12.0, "overall_transmission": float("nan")})
    assert json.loads(message.data) == {"capsule_id": "c01", "exposure_s": 12.0, "overall_transmission": None}


def test_trail_message() -> None:
    trails = {
        "c02": TrailMarker((TrailPoint(1.0, 2.0, 50.0),), np.array([[0.1, 0.2, 0.3]])),
        "c01": TrailMarker((), np.zeros((0, 3))),
    }
    message = trail_message(STANDS, trails, 0)
    first, second = message.markers
    assert (first.ns, first.id, len(first.points)) == ("neutron_trail/c01", 0, 0)
    assert (second.ns, second.id, second.type) == ("neutron_trail/c02", 1, SPHERE_LIST)
    assert (second.points[0].x, second.points[0].y) == (1.0, 2.0)
    assert (second.colors[0].r, second.colors[0].b, second.colors[0].a) == (0.1, 0.3, 1.0)
    assert second.header.frame_id == "map"
    assert trail_message(STANDS, {"": trails["c01"]}, 0).markers[0].ns == "neutron_trail"


def _panels(node: object) -> list[str]:
    if isinstance(node, str):
        return [node]
    assert isinstance(node, dict)
    return _panels(node["first"]) + _panels(node["second"])


def _topics(config: object) -> list[str]:
    found: list[str] = []
    if isinstance(config, dict):
        for key, value in config.items():
            if isinstance(key, str) and key.startswith("/"):
                found.append(key)
            found += _topics(value)
    elif isinstance(config, list):
        for value in config:
            found += _topics(value)
    elif isinstance(config, str) and config.startswith("/"):
        match = TOPIC_PATTERN.match(config)
        assert match, config
        found.append(match.group(1))
    return found


def test_layout_shows_only_existing_topics() -> None:
    layout = json.loads(LAYOUT.read_text())
    assert set(_panels(layout["layout"])) == set(layout["configById"])
    known = {NEUTRON_TRAIL_TOPIC}
    for pod in DEMO_PODS:
        known |= {viewer_topic(pod, TRANSMISSION), viewer_topic(pod, SUMMARY), f"/{pod}/cosmic/housekeeping"}
    topics = set(_topics(layout["configById"]))
    assert topics == known
    assert not any("/sim/truth" in topic for topic in topics)


@pytest.mark.parametrize("pod", DEMO_PODS)
def test_layout_has_an_image_per_demo_pod(pod: str) -> None:
    config = json.loads(LAYOUT.read_text())["configById"]
    assert config[f"Image!{pod}"]["imageMode"]["imageTopic"] == viewer_topic(pod, TRANSMISSION)
