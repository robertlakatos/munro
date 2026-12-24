"""Deterministic work times on a fixed simulation-time grid (used by the ROS 2 node, T07).

The node receives ``/clock`` messages at whatever times the simulator publishes them. Emulator steps and
IMU samples must not depend on that cadence, or two runs with the same seed would differ (spec section 3,
CLAUDE.md rule 4). Each stream therefore runs on the grid ``k · period`` of absolute simulation time: a
clock message at ``now`` makes every grid time up to ``now`` that has not been handed out yet due, in
time order. The first grid time is the first one at or after the first clock message.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

#: Error text for a period that is not a positive number of nanoseconds.
PERIOD_ERROR: Final = "periods must be positive integers of nanoseconds"


class Schedule:
    """Due times of several named streams, each on its own grid."""

    def __init__(self, periods_ns: Mapping[str, int]) -> None:
        """Create the schedule; the order of ``periods_ns`` breaks ties between streams at equal times.

        Raises:
            ValueError: if a period is not positive or there is no stream.
        """
        if not periods_ns or any(period <= 0 for period in periods_ns.values()):
            raise ValueError(PERIOD_ERROR)
        self.periods_ns = dict(periods_ns)
        self._order = {name: index for index, name in enumerate(self.periods_ns)}
        self._next_ns: dict[str, int] | None = None

    def due(self, now_ns: int) -> list[tuple[int, str]]:
        """Return the (time, stream) pairs that became due up to ``now_ns``, sorted by time then stream."""
        if self._next_ns is None:
            self._next_ns = {name: -(-now_ns // period) * period for name, period in self.periods_ns.items()}
        result: list[tuple[int, str]] = []
        for name, period in self.periods_ns.items():
            time_ns = self._next_ns[name]
            while time_ns <= now_ns:
                result.append((time_ns, name))
                time_ns += period
            self._next_ns[name] = time_ns
        result.sort(key=lambda entry: (entry[0], self._order[entry[1]]))
        return result

    def reset(self) -> None:
        """Forget the grid position, e.g. after the simulation clock jumped back."""
        self._next_ns = None
