"""The viewer demo end to end (T12): ``demo.launch.py`` without foxglove_bridge, recorded to an MCAP bag.

Two static pods under ``slab_void`` for 20 s of simulation time. The test checks that the viewer publishes
a heat map per pod with the documented size, a JSON summary whose exposure follows the housekeeping and
whose transmission lies below open sky (the slab absorbs muons), and the neutron trail in ``map``.

Same requirements as ``test_emulation_launch.py``: a sourced workspace, the Python packages and the
tables; skipped without them unless ``MUNRO_REQUIRE_TABLES=1`` (CI).
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
from typing import Any

import pytest
from test_emulation_launch import decode, munro_root, read_bag, require

DURATION_S = 20.0
CAPSULES = ("c01", "c02")
OVERHEAD_S = 120.0
#: Slab of slab_void: the overall transmission lies clearly below open sky (golden data: about 0.91).
TRANSMISSION_RANGE = (0.6, 1.0)
#: Housekeeping is published once per simulated second: the exposure misses at most two of them.
MISSED_HOUSEKEEPING_S = 2.0


@pytest.fixture(scope="module")
def bag(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, str], dict[str, list[bytes]]]:
    require()
    path = tmp_path_factory.mktemp("bags") / "demo"
    command = [
        "ros2",
        "launch",
        "cosmic_bringup",
        "demo.launch.py",
        f"munro_root:={munro_root()}",
        "foxglove:=false",
        f"duration_s:={DURATION_S}",
        "record:=true",
        f"bag:={path}",
        "linger_s:=5.0",
        "log_level:=warn",
    ]
    process = subprocess.Popen(  # noqa: S603 - fixed command
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True
    )
    try:
        output, _ = process.communicate(timeout=DURATION_S + OVERHEAD_S)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGINT)
        output, _ = process.communicate(timeout=30)
        pytest.fail(f"launch did not finish:\n{output}")
    assert process.returncode == 0, output
    assert "process has died" not in output, output
    types, messages, _ = read_bag(path)
    return types, messages


def _last(bag: tuple[dict[str, str], dict[str, list[bytes]]], topic: str) -> Any:
    types, messages = bag
    assert messages.get(topic), f"nothing recorded on {topic}"
    return decode(types[topic], messages[topic][-1:])[0]


@pytest.mark.parametrize("capsule_id", CAPSULES)
def test_heat_map_and_summary(bag: Any, capsule_id: str) -> None:
    from cosmic_analysis.telescope import OFFSETS  # noqa: PLC0415
    from cosmic_analysis.viewer import DEFAULT_CELL_PX  # noqa: PLC0415
    from cosmic_core.config import load_config  # noqa: PLC0415

    image = _last(bag, f"/viewer/{capsule_id}/transmission")
    assert (image.height, image.width, image.encoding) == (
        OFFSETS * DEFAULT_CELL_PX,
        (OFFSETS + 2) * DEFAULT_CELL_PX,
        "rgb8",
    )
    assert len(image.data) == image.height * image.step
    summary = json.loads(_last(bag, f"/viewer/{capsule_id}/summary").data)
    acceleration = load_config(munro_root() / "scenes" / "slab_void" / "cosmic_environment.yaml").simulation
    full_s = DURATION_S * acceleration.time_acceleration
    assert summary["capsule_id"] == capsule_id
    assert summary["position_index"] == 1
    assert full_s - (MISSED_HOUSEKEEPING_S + 1.0) * acceleration.time_acceleration <= summary["exposure_s"] <= full_s
    assert summary["events_in_histogram"] > 0
    assert summary["cells_shown"] > 0
    assert TRANSMISSION_RANGE[0] < summary["overall_transmission"] < TRANSMISSION_RANGE[1]


def test_neutron_trail(bag: Any) -> None:
    trail = _last(bag, "/viewer/neutron_trail")
    assert [marker.ns for marker in trail.markers] == [f"neutron_trail/{c}" for c in CAPSULES]
    for marker in trail.markers:
        assert marker.header.frame_id == "map"
        assert marker.points
        assert len(marker.colors) == len(marker.points)
