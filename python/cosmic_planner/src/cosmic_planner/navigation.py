"""Collision-free carrier paths around the site's obstacles: a demo stand-in for the robot's navigation stack.

The robot team's navigation stack (QUESTIONS.md Q39) plans the real paths. The story demo (T14) still needs
the carrier to drive around columns and abutments instead of through them, so this module gives it a
simple, deterministic planner:

1. the obstacles of the site (:class:`~cosmic_planner.coverage.Site`) are inflated by the carrier radius
   plus a clearance and become blocked cells of an occupancy grid;
2. a straight line is taken when it crosses no blocked cell;
3. otherwise A* (Hart, Nilsson and Raphael 1968) searches the 8-connected grid inside a window around the
   two end points, with the Euclidean distance as the admissible heuristic;
4. the grid path is shortened by dropping every waypoint that the straight line between its neighbours
   makes unnecessary (line-of-sight smoothing).

Not a model of the real robot: no dynamics, no unknown obstacles, no localisation error.
"""

from __future__ import annotations

import heapq
import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_planner.coverage import Box
from cosmic_planner.route import Point

BoolArray = npt.NDArray[np.bool_]

#: Grid resolution of the occupancy grid.
GRID_RESOLUTION_M: Final = 0.25
#: Extra margin of the A* search window around the two end points.
SEARCH_MARGIN_M: Final = 25.0
#: Samples per grid cell along a line when checking it for blocked cells.
LINE_SAMPLES_PER_CELL: Final = 2
NEIGHBOURS: Final = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))


class NavigationError(ValueError):
    """No collision-free path exists."""


@dataclass(frozen=True)
class Navigator:
    """Occupancy grid of the site, blocked where the carrier's centre may not go."""

    origin_m: Point
    resolution_m: float
    blocked: BoolArray
    """``blocked[ix, iy]`` is the cell with centre ``origin + (ix + ½, iy + ½)·resolution``."""

    @classmethod
    def from_obstacles(
        cls,
        obstacles: Sequence[Box],
        low_m: Point,
        high_m: Point,
        *,
        inflation_m: float,
        resolution_m: float = GRID_RESOLUTION_M,
    ) -> Navigator:
        """Grid over ``low_m``…``high_m`` with every obstacle inflated by ``inflation_m``."""
        nx = math.ceil((high_m[0] - low_m[0]) / resolution_m)
        ny = math.ceil((high_m[1] - low_m[1]) / resolution_m)
        xs = low_m[0] + (np.arange(nx) + 0.5) * resolution_m
        ys = low_m[1] + (np.arange(ny) + 0.5) * resolution_m
        x, y = np.meshgrid(xs, ys, indexing="ij")
        blocked = np.zeros((nx, ny), dtype=np.bool_)
        for box in obstacles:
            dx = np.maximum(np.maximum(box.low_m[0] - x, x - box.high_m[0]), 0.0)
            dy = np.maximum(np.maximum(box.low_m[1] - y, y - box.high_m[1]), 0.0)
            blocked |= np.hypot(dx, dy) < inflation_m
        return cls(low_m, resolution_m, blocked)

    def cell(self, point_m: Point) -> tuple[int, int]:
        """Grid cell of a point (may lie outside the grid)."""
        return (
            math.floor((point_m[0] - self.origin_m[0]) / self.resolution_m),
            math.floor((point_m[1] - self.origin_m[1]) / self.resolution_m),
        )

    def centre(self, cell: tuple[int, int]) -> Point:
        """Centre of a grid cell."""
        return (
            self.origin_m[0] + (cell[0] + 0.5) * self.resolution_m,
            self.origin_m[1] + (cell[1] + 0.5) * self.resolution_m,
        )

    def is_free(self, point_m: Point) -> bool:
        """Whether the carrier's centre may stand at the point (outside the grid is not free)."""
        ix, iy = self.cell(point_m)
        nx, ny = self.blocked.shape
        return 0 <= ix < nx and 0 <= iy < ny and not bool(self.blocked[ix, iy])

    def line_is_free(self, a_m: Point, b_m: Point) -> bool:
        """Whether the straight line from a to b crosses only free cells."""
        length = math.hypot(b_m[0] - a_m[0], b_m[1] - a_m[1])
        samples = max(2, math.ceil(length / self.resolution_m * LINE_SAMPLES_PER_CELL) + 1)
        for k in range(samples):
            t = k / (samples - 1)
            if not self.is_free((a_m[0] + t * (b_m[0] - a_m[0]), a_m[1] + t * (b_m[1] - a_m[1]))):
                return False
        return True

    def path(self, start_m: Point, goal_m: Point) -> tuple[Point, ...]:
        """Collision-free polyline from start to goal, both included.

        Raises:
            NavigationError: if an end point is blocked or no path exists inside the search window.
        """
        for name, point in (("start", start_m), ("goal", goal_m)):
            if not self.is_free(point):
                raise NavigationError(f"{name} ({point[0]:.2f}, {point[1]:.2f}) m is blocked or off the grid")
        if self.line_is_free(start_m, goal_m):
            return (start_m, goal_m)
        cells = self._search(self.cell(start_m), self.cell(goal_m))
        return self._smooth([start_m, *(self.centre(c) for c in cells[1:-1]), goal_m])

    def _search(self, start: tuple[int, int], goal: tuple[int, int]) -> list[tuple[int, int]]:
        margin = math.ceil(SEARCH_MARGIN_M / self.resolution_m)
        nx, ny = self.blocked.shape
        lo = (max(0, min(start[0], goal[0]) - margin), max(0, min(start[1], goal[1]) - margin))
        hi = (min(nx - 1, max(start[0], goal[0]) + margin), min(ny - 1, max(start[1], goal[1]) + margin))
        best: dict[tuple[int, int], float] = {start: 0.0}
        parent: dict[tuple[int, int], tuple[int, int]] = {}
        frontier: list[tuple[float, int, tuple[int, int]]] = [(0.0, 0, start)]
        counter = 0
        while frontier:
            _, _, here = heapq.heappop(frontier)
            if here == goal:
                route = [here]
                while route[-1] in parent:
                    route.append(parent[route[-1]])
                return route[::-1]
            for dx, dy in NEIGHBOURS:
                there = (here[0] + dx, here[1] + dy)
                if not (lo[0] <= there[0] <= hi[0] and lo[1] <= there[1] <= hi[1]) or self.blocked[there]:
                    continue
                cost = best[here] + math.hypot(dx, dy)
                if cost < best.get(there, math.inf):
                    best[there] = cost
                    parent[there] = here
                    counter += 1
                    heuristic = math.hypot(goal[0] - there[0], goal[1] - there[1])
                    heapq.heappush(frontier, (cost + heuristic, counter, there))
        raise NavigationError(f"no path from cell {start} to cell {goal} inside the search window")

    def _smooth(self, points: list[Point]) -> tuple[Point, ...]:
        kept = [points[0]]
        index = 0
        while index < len(points) - 1:
            furthest = index + 1
            for candidate in range(len(points) - 1, index, -1):
                if self.line_is_free(points[index], points[candidate]):
                    furthest = candidate
                    break
            kept.append(points[furthest])
            index = furthest
        return tuple(kept)


def path_length_m(path: Sequence[Point]) -> float:
    """Length of a polyline."""
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in itertools.pairwise(path))
