"""Pod poses: ``map → <p>capsule_footprint`` (spec section 3) and scripted trajectories from CSV.

CSV format (one header line, comma-separated): ``time_s,capsule_id,x_m,y_m,z_m,qx,qy,qz,qw``. Between
two rows of a capsule the translation is interpolated linearly and the rotation by normalised linear
interpolation of the quaternions (same hemisphere); before the first row and after the last the pose is
held. Rows of a capsule must be in strictly increasing time.
"""

from __future__ import annotations

import csv
import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_core.units import s_to_ns

FloatArray = npt.NDArray[np.float64]

CSV_COLUMNS: Final = ("time_s", "capsule_id", "x_m", "y_m", "z_m", "qx", "qy", "qz", "qw")
MATRIX_SIZE: Final = 4
UNIT_TOLERANCE: Final = 1.0e-6


@dataclass(frozen=True)
class Pose:
    """A rigid transform ``map → capsule_footprint``: translation and unit quaternion (x, y, z, w)."""

    translation_m: tuple[float, float, float]
    rotation_xyzw: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)

    def rotation_matrix(self) -> FloatArray:
        """Column-vector rotation matrix R (p_map = R p_local + t)."""
        x, y, z, w = self.rotation_xyzw
        norm = math.sqrt(x * x + y * y + z * z + w * w)
        if abs(norm - 1.0) > UNIT_TOLERANCE:
            raise ValueError(f"rotation quaternion must be a unit quaternion, norm {norm}")
        x, y, z, w = x / norm, y / norm, z / norm, w / norm
        return np.array(
            [
                [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
            ]
        )

    def row_matrix(self) -> FloatArray:
        """USD-style row-vector local-to-world matrix (for ``cosmic_scene.usd.to_world``)."""
        matrix = np.eye(MATRIX_SIZE)
        matrix[:3, :3] = self.rotation_matrix().T
        matrix[3, :3] = self.translation_m
        return matrix

    def apply(self, points_local: FloatArray) -> FloatArray:
        """Transform (N, 3) points from capsule_footprint to map."""
        result: FloatArray = points_local @ self.rotation_matrix().T + np.asarray(self.translation_m)
        return result


@dataclass(frozen=True)
class Trajectory:
    """Time-stamped poses of one capsule."""

    times_ns: tuple[int, ...]
    poses: tuple[Pose, ...]

    def at(self, time_ns: int) -> Pose:
        """Return the interpolated pose at a time."""
        times = self.times_ns
        if time_ns <= times[0]:
            return self.poses[0]
        if time_ns >= times[-1]:
            return self.poses[-1]
        index = int(np.searchsorted(times, time_ns, side="right"))
        t0, t1 = times[index - 1], times[index]
        a, b = self.poses[index - 1], self.poses[index]
        f = (time_ns - t0) / (t1 - t0)
        translation = tuple(pa + f * (pb - pa) for pa, pb in zip(a.translation_m, b.translation_m, strict=True))
        qa, qb = np.array(a.rotation_xyzw), np.array(b.rotation_xyzw)
        if float(qa @ qb) < 0.0:
            qb = -qb
        q = qa + f * (qb - qa)
        q /= np.linalg.norm(q)
        return Pose(
            (translation[0], translation[1], translation[2]),
            (float(q[0]), float(q[1]), float(q[2]), float(q[3])),
        )


class PoseFileError(ValueError):
    """A pose CSV file is malformed."""


def read_pose_csv(path: Path) -> dict[str, Trajectory]:
    """Read a pose CSV file into one trajectory per capsule id."""
    rows: dict[str, list[tuple[int, Pose]]] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if header is None or tuple(name.strip() for name in header) != CSV_COLUMNS:
            raise PoseFileError(f"{path}: header must be {','.join(CSV_COLUMNS)}")
        for line_number, row in enumerate(reader, start=2):
            if not row:
                continue
            if len(row) != len(CSV_COLUMNS):
                raise PoseFileError(f"{path}:{line_number}: expected {len(CSV_COLUMNS)} columns")
            try:
                time_s, x, y, z, qx, qy, qz, qw = (float(row[i]) for i in (0, 2, 3, 4, 5, 6, 7, 8))
            except ValueError as error:
                raise PoseFileError(f"{path}:{line_number}: {error}") from error
            pose = Pose((x, y, z), (qx, qy, qz, qw))
            try:
                pose.rotation_matrix()
            except ValueError as error:
                raise PoseFileError(f"{path}:{line_number}: {error}") from error
            rows.setdefault(row[1].strip(), []).append((s_to_ns(time_s), pose))
    trajectories = {}
    for capsule_id, entries in rows.items():
        times = [time for time, _ in entries]
        if any(later <= earlier for earlier, later in itertools.pairwise(times)):
            raise PoseFileError(f"{path}: times of capsule {capsule_id!r} must increase strictly")
        trajectories[capsule_id] = Trajectory(tuple(times), tuple(pose for _, pose in entries))
    if not trajectories:
        raise PoseFileError(f"{path}: no poses")
    return trajectories


def poses_at(trajectories: Mapping[str, Trajectory], capsule_ids: Sequence[str], time_ns: int) -> dict[str, Pose]:
    """Return every configured capsule's pose at a time.

    Raises:
        PoseFileError: if a configured capsule has no trajectory.
    """
    missing = [capsule_id for capsule_id in capsule_ids if capsule_id not in trajectories]
    if missing:
        raise PoseFileError(f"no poses for capsules {missing}")
    return {capsule_id: trajectories[capsule_id].at(time_ns) for capsule_id in capsule_ids}
