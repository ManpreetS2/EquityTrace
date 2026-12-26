"""The date line: what was public on a day, drawn as HTML.

Pure text in, HTML out. No service, no session and no research figures: the screens pass in what
is stored. The looks (colours, sizes) are classes in ``theme.py``.
"""

from __future__ import annotations

import math
from base64 import b64encode
from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from equitytrace.demo.service import FilingRow
from equitytrace.ui.markup import esc, fmt_day

# More rows than this scroll inside their own box, with the date and the years always in view.
MANY_LANES = 14
_FORMS = {"10-K": "Annual report", "10-Q": "Quarterly report", "8-K": "Event report"}


@dataclass(frozen=True, slots=True)
class Mark:
    """One filing. ``used`` means that it backs a pick held after the chosen day."""

    at: datetime
    label: str
    public: bool
    used: bool = False


@dataclass(frozen=True, slots=True)
class Lane:
    name: str
    marks: tuple[Mark, ...]
    held: bool = False
    id: int = 0  # its place among the companies, the same on every day


@dataclass(frozen=True, slots=True)
class PickFiling:
    label: str
    when: str
    in_time: bool = True


@dataclass(frozen=True, slots=True)
class Pick:
    rank: int | None
    name: str
    ticker: str
    weight: str
    measure: str
    value: str
    how: str = ""
    filings: tuple[PickFiling, ...] = ()


@dataclass(frozen=True, slots=True)
class CurvePoint:
    """One saved valuation. Values are growth since the start: 0.0 is the starting value."""

    at: datetime
    strategy: float
    benchmark: float | None


def filing_label(filing: FilingRow) -> str:
    """``Annual report 2023`` for a 10-K; an unknown form keeps its own name."""
    form, _, amended = filing.form.partition("/")
    name = _FORMS.get(form, filing.form)
    if name != filing.form and form == "10-K" and filing.report_date:
        name = f"{name} {filing.report_date.year}"
    elif filing.report_date:
        name = f"{name}, period to {fmt_day(filing.report_date)}"
    return f"{name}, amended" if amended and form in _FORMS else name


def _share(at: datetime, start: datetime, end: datetime) -> float:
    return max(0.0, min(100.0, (at - start) / (end - start) * 100))


def _shift(share: float) -> float:
    """How far the date hangs to the left of its line: half its width, less or more at an edge."""
    return round(min(50.0, share * 3.3) if share < 50 else max(50.0, 100 - (100 - share) * 3.3), 1)


def _pointer(at: datetime, share: float) -> str:
    return (
        f'<div class="et-ptr" style="left:{share:.3f}%">'
        f'<b style="transform:translateX(-{_shift(share)}%)">{esc(fmt_day(at))}</b></div>'
    )


def _span(lanes: Sequence[Lane], days: Sequence[datetime]) -> tuple[datetime, datetime]:
    """Whole years around every filing and every day that can be chosen."""
    moments = [*(mark.at for lane in lanes for mark in lane.marks), *days]
    first, last = min(moments).year, max(moments).year
    return datetime(first, 1, 1, tzinfo=UTC), datetime(last + 1, 1, 1, tzinfo=UTC)


def date_line(lanes: Sequence[Lane], days: Sequence[datetime], index: int = 0) -> str:
    """One row per company, one mark per filing, and the chosen one of ``days`` as a line.

    The ``data-`` attributes let ``motion.py`` repaint the marks while the date is dragged:
    ``data-from`` is the first day on which the filing was public.
    """
    at = days[index]
    start, end = _span(lanes, days)
    rows = "".join(_lane(lane, start, end, days) for lane in lanes)
    first, last = start.year, end.year - 1
    step = math.ceil((last + 1 - first) / 6)
    years = "".join(
        f'<span style="left:{_share(datetime(y, 1, 1, tzinfo=UTC), start, end):.3f}%">{y}</span>'
        for y in range(first, last + 1, step)
    )
    many = len(lanes) > MANY_LANES
    box = ' tabindex="0" role="region" aria-label="Filings by company, scrolls"' if many else ""
    return (
        f'<div class="et-line{" et-many" if many else ""}" data-day="{index}"{box}>'
        f'<div class="et-over">{_pointer(at, _share(at, start, end))}</div>'
        f'<div role="list">{rows}</div><div class="et-years" aria-hidden="true">{years}</div></div>'
        + _key(lanes)
    )


