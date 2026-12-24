"""Minimal static SVG charts for the validation report (no plotting dependency).

Light theme of the report: white surface, text in the text inks, categorical slots in fixed order
(slot 1 blue, slot 2 orange, slot 3 aqua; validated together for any pair). Model curves are 2 px lines,
reference data are 8 px markers with error bars, the grid is recessive. Numbers are written with four
significant digits so that the files do not change with the last bits of a platform's arithmetic.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final
from xml.sax.saxutils import escape

WIDTH: Final = 640
HEIGHT: Final = 400
MARGIN_LEFT: Final = 72
MARGIN_RIGHT: Final = 16
TITLE_BAND: Final = 36
LEGEND_ROW: Final = 18
MARGIN_BOTTOM: Final = 52
SURFACE: Final = "#ffffff"
TEXT_PRIMARY: Final = "#191919"
TEXT_SECONDARY: Final = "#666666"
GRID: Final = "#e6e6e6"
#: Categorical slots in fixed order (never cycled; at most three series per chart).
SLOTS: Final = ("#257de0", "#f47230", "#00b894")
MARKER_RADIUS: Final = 4.0
LINE_WIDTH: Final = 2.0
FONT: Final = "font-family='system-ui, sans-serif'"
TICKS_LINEAR: Final = 5


@dataclass(frozen=True)
class Series:
    """One series: a line (model) or markers with optional symmetric error bars (reference)."""

    name: str
    x: Sequence[float]
    y: Sequence[float]
    y_err: Sequence[float] | None = None
    markers: bool = False


@dataclass(frozen=True)
class Band:
    """A horizontal tolerance band (drawn behind the series)."""

    low: float
    high: float
    label: str


SUPERSCRIPT: Final = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")
#: Decades labelled as plain numbers on a log axis; others as 10ⁿ.
PLAIN_DECADES: Final = range(-2, 4)


def _fmt(value: float) -> str:
    return f"{value:.4g}"


def _tick_label(value: float, log: bool) -> str:
    if not log:
        return _fmt(value)
    exponent = round(math.log10(value))
    return _fmt(value) if exponent in PLAIN_DECADES else "10" + str(exponent).translate(SUPERSCRIPT)


class _Axis:
    def __init__(self, low: float, high: float, log: bool, start: float, end: float) -> None:
        self.log = log
        if log:
            low, high = math.log10(low), math.log10(high)
        if high <= low:
            high = low + 1.0
        self.low, self.high, self.start, self.end = low, high, start, end

    def __call__(self, value: float) -> float:
        v = math.log10(value) if self.log else value
        return self.start + (v - self.low) / (self.high - self.low) * (self.end - self.start)

    def ticks(self) -> list[float]:
        if self.log:
            return [10.0**k for k in range(math.ceil(self.low - 1e-9), math.floor(self.high + 1e-9) + 1)]
        raw = (self.high - self.low) / TICKS_LINEAR
        magnitude = 10.0 ** math.floor(math.log10(raw))
        step = min((m * magnitude for m in (1.0, 2.0, 2.5, 5.0, 10.0) if m * magnitude >= raw), default=raw)
        first = math.ceil(self.low / step - 1e-9) * step
        return [first + k * step for k in range(int((self.high - first) / step + 1e-9) + 1)]


def _range(values: Sequence[float], log: bool, pad: float) -> tuple[float, float]:
    finite = [v for v in values if math.isfinite(v) and (v > 0.0 or not log)]
    low, high = min(finite), max(finite)
    if log:
        return low / (1.0 + pad), high * (1.0 + pad)
    span = (high - low) or abs(high) or 1.0
    return low - pad * span, high + pad * span


def _grid(out: list[str], x_axis: _Axis, y_axis: _Axis, plot_top: float, plot_bottom: float) -> None:
    right = WIDTH - MARGIN_RIGHT
    for tick in x_axis.ticks():
        x = x_axis(tick)
        if MARGIN_LEFT - 0.5 <= x <= right + 0.5:
            out.append(f"<line x1='{_fmt(x)}' y1='{plot_top}' x2='{_fmt(x)}' y2='{plot_bottom}' stroke='{GRID}'/>")
            out.append(
                f"<text x='{_fmt(x)}' y='{plot_bottom + 18}' {FONT} font-size='12' fill='{TEXT_SECONDARY}' "
                f"text-anchor='middle'>{_tick_label(tick, x_axis.log)}</text>"
            )
    for tick in y_axis.ticks():
        y = y_axis(tick)
        if plot_top - 0.5 <= y <= plot_bottom + 0.5:
            out.append(f"<line x1='{MARGIN_LEFT}' y1='{_fmt(y)}' x2='{right}' y2='{_fmt(y)}' stroke='{GRID}'/>")
            out.append(
                f"<text x='{MARGIN_LEFT - 6}' y='{_fmt(y + 4)}' {FONT} font-size='12' fill='{TEXT_SECONDARY}' "
                f"text-anchor='end'>{_tick_label(tick, y_axis.log)}</text>"
            )


def _guides(out: list[str], y_axis: _Axis, band: Band | None, reference_line: float | None) -> None:
    right = WIDTH - MARGIN_RIGHT
    if band is not None:
        top, bottom = y_axis(band.high), y_axis(band.low)
        out.append(
            f"<rect x='{MARGIN_LEFT}' y='{_fmt(top)}' width='{right - MARGIN_LEFT}' "
            f"height='{_fmt(bottom - top)}' fill='#efefef'/>"
        )
        out.append(
            f"<text x='{right - 4}' y='{_fmt(top + 14)}' {FONT} font-size='11' fill='{TEXT_SECONDARY}' "
            f"text-anchor='end'>{escape(band.label)}</text>"
        )
    if reference_line is not None:
        y = y_axis(reference_line)
        out.append(
            f"<line x1='{MARGIN_LEFT}' y1='{_fmt(y)}' x2='{right}' y2='{_fmt(y)}' "
            f"stroke='{TEXT_SECONDARY}' stroke-dasharray='4 3'/>"
        )


def _marks(out: list[str], series: Sequence[Series], x_axis: _Axis, y_axis: _Axis) -> None:
    # Slot 1 (the model) is drawn last, on top of the curves it is compared with.
    for slot, s in reversed(list(enumerate(series))):
        color = SLOTS[slot]
        points = [(x_axis(x), y_axis(y)) for x, y in zip(s.x, s.y, strict=True)]
        if not s.markers:
            path_data = " ".join(f"{'M' if k == 0 else 'L'}{_fmt(px)},{_fmt(py)}" for k, (px, py) in enumerate(points))
            out.append(
                f"<path d='{path_data}' fill='none' stroke='{color}' stroke-width='{LINE_WIDTH}' "
                "stroke-linejoin='round'/>"
            )
            continue
        for (px, _), y, e in zip(points, s.y, s.y_err or [0.0] * len(points), strict=True):
            if e > 0.0:
                low = y - e if not y_axis.log or y - e > 0.0 else y / 10.0
                out.append(
                    f"<line x1='{_fmt(px)}' y1='{_fmt(y_axis(low))}' x2='{_fmt(px)}' y2='{_fmt(y_axis(y + e))}' "
                    f"stroke='{color}' stroke-width='1.5'/>"
                )
        out.extend(
            f"<circle cx='{_fmt(px)}' cy='{_fmt(py)}' r='{MARKER_RADIUS}' fill='{color}' "
            f"stroke='{SURFACE}' stroke-width='2'/>"
            for px, py in points
        )


def _legend(out: list[str], series: Sequence[Series]) -> None:
    x0 = MARGIN_LEFT
    for slot, s in enumerate(series):
        y = TITLE_BAND + 10 + LEGEND_ROW * slot
        color = SLOTS[slot]
        if s.markers:
            out.append(f"<circle cx='{x0 + 8}' cy='{y - 4}' r='{MARKER_RADIUS}' fill='{color}'/>")
        else:
            out.append(
                f"<line x1='{x0}' y1='{y - 4}' x2='{x0 + 16}' y2='{y - 4}' stroke='{color}' "
                f"stroke-width='{LINE_WIDTH}'/>"
            )
        out.append(f"<text x='{x0 + 22}' y='{y}' {FONT} font-size='12' fill='{TEXT_PRIMARY}'>{escape(s.name)}</text>")


def chart(
    path: Path,
    *,
    title: str,
    x_label: str,
    y_label: str,
    series: Sequence[Series],
    log_x: bool = False,
    log_y: bool = False,
    band: Band | None = None,
    reference_line: float | None = None,
) -> None:
    """Write one chart to ``path``; a legend is drawn above the plot when there are two or three series."""
    if len(series) > len(SLOTS):
        raise ValueError(f"at most {len(SLOTS)} series per chart")
    xs = [x for s in series for x in s.x]
    ys = [y for s in series for y in s.y]
    for s in series:
        if s.y_err is not None:
            ys += [y + sign * e for y, e in zip(s.y, s.y_err, strict=True) for sign in (-1.0, 1.0)]
    ys += [band.low, band.high] if band is not None else []
    ys += [reference_line] if reference_line is not None else []
    legend_rows = len(series) if len(series) > 1 else 0
    plot_top = TITLE_BAND + LEGEND_ROW * legend_rows + 8
    height = HEIGHT + LEGEND_ROW * legend_rows
    plot_bottom = height - MARGIN_BOTTOM
    x_axis = _Axis(*_range(xs, log_x, 0.05), log_x, MARGIN_LEFT, WIDTH - MARGIN_RIGHT)
    y_axis = _Axis(*_range(ys, log_y, 0.08), log_y, plot_bottom, plot_top)
    y_mid = (plot_top + plot_bottom) / 2
    out = [
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{WIDTH}' height='{height}' viewBox='0 0 {WIDTH} {height}' "
        f"role='img' aria-label='{escape(title)}'>",
        f"<rect width='{WIDTH}' height='{height}' fill='{SURFACE}'/>",
        f"<text x='{MARGIN_LEFT}' y='22' {FONT} font-size='15' fill='{TEXT_PRIMARY}'>{escape(title)}</text>",
        f"<text x='{(MARGIN_LEFT + WIDTH - MARGIN_RIGHT) / 2:.1f}' y='{height - 12}' {FONT} font-size='13' "
        f"fill='{TEXT_PRIMARY}' text-anchor='middle'>{escape(x_label)}</text>",
        f"<text x='16' y='{y_mid:.1f}' {FONT} font-size='13' fill='{TEXT_PRIMARY}' text-anchor='middle' "
        f"transform='rotate(-90 16 {y_mid:.1f})'>{escape(y_label)}</text>",
    ]
    _grid(out, x_axis, y_axis, plot_top, plot_bottom)
    _guides(out, y_axis, band, reference_line)
    _marks(out, series, x_axis, y_axis)
    if legend_rows:
        _legend(out, series)
    out.append("</svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
