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
from functools import cached_property
from itertools import pairwise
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


def date_line(
    lanes: Sequence[Lane], days: Sequence[datetime], index: int = 0, view: str = ""
) -> str:
    """One row per company, one mark per filing, and the chosen one of ``days`` as a line.

    The ``data-`` attributes let ``motion.py`` repaint the marks while the date is dragged:
    ``data-from`` is the first day on which the filing was public, and ``data-view`` the run and
    screen that the line belongs to.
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
    box = 'class="et-scroll" tabindex="0" role="region" aria-label="Filings by company, scrolls"'
    rows = f'<div role="list">{rows}</div>'
    if many:
        rows = f"<div {box}>{rows}</div>"
    return (
        f'<div class="et-line{" et-many" if many else ""}" data-view="{esc(view)}" '
        f'data-day="{index}">'
        f'<div class="et-over">{_pointer(at, _share(at, start, end))}</div>'
        f'{rows}<div class="et-years" aria-hidden="true">{years}</div></div>' + _key(lanes)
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


def filings_sentence(lanes: Sequence[Lane], at: datetime, whose: str = "") -> tuple[str, str]:
    """The headline and the sentence after it: how many of the filings were public.

    ``whose`` names the company when the line shows a single one.
    """
    marks = [mark for lane in lanes for mark in lane.marks]
    total, public = len(marks), sum(mark.public for mark in marks)
    later, day = total - public, fmt_day(at)
    by = f" from {whose}" if whose else ""
    if not total:
        return f"On {day}, no filings{by} are stored.", "There is nothing to place on the line."
    if total == 1:
        if public:
            return f"On {day}, the one filing{by} was public.", "Nothing came out later."
        return (
            f"On {day}, the one filing{by} was not public yet.",
            "It came out later, so EquityTrace could not use it.",
        )
    these = f"the {total} filings{by}" if whose else f"these {total} filings"
    if not later:
        both = f"all {total} filings{by}" if whose else f"all {total} of these filings"
        return f"On {day}, {both} were public.", "Nothing here came later."
    if not public:
        return (
            f"On {day}, none of {these} were public yet.",
            "They all came later, so EquityTrace could not use them.",
        )
    was = "was" if public == 1 else "were"
    rest = (
        "The other one came later, so EquityTrace could not use it."
        if later == 1
        else f"The other {later} came later, so EquityTrace could not use them."
    )
    return f"On {day}, only {public} of {these} {was} public.", rest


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


def so_far_figures(point: CurvePoint, index: int = 0, view: str = "") -> str:
    return (
        f'<dl class="et-figures" data-view="{esc(view)}" data-day="{index}">'
        + "".join(
            f'<div class="{"et-bad" if bad else ""}"><dd>{esc(value)}</dd>'
            f"<dt>{esc(name)}</dt></div>"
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


def _distances(rows: Sequence[bool]) -> list[int]:
    """How far each row is from the nearest marked one."""
    far = len(rows)
    out = [0 if row else far for row in rows]
    for i in range(1, far):
        out[i] = min(out[i], out[i - 1] + 1)
    for i in range(far - 2, -1, -1):
        out[i] = min(out[i], out[i + 1] + 1)
    return out


# The room a name takes beside the day, in percent of the chart: across (on a chart of 540px or
# more, and on a phone's) and down.
WIDE_NAME, NARROW_NAME, NAME_HEIGHT = 19.0, 38.0, 8
_SIDE = {False: "12px", True: "calc(-100% - 12px)"}
_NAMES = (("et-strat", "Strategy"), ("et-bench", "Benchmark"))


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
        wide = self._places(share, [value for _, value in names], WIDE_NAME)
        narrow = self._places(share, [value for _, value in names], NARROW_NAME)
        return {
            "s": round(share, 3),
            "shift": _shift(share),
            "flag": fmt_day(at),
            "tags": [
                {"--y": f"{y}%", "--x": _SIDE[left], "--ny": f"{ny}%", "--nx": _SIDE[nleft]}
                for (y, left), (ny, nleft) in zip(wide, narrow, strict=True)
            ],
        }

    @cached_property
    def _rows(self) -> list[tuple[int, float, float, int, int]]:
        """Each piece of a line: which line, from, to, the highest and the lowest row it touches."""
        pieces = []
        for line, name in enumerate(("strategy", "benchmark")):
            for a, b in pairwise(self.points):
                one, two = getattr(a, name), getattr(b, name)
                if one is not None and two is not None:
                    top, low = sorted((self._y(one), self._y(two)))
                    pieces.append((line, self._x(a.at), self._x(b.at), int(top), int(low) + 1))
        return pieces

    def _places(
        self, share: float, values: Sequence[float], width: float
    ) -> list[tuple[int, bool]]:
        """The place of each name beside the day: (centre in percent, left of the day?).

        A name stands as near to its own line as it can, never on the other line or the other name.
        It has to be nearer to its own line than to the other one, on the day and all along the
        name. Where no such place is free it stands on its own line rather than mislead.
        """
        half = NAME_HEIGHT // 2 + 1
        own = [self._y(value) for value in values]
        # For each side of the day that has room: how far every row is from either line.
        gaps: dict[bool, list[list[int]]] = {}
        for left in (False, True):
            start, stop = (share - width, share) if left else (share, share + width)
            if start < 0 or stop > 100:
                continue
            drawn = [[False] * 102 for _ in range(2)]
            for line, a, b, top, low in self._rows:
                if b >= start and a <= stop:
                    for row in range(max(0, top), min(101, low) + 1):
                        drawn[line][row] = True
            gaps[left] = [_distances(rows) for rows in drawn]
        spots = [(y, left) for left in gaps for y in range(half, 101 - half)]

        def cost(n: int, spot: tuple[int, bool]) -> float:
            y, left = spot
            mine, other = gaps[left][n][y], gaps[left][1 - n][y]
            wrong = int(other < mine)
            if len(own) > 1:
                wrong += abs(y - own[1 - n]) < abs(y - own[n])
            # Right of the day is the usual side.
            price = abs(y - own[n]) + 3 * left + 300 * wrong
            return price + 100 * (mine <= half) + 2000 * (other <= half)

        ranked = [sorted((cost(n, spot), spot) for spot in spots) for n in range(len(own))]
        if len(own) == 1:
            return [ranked[0][0][1]]
        first_above = own[0] <= own[1]
        best, pair = math.inf, (ranked[0][0][1], ranked[1][0][1])
        for price, one in ranked[0]:
            if price + ranked[1][0][0] >= best:
                break
            for other_price, two in ranked[1]:
                if price + other_price >= best:
                    break
                apart = abs(one[0] - two[0]) >= NAME_HEIGHT or one[1] != two[1]
                ordered = one[1] != two[1] or (one[0] < two[0]) == first_above
                if apart and ordered:
                    best, pair = price + other_price, (one, two)
        return list(pair)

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

    def html(self, at: datetime, index: int = 0, view: str = "") -> str:
        now = self.day(at)
        shapes = f"--et-one:{self._path('strategy')};--et-two:{self._path('benchmark')}"
        lines = '<i class="et-bench"></i><i class="et-strat"></i>'
        grid = "".join(
            f'<i class="et-grid{" et-zero" if abs(t) < 1e-12 else ""}" '
            f'style="top:{self._y(t)}%"></i>'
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
            f'<s class="{css}" style="left:{now["s"]}%;'
            f'{";".join(f"{name}:{value}" for name, value in place.items())}">{text}</s>'
            for (css, text), place in zip(_NAMES, now["tags"], strict=False)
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
            f'<div class="et-chart" data-view="{esc(view)}" data-day="{index}">'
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
