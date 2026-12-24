"""Plot of a plan as SVG: structure, obstacles, target cells, positions, fields of view and routes (T08 deliverable 6).

Plain SVG text without a plotting library. ``map`` +Y points up in the picture.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Final
from xml.sax.saxutils import escape

import numpy as np

from cosmic_planner.coverage import Coverage, Site
from cosmic_planner.schedule import Campaign

PIXELS_PER_M: Final = 40.0
MARGIN_M: Final = 1.0
#: Colours of the rounds, repeated (Okabe and Ito 2008 colour-blind-safe palette).
ROUND_COLOURS: Final = ("#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#F0E442", "#000000")
POSITION_RADIUS_PX: Final = 6.0
CELL_RADIUS_PX: Final = 1.5


def plan_svg(site: Site, coverage: Coverage, campaign: Campaign, *, title: str) -> str:
    """Return the SVG document."""
    points = [coverage.positions_m, coverage.cells_m, np.array([campaign.depot_m])]
    boxes = [(b.low_m[:2], b.high_m[:2]) for b in (*site.structures, *site.obstacles)]
    xs = np.concatenate([p[:, 0] for p in points] + [np.array([lo[0], hi[0]]) for lo, hi in boxes])
    ys = np.concatenate([p[:, 1] for p in points] + [np.array([lo[1], hi[1]]) for lo, hi in boxes])
    x0, x1 = float(xs.min()) - MARGIN_M, float(xs.max()) + MARGIN_M
    y0, y1 = float(ys.min()) - MARGIN_M, float(ys.max()) + MARGIN_M
    width, height = (x1 - x0) * PIXELS_PER_M, (y1 - y0) * PIXELS_PER_M

    def px(x: float, y: float) -> tuple[float, float]:
        return (x - x0) * PIXELS_PER_M, (y1 - y) * PIXELS_PER_M

    def rect(low: Sequence[float], high: Sequence[float], style: str) -> str:
        left, top = px(low[0], high[1])
        return (
            f'<rect x="{left:.1f}" y="{top:.1f}" width="{(high[0] - low[0]) * PIXELS_PER_M:.1f}" '
            f'height="{(high[1] - low[1]) * PIXELS_PER_M:.1f}" {style}/>'
        )

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
        f'viewBox="0 0 {width:.1f} {height:.1f}">',
        f"<title>{escape(title)}</title>",
        '<rect width="100%" height="100%" fill="white"/>',
    ]
    parts += [rect(b.low_m, b.high_m, 'fill="#dddddd" stroke="#666666"') for b in site.structures]
    parts += [rect(b.low_m, b.high_m, 'fill="#444444"') for b in site.obstacles]
    for x, y in coverage.positions_m:
        cx, cy = px(float(x), float(y))
        parts.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{coverage.radius_m * PIXELS_PER_M:.1f}" '
            'fill="#0072B2" fill-opacity="0.05" stroke="#0072B2" stroke-opacity="0.3"/>'
        )
    for x, y in coverage.cells_m:
        cx, cy = px(float(x), float(y))
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{CELL_RADIUS_PX}" fill="#999999"/>')
    here = campaign.depot_m
    for index, route in enumerate(campaign.routes):
        colour = ROUND_COLOURS[index % len(ROUND_COLOURS)]
        path = [px(*here), *(px(*action.at_m) for action in route.actions)]
        coordinates = " ".join(f"{x:.1f},{y:.1f}" for x, y in path)
        parts.append(f'<polyline points="{coordinates}" fill="none" stroke="{colour}" stroke-width="2"/>')
        here = route.end_m
    for a in campaign.assignments:
        x, y = campaign.positions_m[a.position]
        cx, cy = px(float(x), float(y))
        colour = ROUND_COLOURS[a.round % len(ROUND_COLOURS)]
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{POSITION_RADIUS_PX}" fill="{colour}"/>')
        parts.append(f'<text x="{cx + 8:.1f}" y="{cy - 8:.1f}" font-size="11">r{a.round} c{a.capsule + 1:02d}</text>')
    dx, dy = px(*campaign.depot_m)
    parts.append(f'<rect x="{dx - 6:.1f}" y="{dy - 6:.1f}" width="12" height="12" fill="black"/>')
    parts.append(f'<text x="{dx + 8:.1f}" y="{dy + 4:.1f}" font-size="11">depot</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def write_svg(path: Path, document: str) -> None:
    """Write the SVG text."""
    path.write_text(document, encoding="utf-8")
