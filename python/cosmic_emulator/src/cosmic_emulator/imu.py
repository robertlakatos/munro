"""Ideal IMU on the tracker (``docs/physics_models.md`` section 5.4; spec section 5, ``/<p>cosmic/imu``).

The IMU chip is fixed to ``<p>imu_link`` (spec section 3). The emulator derives its readings from the
pod pose ``map → <p>capsule_footprint`` sampled on a fixed grid:

* orientation: the rotation ``map → <p>imu_link``, equal to that of the pod in v0 (axis-aligned frames);
* angular velocity in ``<p>imu_link``: the rotation between the last two samples, Δq = q₁* ⊗ q₂, as
  axis · angle / Δt;
* linear acceleration (specific force, what an accelerometer measures) in ``<p>imu_link``:
  Rᵀ (a + g ẑ), with a the second difference of the ``imu_link`` origin over the last three samples
  and g the standard acceleration of gravity.

Before enough samples exist the missing rate is taken as zero (a pod at rest). Noise, bias and scale
errors are not simulated: they are ``needs_measurement`` (section 5), so the covariances published with
the readings are zero, which ``sensor_msgs/Imu`` defines as "covariance unknown".
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_core.frames import CAPSULE_FOOTPRINT, IMU_LINK, prefixed, translation_m
from cosmic_core.units import NS_PER_S
from cosmic_emulator.models.neutron import STANDARD_GRAVITY_M_S2
from cosmic_emulator.poses import Pose

FloatArray = npt.NDArray[np.float64]

#: Samples kept: three give the second difference of the position.
HISTORY: Final = 3
UP: Final = np.array([0.0, 0.0, 1.0])


@dataclass(frozen=True, slots=True)
class ImuSample:
    """One reading, in the field order of ``sensor_msgs/Imu``."""

    stamp_ns: int
    frame_id: str
    orientation_xyzw: tuple[float, float, float, float]
    angular_velocity_rad_s: tuple[float, float, float]
    linear_acceleration_m_s2: tuple[float, float, float]


def _unit_quaternion(pose: Pose) -> FloatArray:
    q = np.array(pose.rotation_xyzw, dtype=np.float64)
    result: FloatArray = q / np.linalg.norm(q)
    return result


def _multiply(a: FloatArray, b: FloatArray) -> FloatArray:
    """Hamilton product of quaternions in (x, y, z, w) order."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array(
        [
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz,
        ]
    )


def _conjugate(q: FloatArray) -> FloatArray:
    return np.array([-q[0], -q[1], -q[2], q[3]])


def body_rate_rad_s(first: Pose, second: Pose, dt_s: float) -> FloatArray:
    """Angular velocity in the body frame that turns ``first`` into ``second`` in ``dt_s``."""
    delta = _multiply(_conjugate(_unit_quaternion(first)), _unit_quaternion(second))
    if delta[3] < 0.0:
        delta = -delta
    sine = float(np.linalg.norm(delta[:3]))
    if sine == 0.0:
        return np.zeros(3)
    angle = 2.0 * math.atan2(sine, float(delta[3]))
    result: FloatArray = delta[:3] / sine * (angle / dt_s)
    return result


# QUESTION(Q36): the emulator publishes an ideal IMU derived from the pose.
class ImuEmulator:
    """Readings of one pod's IMU from its poses on a time grid."""

    def __init__(self, capsule_id: str) -> None:
        """Create the IMU of a pod (``capsule_id`` gives the frame prefix)."""
        self.frame_id = prefixed(IMU_LINK, capsule_id)
        self._offset = np.array(translation_m(IMU_LINK, CAPSULE_FOOTPRINT))
        self._history: deque[tuple[int, Pose, FloatArray]] = deque(maxlen=HISTORY)

    def sample(self, stamp_ns: int, pose: Pose) -> ImuSample:
        """Return the reading at ``stamp_ns`` for the pod pose at that time.

        Raises:
            ValueError: if ``stamp_ns`` is not after the previous sample.
        """
        if self._history and stamp_ns <= self._history[-1][0]:
            raise ValueError(f"IMU samples must be in increasing time: {stamp_ns} ns after {self._history[-1][0]} ns")
        position = pose.apply(self._offset[np.newaxis, :])[0]
        self._history.append((stamp_ns, pose, position))
        rate = np.zeros(3)
        acceleration = np.zeros(3)
        if len(self._history) >= HISTORY - 1:
            (t1, pose1, _), (t2, pose2, _) = list(self._history)[-2:]
            rate = body_rate_rad_s(pose1, pose2, (t2 - t1) / NS_PER_S)
        if len(self._history) == HISTORY:
            (t0, _, p0), (t1, _, p1), (t2, _, p2) = self._history
            dt1, dt2 = (t1 - t0) / NS_PER_S, (t2 - t1) / NS_PER_S
            acceleration = 2.0 * ((p2 - p1) / dt2 - (p1 - p0) / dt1) / (dt1 + dt2)
        specific_force = pose.rotation_matrix().T @ (acceleration + STANDARD_GRAVITY_M_S2 * UP)
        q = _unit_quaternion(pose)
        return ImuSample(
            stamp_ns,
            self.frame_id,
            (float(q[0]), float(q[1]), float(q[2]), float(q[3])),
            (float(rate[0]), float(rate[1]), float(rate[2])),
            (float(specific_force[0]), float(specific_force[1]), float(specific_force[2])),
        )

    def reset(self) -> None:
        """Forget the history, e.g. after the simulation clock jumped back."""
        self._history.clear()