def _lane(lane: Lane, start: datetime, end: datetime, days: Sequence[datetime]) -> str:
    marks = "".join(
        f'<i class="{"et-now" if m.public else "et-later"}{" et-used" if m.used else ""}" '
        f'data-from="{bisect_left(days, m.at)}" data-id="{lane.id}-{n}" '
        f'style="left:{_share(m.at, start, end):.3f}%" title="{esc(_mark_words(m))}"></i>'
        for n, m in enumerate(lane.marks)
    )
    words = "; ".join(_mark_words(m) for m in lane.marks) or "no filings"
    spoken = f"{lane.name}{', held' if lane.held else ''}: {words}"
    return (
        f'<div role="listitem" class="et-lane{" et-held" if lane.held else ""}" '
        f'data-lane="{lane.id}"><b title="{esc(lane.name)}">{esc(lane.name)}</b>'
        f'<div class="et-track" role="img" aria-label="{esc(spoken)}">{marks}</div>'
        f"<span>{'Held' if lane.held else ''}</span></div>"
    )


def line_days(
    lanes_by_day: Sequence[Sequence[Lane]], days: Sequence[datetime]
) -> list[dict[str, Any]]:
    """What the date line shows on every day, for repainting it in the browser."""
    start, end = _span(lanes_by_day[0], days)
    return [
        {
            "s": round(_share(at, start, end), 3),
            "shift": _shift(_share(at, start, end)),
            "flag": fmt_day(at),
            "held": [lane.id for lane in lanes if lane.held],
            "used": [
                f"{lane.id}-{n}" for lane in lanes for n, m in enumerate(lane.marks) if m.used
            ],
        }
        for lanes, at in zip(lanes_by_day, days, strict=True)
    ]


def _mark_words(mark: Mark) -> str:
    when = f"public {fmt_day(mark.at)}" if mark.public else f"came out later, {fmt_day(mark.at)}"
    return f"{mark.label}, {when}{', behind a pick' if mark.used else ''}"


def _key(lanes: Sequence[Lane]) -> str:
    marks = [mark for lane in lanes for mark in lane.marks]
    parts = ['<span><i class="et-now"></i>Public that day</span>']
    if any(not mark.public for mark in marks):
        parts.append('<span><i class="et-later"></i>Came out later, so not used</span>')
    if any(mark.used for mark in marks):
        parts.append('<span><i class="et-now et-used"></i>Behind a company it held</span>')
    return f'<div class="et-key">{"".join(parts)}</div>'


def filings_sentence(lanes: Sequence[Lane], at: datetime) -> tuple[str, str]:
    """The headline and the sentence after it: how many of the filings were public."""
    marks = [mark for lane in lanes for mark in lane.marks]
    total, public = len(marks), sum(mark.public for mark in marks)
    later, day = total - public, fmt_day(at)
    if not total:
        return f"On {day}, no filings are stored.", "There is nothing to place on the line."
    if total == 1:
        if public:
            return f"On {day}, the one filing here was public.", "Nothing came out later."
        return (
            f"On {day}, the one filing here was not public yet.",
            "It came later, so EquityTrace could not use it.",
        )
    if not later:
        return f"On {day}, all {total} of these filings were public.", "Nothing here came later."
    if not public:
        return (
            f"On {day}, none of these {total} filings were public yet.",
            "They all came later, so EquityTrace could not use them.",
        )
    was = "was" if public == 1 else "were"
    rest = (
        "The other one came later, so EquityTrace could not use it."
        if later == 1
        else f"The other {later} came later, so EquityTrace could not use them."
    )
    return f"On {day}, only {public} of these {total} filings {was} public.", rest


def pick_cards(picks: Sequence[Pick]) -> str:
    return f'<div class="et-picks">{"".join(_pick(pick) for pick in picks)}</div>'


