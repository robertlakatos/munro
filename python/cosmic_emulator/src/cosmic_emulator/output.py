"""Recording of emulator messages as Parquet (``cosmic-emulate --out run.parquet``).

One row per message in publication order, like a bag: ``topic``, ``stamp_ns``, ``frame_id`` and one
nullable struct column per message type, of which exactly one is set. Field names and types follow
``cosmic_sensor_msgs`` 0.3.0 (spec section 5): ``float32`` fields are narrowed to float32, vectors and
points (``geometry_msgs``, float64) are structs of x, y, z. The writer adds no timestamps, so equal
inputs give byte-identical files with the same software versions.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Final

import pyarrow as pa
import pyarrow.parquet as pq

from cosmic_emulator import records

COMPRESSION: Final = "zstd"
ROWS_PER_GROUP: Final = 65_536

_VECTOR: Final = pa.struct([("x", pa.float64()), ("y", pa.float64()), ("z", pa.float64())])
_HIT: Final = pa.struct(
    [
        ("channel_id", pa.uint16()),
        ("plane", pa.uint8()),
        ("layer", pa.uint8()),
        ("bar", pa.uint8()),
        ("amplitude_pe", pa.float32()),
        ("time_offset_ps", pa.int32()),
    ]
)
MUON_EVENT: Final = pa.struct([("event_id", pa.uint64()), ("exposure_time_ns", pa.int64()), ("hits", pa.list_(_HIT))])
NEUTRON_PULSE: Final = pa.struct(
    [
        ("pulse_id", pa.uint64()),
        ("exposure_time_ns", pa.int64()),
        ("channel_id", pa.uint8()),
        ("amplitude_pe", pa.float32()),
        ("psd_value", pa.float32()),
    ]
)
HOUSEKEEPING: Final = pa.struct(
    [
        ("interface_version", pa.string()),
        ("capsule_id", pa.string()),
        ("temperature_c", pa.float32()),
        ("pressure_pa", pa.float32()),
        ("relative_humidity", pa.float32()),
        ("absolute_humidity_g_m3", pa.float32()),
        ("sipm_bias_v", pa.float32()),
        ("time_acceleration", pa.float32()),
        ("muon_rate_hz", pa.float32()),
        ("neutron_rate_hz", pa.float32()),
    ]
)
MUON_TRUTH: Final = pa.struct(
    [
        ("event_id", pa.uint64()),
        ("direction", _VECTOR),
        ("energy_gev", pa.float32()),
        ("entry_point", _VECTOR),
        ("opacity_kg_m2", pa.float32()),
        ("reached_detector", pa.bool_()),
        ("material_ids", pa.list_(pa.string())),
        ("path_lengths_m", pa.list_(pa.float32())),
    ]
)
NEUTRON_TRUTH: Final = pa.struct(
    [
        ("expected_rate_hz", pa.float32()),
        ("footprint_soil_moisture", pa.float32()),
        ("footprint_radius_m", pa.float32()),
    ]
)
COLUMNS: Final = {
    records.MuonEvent: "muon_event",
    records.NeutronPulse: "neutron_pulse",
    records.DetectorHousekeeping: "housekeeping",
    records.MuonTruth: "muon_truth",
    records.NeutronTruth: "neutron_truth",
}
SCHEMA: Final = pa.schema(
    [
        ("topic", pa.string()),
        ("stamp_ns", pa.int64()),
        ("frame_id", pa.string()),
        ("muon_event", MUON_EVENT),
        ("neutron_pulse", NEUTRON_PULSE),
        ("housekeeping", HOUSEKEEPING),
        ("muon_truth", MUON_TRUTH),
        ("neutron_truth", NEUTRON_TRUTH),
    ],
    metadata={"format": "munro_emulator_run", "interface_version": records.INTERFACE_VERSION},
)


def _vector(value: tuple[float, float, float]) -> dict[str, float]:
    return {"x": value[0], "y": value[1], "z": value[2]}


def _payload(record: records.Record) -> dict[str, Any]:
    if isinstance(record, records.MuonEvent):
        return {
            "event_id": record.event_id,
            "exposure_time_ns": record.exposure_time_ns,
            "hits": [
                {
                    "channel_id": hit.channel_id,
                    "plane": hit.plane,
                    "layer": hit.layer,
                    "bar": hit.bar,
                    "amplitude_pe": hit.amplitude_pe,
                    "time_offset_ps": hit.time_offset_ps,
                }
                for hit in record.hits
            ],
        }
    if isinstance(record, records.MuonTruth):
        return {
            "event_id": record.event_id,
            "direction": _vector(record.direction),
            "energy_gev": record.energy_gev,
            "entry_point": _vector(record.entry_point),
            "opacity_kg_m2": record.opacity_kg_m2,
            "reached_detector": record.reached_detector,
            "material_ids": list(record.material_ids),
            "path_lengths_m": list(record.path_lengths_m),
        }
    fields = {name: getattr(record, name) for name in record.__slots__ if name != "header"}
    return fields


def to_table(messages: Sequence[records.Message]) -> pa.Table:
    """Convert messages to an Arrow table with :data:`SCHEMA`."""
    columns: dict[str, list[Any]] = {name: [] for name in SCHEMA.names}
    for message in messages:
        record = message.record
        columns["topic"].append(message.topic)
        columns["stamp_ns"].append(record.header.stamp_ns)
        columns["frame_id"].append(record.header.frame_id)
        own = COLUMNS[type(record)]
        for name in COLUMNS.values():
            columns[name].append(_payload(record) if name == own else None)
    return pa.Table.from_pydict(columns, schema=SCHEMA)


class RunWriter:
    """Streaming Parquet writer for a run (use as a context manager)."""

    def __init__(self, path: Path) -> None:
        """Open the file for writing."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self._writer = pq.ParquetWriter(path, SCHEMA, compression=COMPRESSION)
        self._pending: list[records.Message] = []

    def write(self, messages: Iterable[records.Message]) -> None:
        """Queue messages; full row groups are written as they fill."""
        self._pending.extend(messages)
        while len(self._pending) >= ROWS_PER_GROUP:
            self._writer.write_table(to_table(self._pending[:ROWS_PER_GROUP]))
            del self._pending[:ROWS_PER_GROUP]

    def close(self) -> None:
        """Write the remaining messages and close the file."""
        if self._pending:
            self._writer.write_table(to_table(self._pending))
            self._pending = []
        self._writer.close()

    def __enter__(self) -> RunWriter:
        """Return the writer."""
        return self

    def __exit__(self, *exc: object) -> None:
        """Close the file."""
        self.close()
