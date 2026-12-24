"""Soil-moisture rasters (QUESTION(Q16))."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from cosmic_scene import raster
from cosmic_scene.raster import MoistureRaster, RasterError, read_raster, write_raster


def sample(values: np.ndarray | None = None) -> MoistureRaster:
    grid = np.array([[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]]) if values is None else values
    return MoistureRaster(grid, (-3.0, -2.0), 2.0, {"provenance": "synthetic"})


def test_round_trip_and_metadata(tmp_path: Path) -> None:
    path = tmp_path / "r.npz"
    write_raster(path, sample())
    loaded = read_raster(path)
    assert np.array_equal(loaded.vwc_m3_m3, sample().vwc_m3_m3)
    assert loaded.origin_m == (-3.0, -2.0)
    assert loaded.resolution_m == 2.0
    assert loaded.metadata == {"format": raster.FORMAT, "format_version": 1, "provenance": "synthetic"}
    assert loaded.problems() == []
    assert loaded.shape == (2, 3)
    assert loaded.extent_m == (-3.0, -2.0, 3.0, 2.0)


def test_writing_is_deterministic(tmp_path: Path) -> None:
    write_raster(tmp_path / "a.npz", sample())
    write_raster(tmp_path / "b.npz", sample())
    assert (tmp_path / "a.npz").read_bytes() == (tmp_path / "b.npz").read_bytes()
    with zipfile.ZipFile(tmp_path / "a.npz") as archive:
        assert [info.date_time for info in archive.infolist()] == [raster.ZIP_EPOCH] * len(raster.MEMBERS)
        assert {info.compress_type for info in archive.infolist()} == {zipfile.ZIP_STORED}


def test_value_at() -> None:
    grid = sample()
    assert grid.value_at(-3.0, -2.0, 9.0) == 0.1  # lower-left corner belongs to cell [0, 0]
    assert grid.value_at(2.9, 1.9, 9.0) == 0.6
    assert grid.value_at(-1.0, 0.0, 9.0) == 0.5  # x on a cell edge goes to the upper cell
    assert grid.value_at(3.0, 0.0, 9.0) == 9.0  # outside: default
    assert grid.value_at(0.0, -2.1, 9.0) == 9.0


@given(st.floats(-3.0, 2.999), st.floats(-2.0, 1.999))
def test_value_at_inside_is_a_cell_value(x_m: float, y_m: float) -> None:
    grid = sample()
    assert grid.value_at(x_m, y_m, -1.0) in grid.vwc_m3_m3


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"vwc_m3_m3": np.array([0.1, 0.2])}, "non-empty 2-D"),
        ({"vwc_m3_m3": np.zeros((0, 3))}, "non-empty 2-D"),
        ({"vwc_m3_m3": np.array([[0.1, np.nan]])}, "NaN"),
        ({"vwc_m3_m3": np.array([[0.1, 1.2]])}, "must lie in"),
        ({"vwc_m3_m3": np.array([[-0.1, 0.2]])}, "must lie in"),
        ({"resolution_m": 0.0}, "resolution_m must be positive"),
        ({"origin_m": (np.inf, 0.0)}, "origin_m must be finite"),
    ],
)
def test_problems(change: dict[str, object], problem: str) -> None:
    base = sample()
    fields = {"vwc_m3_m3": base.vwc_m3_m3, "origin_m": base.origin_m, "resolution_m": base.resolution_m}
    fields.update(change)
    broken = MoistureRaster(metadata={"format": raster.FORMAT, "format_version": 1}, **fields)  # type: ignore[arg-type]
    assert any(problem in found for found in broken.problems())


def test_metadata_format_is_checked() -> None:
    assert any("metadata must name" in p for p in sample().problems())


def test_read_errors(tmp_path: Path) -> None:
    (tmp_path / "junk.npz").write_bytes(b"not a zip")
    with pytest.raises(RasterError, match=re.escape("junk.npz")):
        read_raster(tmp_path / "junk.npz")
    np.savez(tmp_path / "partial.npz", vwc_m3_m3=np.zeros((2, 2)))
    with pytest.raises(RasterError, match="missing members"):
        read_raster(tmp_path / "partial.npz")
    meta = np.asarray('["a list"]')
    np.savez(
        tmp_path / "meta.npz", vwc_m3_m3=np.zeros((2, 2)), origin_m=np.zeros(2), resolution_m=1.0, metadata_json=meta
    )
    with pytest.raises(RasterError, match="must be a JSON object"):
        read_raster(tmp_path / "meta.npz")
    np.savez(
        tmp_path / "origin.npz", vwc_m3_m3=np.zeros((2, 2)), origin_m=np.zeros(3), resolution_m=1.0, metadata_json="{}"
    )
    with pytest.raises(RasterError, match="shape"):
        read_raster(tmp_path / "origin.npz")
    with pytest.raises(RasterError, match=re.escape("missing.npz")):
        read_raster(tmp_path / "missing.npz")