def _pick(pick: Pick) -> str:
    filings = "".join(
        f'<li class="{"" if item.in_time else "et-leak"}"><i></i>{esc(item.label)}'
        f"<span>{esc(item.when)}</span></li>"
        for item in pick.filings
    )
    rank = "No rank" if pick.rank is None else f'<span class="et-sr">Rank </span>{pick.rank}'
    return (
        f'<article><header><em class="{"et-norank" if pick.rank is None else ""}">{rank}</em>'
        f"<div><h3>{esc(pick.name)}</h3><small>{esc(pick.ticker)}</small></div>"
        f'<strong><span class="et-sr">Weight </span>{esc(pick.weight)}</strong></header>'
        f"<p>{esc(pick.measure)} <b>{esc(pick.value)}</b></p>"
        + (f'<p class="et-how">{esc(pick.how)}</p>' if pick.how else "")
        + (f"<ul>{filings}</ul>" if filings else "")
        + "</article>"
    )


# ------------------------------------------------------------------ the result
def signed(value: float, digits: int = 1) -> str:
    """A signed percentage with a true minus sign. A value that rounds to zero has no sign."""
    text = f"{value:+.{digits}%}"
    return text[1:] if not float(text[1:-1]) else text.replace("-", "\N{MINUS SIGN}")


def so_far(points: Sequence[CurvePoint], at: datetime) -> CurvePoint | None:
    """The last saved valuation at or before ``at``."""
    known = [point for point in points if point.at <= at]
    return known[-1] if known else None


def figure_cells(point: CurvePoint) -> list[tuple[str, str, bool]]:
    """(text, name, is a loss) for the strategy, the benchmark and the gap between them."""
    cells = [(signed(point.strategy), "Strategy, after costs", point.strategy < 0)]
    if point.benchmark is not None:
        gap = f"{(point.strategy - point.benchmark) * 100:+.1f}".replace("-", "\N{MINUS SIGN}")
        gap = gap[1:] if not float(gap[1:]) else gap
        cells += [
            (signed(point.benchmark), "Benchmark", False),
            (f"{gap} pts", "Difference", False),
        ]
    return cells


def so_far_figures(point: CurvePoint, index: int = 0) -> str:
    return (
        f'<dl class="et-figures" data-day="{index}">'
        + "".join(
            f'<div class="{"et-bad" if bad else ""}"><dd>{esc(value)}</dd><dt>{esc(name)}</dt></div>'
            for value, name, bad in figure_cells(point)
        )
        + "</dl>"
    )


def _ticks(low: float, high: float) -> list[float]:
    """Round percentages that enclose the values, at most seven of them."""
    steps = [m * 10.0**e for e in range(-6, 9) for m in (1, 2, 5)]
    span = max(high - low, 1e-6)
    step = next((s for s in steps if span / s <= 4), span)
    first, last = math.floor(low / step), math.ceil(high / step)
    if first == last:
        last += 1
    return [i * step for i in range(first, last + 1)]


