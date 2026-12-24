"""T13 acceptance: the full demos against simulation truth (minutes of CPU; ``MUNRO_SLOW=1``, nightly).

Only this test code reads truth (CLAUDE.md section 5 rule 8): it wraps the emulator's step to keep the
``sim/truth/neutron`` records the run itself drops.
"""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from pathlib import Path

import numpy as np
import pytest

from cosmic_emulator import records
from cosmic_emulator.backends import make_backend
from cosmic_emulator.poses import Pose
from cosmic_live import presets
from cosmic_live.run import LiveRun

pytestmark = pytest.mark.skipif(os.environ.get("MUNRO_SLOW") != "1", reason="slow: set MUNRO_SLOW=1")

#: Card T13: θ map against the footprint-weighted truth along the track (QUESTIONS.md Q53).
FIELD_RMSE_LIMIT_M3_M3 = 0.05
#: Card T13: the muon map maximum within 0.5 m (horizontal) of the void centre.
VOID_CENTRE_M = (0.5, 0.25)  # scenes/README.md
VOID_DISTANCE_LIMIT_M = 0.5
#: Only well-measured map cells count for the peak: at least this share of the largest weight.
WELL_COVERED = 0.2


def test_field_map_follows_the_footprint_truth(repo_root: Path, tables_dir: Path) -> None:
    del tables_dir
    run = LiveRun(presets.field(repo_root), make_backend("warp", device="cpu", rng="host"))
    truth: list[tuple[float, float, float]] = []
    step = run.emulator.step

    def keep_truth(
        stamp_ns: int, poses: Mapping[str, Pose], object_poses: Mapping[str, Pose] | None = None
    ) -> list[records.Message]:
        messages = step(stamp_ns, poses, object_poses)
        for message in messages:
            if isinstance(message.record, records.NeutronTruth):
                x, y, _ = poses[run.capsule_ids[0]].translation_m
                truth.append((x, y, message.record.footprint_soil_moisture))
        return messages

    run.emulator.step = keep_truth  # type: ignore[method-assign]
    while not run.finished:
        run.step()
    assert run.moisture is not None
    grid = run.demo.moisture_grid
    assert grid is not None
    theta = run.moisture.moisture_m3_m3()
    points = np.array(truth)
    ix = np.clip(((points[:, 0] - grid.origin_x_m) // grid.cell_m).astype(int), 0, grid.nx - 1)
    iy = np.clip(((points[:, 1] - grid.origin_y_m) // grid.cell_m).astype(int), 0, grid.ny - 1)
    rmse = float(np.sqrt(np.mean((theta[ix, iy] - points[:, 2]) ** 2)))
    print(f"field: {len(points)} truth points, RMSE {rmse:.4f} m3/m3")
    assert rmse <= FIELD_RMSE_LIMIT_M3_M3
    west, east = theta[ix[points[:, 0] < 0], iy[points[:, 0] < 0]], theta[ix[points[:, 0] > 0], iy[points[:, 0] > 0]]
    assert float(np.mean(east)) > float(np.mean(west))  # the moist east half (scenes/README.md)


def test_imaging_map_finds_the_void(repo_root: Path, tables_dir: Path) -> None:
    del tables_dir
    run = LiveRun(presets.imaging(repo_root), make_backend("warp", device="cpu", rng="host"))
    while not run.finished:
        run.step()
    result = run.density_map()
    assert result is not None
    values, weight = result
    grid = run.demo.density_grid
    assert grid is not None
    covered = weight >= WELL_COVERED * float(weight.max())
    peak = np.unravel_index(int(np.argmax(np.where(covered, values, -np.inf))), values.shape)
    x, y = (float(axis[peak]) for axis in grid.centres())
    noise = float(np.nanstd(values[covered]))
    distance = math.dist((x, y), VOID_CENTRE_M)
    positions = run.density.positions if run.density is not None else 0
    print(
        f"imaging: {positions} positions, peak {values[peak]:+.4f} ({values[peak] / noise:.1f} sigma)"
        f" at ({x:.2f}, {y:.2f}), {distance:.2f} m from the void"
    )
    assert distance <= VOID_DISTANCE_LIMIT_M
