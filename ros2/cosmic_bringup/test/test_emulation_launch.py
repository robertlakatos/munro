"""End-to-end launch test without Isaac Sim (T07 acceptance criteria).

``emulate_static_pods.launch.py`` runs the ``carry_and_place`` scenario on ``slab_void`` for 30 s of
simulation time and records every topic to an MCAP bag. The test checks:

* the topic list (``ros2 topic list``) against spec section 5;
* message types, frame ids, message counts, and that truth exists only under ``sim/truth``;
* that a second run with the same seed records identical message streams.

It needs a built and sourced workspace, the Python packages of ``python/`` on the path and the tables
under ``$MUNRO_ROOT/tables``. Without them it is skipped, unless ``MUNRO_REQUIRE_TABLES=1`` (CI).
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest

DURATION_S = 30.0
SCENARIO = "carry_and_place.yaml"
CAPSULES = ("c01", "c02")
#: Wall-clock wait after the scenario ends: the emulator may lag behind the clock on a slow CI runner, and
#: the run shuts down after this wait (a CI run once lost the last 1.4 s of simulation time with 8 s).
LINGER_S = 20.0
#: Wall-clock allowance for start-up (scene and tables), lingering and shutdown, on top of the run.
OVERHEAD_S = 120.0
TOPIC_LIST_TIMEOUT_S = 60.0
INFRASTRUCTURE_TOPICS = {"/clock", "/tf", "/tf_static", "/rosout", "/parameter_events", "/events/write_split"}
TRUTH_TYPES = {"cosmic_sensor_msgs/msg/MuonTruth", "cosmic_sensor_msgs/msg/NeutronTruth"}
#: Bounds of the per-pod event rate per exposure second (spec section 4: 3-6 Hz open sky; less under the slab).
EVENT_RATE_HZ = (2.0, 7.0)
IMU_RATE_HZ = 100.0
#: The IMU is best effort (spec section 5): accept a few lost samples in the recording.
IMU_MIN_FRACTION = 0.95


def munro_root() -> Path:
    if "MUNRO_ROOT" in os.environ:
        return Path(os.environ["MUNRO_ROOT"])
    return Path(__file__).resolve().parents[3]


def require() -> None:
    reasons = []
    if shutil.which("ros2") is None:
        reasons.append("ros2 is not on the path")
    if not (munro_root() / "tables" / "muon_emin_v0.h5").is_file():
        reasons.append(f"no tables under {munro_root() / 'tables'} (tools/build_tables.py)")
    try:
        import rosbag2_py  # noqa: F401, PLC0415

        import cosmic_emulator  # noqa: F401, PLC0415
    except ImportError as error:
        reasons.append(str(error))
    if reasons:
        if os.environ.get("MUNRO_REQUIRE_TABLES") == "1":
            pytest.fail("; ".join(reasons))
        pytest.skip("; ".join(reasons))


def run(bag: Path, *, list_topics: bool) -> tuple[str, list[str] | None]:
    command = [
        "ros2",
        "launch",
        "cosmic_bringup",
        "emulate_static_pods.launch.py",
        f"munro_root:={munro_root()}",
        f"scenario:={SCENARIO}",
        f"duration_s:={DURATION_S}",
        "record:=true",
        f"bag:={bag}",
        f"linger_s:={LINGER_S}",
        "log_level:=warn",
    ]
    process = subprocess.Popen(  # noqa: S603 - fixed command
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True
    )
    topics = None
    try:
        if list_topics:
            deadline = time.monotonic() + TOPIC_LIST_TIMEOUT_S
            while time.monotonic() < deadline and process.poll() is None:
                listed = subprocess.run(
                    ["ros2", "topic", "list", "--no-daemon"],  # noqa: S607
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=TOPIC_LIST_TIMEOUT_S,
                ).stdout.split()
                if "/c02/cosmic/sim/truth/neutron" in listed and "/clock" in listed:
                    topics = listed
                    break
                time.sleep(1.0)
        output, _ = process.communicate(timeout=DURATION_S + OVERHEAD_S)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGINT)
        output, _ = process.communicate(timeout=30)
        pytest.fail(f"launch did not finish:\n{output}")
    assert process.returncode == 0, output
    assert "process has died" not in output, output
    return output, topics


def read_bag(path: Path) -> tuple[dict[str, str], dict[str, list[bytes]], dict[str, list[int]]]:
    """Topic types, serialized messages and receive times (ns) per topic, in recording order."""
    import rosbag2_py  # noqa: PLC0415

    reader = rosbag2_py.SequentialReader()
    reader.open(rosbag2_py.StorageOptions(uri=str(path), storage_id="mcap"), rosbag2_py.ConverterOptions("cdr", "cdr"))
    types = {entry.name: entry.type for entry in reader.get_all_topics_and_types()}
    messages: dict[str, list[bytes]] = defaultdict(list)
    received: dict[str, list[int]] = defaultdict(list)
    while reader.has_next():
        topic, data, time_ns = reader.read_next()
        messages[topic].append(bytes(data))
        received[topic].append(int(time_ns))
    return types, messages, received


def stamps_s(decoded: list[Any]) -> list[float]:
    return [message.header.stamp.sec + message.header.stamp.nanosec * 1e-9 for message in decoded]


def canonical(type_name: str, data: list[bytes]) -> list[str]:
    """Field-by-field text of each message: exact floats (``repr``), NaN-safe, padding bytes ignored."""
    from rosidl_runtime_py.convert import message_to_ordereddict  # noqa: PLC0415

    return [repr(message_to_ordereddict(message)) for message in decode(type_name, data)]


def decode(type_name: str, data: list[bytes]) -> list[Any]:
    from rclpy.serialization import deserialize_message  # noqa: PLC0415
    from rosidl_runtime_py.utilities import get_message  # noqa: PLC0415

    message_type = get_message(type_name)
    return [deserialize_message(item, message_type) for item in data]


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> list[tuple[dict[str, str], dict[str, list[bytes]], list[str]]]:
    require()
    results = []
    for index in range(2):
        bag = tmp_path_factory.mktemp("bags") / f"run_{index}"
        _, topics = run(bag, list_topics=index == 0)
        types, messages, received = read_bag(bag)
        print(f"run {index}: first receive times (ns) " + str({t: r[:3] for t, r in sorted(received.items())}))
        results.append((types, messages, topics or []))
    return results


def expected_topics() -> list[str]:
    from cosmic_emulator.records import all_topics  # noqa: PLC0415

    return all_topics(CAPSULES)


def test_topic_list_matches_the_spec(runs: list[Any]) -> None:
    listed = runs[0][2]
    assert listed, "ros2 topic list never showed the emulator topics"
    pod_topics = sorted(topic for topic in listed if "/cosmic/" in topic)
    assert pod_topics == expected_topics()
    assert set(listed) - set(pod_topics) <= INFRASTRUCTURE_TOPICS


def test_types_frames_and_truth_isolation(runs: list[Any]) -> None:
    from cosmic_core.frames import DETECTOR_MOUNT, IMU_LINK, MUON_DETECTOR_LINK, NEUTRON_DETECTOR_LINK  # noqa: PLC0415

    types, messages, _ = runs[0]
    for topic in expected_topics():
        assert topic in types, f"{topic} not recorded"
    for topic, type_name in types.items():
        assert (type_name in TRUTH_TYPES) == ("/cosmic/sim/truth/" in topic), (topic, type_name)
    frames = {
        "muon/events": MUON_DETECTOR_LINK,
        "neutron/pulses": NEUTRON_DETECTOR_LINK,
        "housekeeping": DETECTOR_MOUNT,
        "imu": IMU_LINK,
    }
    for capsule_id in CAPSULES:
        for suffix, frame in frames.items():
            topic = f"/{capsule_id}/cosmic/{suffix}"
            decoded = decode(types[topic], messages[topic][:50])
            assert decoded, f"no messages on {topic}"
            assert {message.header.frame_id for message in decoded} == {f"{capsule_id}/{frame}"}
        for suffix in ("sim/truth/muon", "sim/truth/neutron"):
            topic = f"/{capsule_id}/cosmic/{suffix}"
            assert {m.header.frame_id for m in decode(types[topic], messages[topic][:50])} == {"map"}


def test_message_counts(runs: list[Any]) -> None:
    from cosmic_core.config import load_config  # noqa: PLC0415

    acceleration = load_config(munro_root() / "scenes" / "slab_void" / "cosmic_environment.yaml").simulation
    exposure_s = DURATION_S * acceleration.time_acceleration
    types, messages, _ = runs[0]
    seconds = int(DURATION_S) + 1
    for capsule_id in CAPSULES:
        prefix = f"/{capsule_id}/cosmic/"
        events = decode(types[prefix + "muon/events"], messages[prefix + "muon/events"])
        rate_hz = len(events) / exposure_s
        assert EVENT_RATE_HZ[0] <= rate_hz <= EVENT_RATE_HZ[1], (capsule_id, rate_hz)
        assert [event.event_id for event in events] == list(range(len(events)))
        stamps = [event.header.stamp.sec * 1_000_000_000 + event.header.stamp.nanosec for event in events]
        assert stamps == sorted(stamps)
        assert len(messages[prefix + "sim/truth/muon"]) >= len(events)
        for suffix in ("housekeeping", "sim/truth/neutron"):
            stamps = stamps_s(decode(types[prefix + suffix], messages[prefix + suffix]))
            assert stamps == [float(second) for second in range(seconds)], (prefix + suffix, stamps)
        assert len(messages[prefix + "neutron/pulses"]) > 0
        assert len(messages[prefix + "imu"]) >= IMU_MIN_FRACTION * (DURATION_S * IMU_RATE_HZ + 1)


# QUESTION(Q37): reproducible means identical message streams per topic, not an identical bag file.
def test_recording_is_reproducible(runs: list[Any]) -> None:
    """Same seed, scene and scenario: every reliable pod topic carries identical messages in the same order."""
    (types, first, _), (_, second, _) = runs
    differences = []
    for topic in [*expected_topics(), "/tf"]:
        if topic.endswith("/imu"):
            continue  # best effort: completeness is not guaranteed; checked in content below
        a, b = canonical(types[topic], first[topic]), canonical(types[topic], second[topic])
        if a != b:
            index = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
            sample = (a + b)[index][:300]
            differences.append(f"{topic}: {len(a)} vs {len(b)} messages, first difference at {index}: {sample}")
    assert not differences, "\n".join(differences)
    for capsule_id in CAPSULES:
        topic = f"/{capsule_id}/cosmic/imu"
        common = set(canonical(types[topic], first[topic])) & set(canonical(types[topic], second[topic]))
        assert len(common) >= IMU_MIN_FRACTION * len(first[topic])