class ResultChart:
    """Strategy and benchmark: solid up to the chosen day and faint after it.

    Both lines are named where they cross that day.
    """

    def __init__(self, points: Sequence[CurvePoint]) -> None:
        if len(points) < 2:
            raise ValueError("A line needs two points.")
        self.points = points
        self.start, self.end = points[0].at, points[-1].at
        values = [p.strategy for p in points]
        values += [p.benchmark for p in points if p.benchmark is not None]
        self.ticks = _ticks(min([*values, 0.0]), max([*values, 0.0]))

    def _x(self, at: datetime) -> float:
        return _share(at, self.start, self.end)

    def _y(self, value: float) -> float:
        low, high = self.ticks[0], self.ticks[-1]
        return round((high - value) / (high - low) * 100, 2)

    def _path(self, name: str) -> str:
        """One line as a CSS picture. It is only a shape: the colour comes from the theme."""
        drawn: list[str] = []
        pen = "M"
        for point in self.points:
            value: float | None = getattr(point, name)
            if value is None:  # a gap stays a gap
                pen = "M"
                continue
            drawn.append(f"{pen}{self._x(point.at) * 10:.1f} {self._y(value) * 3:.1f}")
            pen = "L"
        width = 3.5 if name == "strategy" else 2.5
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 300" '
            f'preserveAspectRatio="none"><path d="{"".join(drawn)}" fill="none" stroke="#000" '
            f'stroke-width="{width}" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>'
            "</svg>"
        )
        return f"url(data:image/svg+xml;base64,{b64encode(svg.encode()).decode()})"

    def day(self, at: datetime) -> dict[str, Any]:
        """Where the cut and the two names stand on a day."""
        at = min(max(at, self.start), self.end)
        now = so_far(self.points, at) or self.points[0]
        share = self._x(at)
        names = [("et-strat", now.strategy)]
        if now.benchmark is not None:
            names.append(("et-bench", now.benchmark))
        top = max(value for _, value in names)
        above = next(css for css, value in names if value == top)
        side = " et-left" if share > 70 else ""
        return {
            "s": round(share, 3),
            "shift": _shift(share),
            "flag": fmt_day(at),
            "tags": [
                [
                    f"{css} {'et-above' if css == above else 'et-below'}{side}",
                    min(88.0, max(12.0, self._y(value))),
                ]
                for css, value in names
            ],
        }

    def readings(self) -> list[list[Any]]:
        """Every saved day as text for the pointer or the keyboard, with where it is drawn."""
        return [
            [
                round(self._x(p.at), 3),
                fmt_day(p.at),
                signed(p.strategy, 2),
                self._y(p.strategy),
                None if p.benchmark is None else signed(p.benchmark, 2),
                None if p.benchmark is None else self._y(p.benchmark),
            ]
            for p in self.points
        ]

    def html(self, at: datetime, index: int = 0) -> str:
        now = self.day(at)
        shapes = f"--et-one:{self._path('strategy')};--et-two:{self._path('benchmark')}"
        lines = '<i class="et-bench"></i><i class="et-strat"></i>'
        grid = "".join(
            f'<i class="et-grid{" et-zero" if abs(t) < 1e-12 else ""}" style="top:{self._y(t)}%"></i>'
            for t in self.ticks
        )
        # Enough decimals for one step: none from 1% up, one from 0.1% up, and so on.
        step = (self.ticks[1] - self.ticks[0]) * 100
        digits = max(0, min(6, -math.floor(math.log10(step) + 1e-9)))
        scale = "".join(
            f'<u style="top:{self._y(t)}%">{"Start" if abs(t) < 1e-12 else signed(t, digits)}</u>'
            for t in self.ticks
        )
        tags = "".join(
            f'<s class="{css}" style="left:{now["s"]}%;top:{top}%">'
            f"{'Strategy' if css.startswith('et-strat') else 'Benchmark'}</s>"
            for css, top in now["tags"]
        )
        point = so_far(self.points, at) or self.points[0]
        words = (
            f"Growth since the start, {fmt_day(self.start)} to {fmt_day(self.end)}. "
            f"On {now['flag']}: strategy {signed(point.strategy)}"
            + ("" if point.benchmark is None else f", benchmark {signed(point.benchmark)}")
        )
        years = "".join(
            f'<span style="left:{share:.3f}%">{year}</span>'
            for year in range(self.start.year + 1, self.end.year + 1)
            if 15 < (share := self._x(datetime(year, 1, 1, tzinfo=UTC))) < 85
        )
        cut = f"clip-path:inset(-5% {100 - now['s']:.3f}% -5% 0)"
        return (
            f'<div class="et-chart" data-day="{index}">'
            f'<div class="et-plot" role="img" aria-label="{esc(words)}" style="{shapes}">{grid}'
            f'<div class="et-faint">{lines}</div><div class="et-solid" style="{cut}">{lines}</div>'
            f"{scale}{tags}{_pointer(max(self.start, min(at, self.end)), now['s'])}"
            f'</div><div class="et-dates" aria-hidden="true">'
            f'<span class="et-first">{fmt_day(self.start)}</span>{years}'
            f'<span class="et-last">{fmt_day(self.end)}</span></div></div>'
        )


def curve_points(rows: Sequence[dict[str, Any]], initial_nav: float) -> list[CurvePoint]:
    """Saved NAVs as growth since the starting value. Nothing is estimated or filled in."""
    return [
        CurvePoint(
            row["valuation_at"],
            row["Portfolio NAV"] / initial_nav - 1.0,
            None if row["Benchmark NAV"] is None else row["Benchmark NAV"] / initial_nav - 1.0,
        )
        for row in rows
    ]
