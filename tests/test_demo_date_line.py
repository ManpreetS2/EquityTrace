"""The date line: true words, escaped names, readable labels, and both ways to choose a day."""

from __future__ import annotations

import json
import re
import shutil
import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from equitytrace.demo.service import DemoService
from equitytrace.portfolio.models import BacktestResult
from equitytrace.ui import motion
from equitytrace.ui.dateline import (
    MANY_LANES,
    NAME_HEIGHT,
    NARROW_NAME,
    WIDE_NAME,
    CurvePoint,
    Lane,
    Mark,
    Pick,
    PickFiling,
    ResultChart,
    date_line,
    figure_cells,
    filings_sentence,
    line_days,
    pick_cards,
    signed,
    so_far,
    so_far_figures,
)
from equitytrace.ui.theme import MOTION

APP = str(Path(__file__).resolve().parents[1] / "src" / "equitytrace" / "ui" / "app.py")
HOSTILE = "\"><img src=x onerror=alert(1)><script>alert(1)</script>' & Co"
FEB = datetime(2024, 2, 29, 21, 15, tzinfo=UTC)


class _Tags(HTMLParser):
    """The tags and the words a browser would see."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.words = ""
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data: str) -> None:
        self.words += data


def _lane(name: str, *when: datetime, at: datetime = FEB, held: bool = False, id: int = 0) -> Lane:
    marks = tuple(Mark(day, "Annual report 2023", day <= at, held and day <= at) for day in when)
    return Lane(name, marks, held, id)


# --------------------------------------------------------------------- the words
@pytest.mark.parametrize(
    ("days_later", "title", "rest"),
    [
        ([], "On 29 Feb 2024, no filings are stored.", "nothing to place"),
        ([-1], "On 29 Feb 2024, the one filing was public.", "Nothing came out later."),
        ([1], "On 29 Feb 2024, the one filing was not public yet.", "could not use it"),
        ([-2, 0], "On 29 Feb 2024, all 2 of these filings were public.", "Nothing"),
        ([1, 2], "On 29 Feb 2024, none of these 2 filings were public yet.", "They all"),
        ([-1, 1], "On 29 Feb 2024, only 1 of these 2 filings was public.", "The other one"),
        ([-1, 1, 2], "On 29 Feb 2024, only 1 of these 3 filings was public.", "The other 2"),
    ],
)
def test_the_headline_counts_the_filings(days_later: list[int], title: str, rest: str) -> None:
    lane = _lane("A", *(FEB + timedelta(days=n) for n in days_later))
    said = filings_sentence([lane], FEB)
    assert said[0] == title and rest in said[1]
    assert "from Birch" in filings_sentence([lane], FEB, "Birch")[0]


def test_figures_have_true_signs_and_no_signed_zero() -> None:
    assert signed(-0.1599) == "\N{MINUS SIGN}16.0%" and signed(0.032) == "+3.2%"
    assert signed(-0.00001) == "0.0%"
    cells = figure_cells(CurvePoint(FEB, -0.16, -0.032))
    assert [text for text, _, _ in cells] == [
        "\N{MINUS SIGN}16.0%",
        "\N{MINUS SIGN}3.2%",
        "\N{MINUS SIGN}12.8 pts",
    ]
    assert len(figure_cells(CurvePoint(FEB, 0.1, None))) == 1  # no benchmark, no difference


# ------------------------------------------------------------------ hostile text
def test_hostile_text_stays_text_everywhere() -> None:
    lane = Lane(HOSTILE, (Mark(FEB, HOSTILE, True, True),), True, 0)
    pick = Pick(1, HOSTILE, HOSTILE, HOSTILE, HOSTILE, HOSTILE, HOSTILE, ())
    pick = Pick(
        **{
            **{name: getattr(pick, name) for name in Pick.__slots__},
            "filings": (PickFiling(HOSTILE, HOSTILE, False),),
        }
    )
    for html in (date_line([lane], [FEB]), pick_cards([pick])):
        page = _Tags(html)
        assert HOSTILE in page.words
        assert not {tag for tag, _ in page.tags} & {"img", "script"}
        assert not any(name.startswith("on") for _, attrs in page.tags for name in attrs)
    # The browser gets places, dates and finished figures, never a name or a label.
    assert "alert" not in json.dumps(line_days([[lane]], [FEB]))
    # Its script writes text only.
    for banned in ("innerHTML", "outerHTML", "insertAdjacent", "document.write", "eval(", "fetch("):
        assert banned not in motion._JS


# --------------------------------------------------------------------- the marks
def test_marks_say_what_was_public_without_relying_on_colour() -> None:
    lanes = [
        _lane("Held", FEB - timedelta(days=9), FEB + timedelta(days=9), held=True),
        _lane("Other", FEB, id=1),
    ]
    html = date_line(lanes, [FEB - timedelta(days=30), FEB], 1)
    assert html.count('<i class="et-now et-used" data-from="1"') == 1
    assert html.count('<i class="et-later" data-from="2"') == 1
    assert "came out later, 9 Mar 2024" in html and "public 20 Feb 2024, behind a pick" in html
    assert "Came out later, so not used" in html and "<span>Held</span>" in html
    assert "Came out later" not in date_line([lanes[1]], [FEB])  # nothing to explain


def test_many_companies_scroll_in_a_box_and_no_companies_are_no_error() -> None:
    many = [_lane(f"Company {n}", FEB, id=n) for n in range(60)]
    assert "et-scroll" in date_line(many, [FEB]) and 'tabindex="0"' in date_line(many, [FEB])
    assert "et-scroll" not in date_line(many[:MANY_LANES], [FEB])
    assert "29 Feb 2024" in date_line([], [FEB])


# --------------------------------------------------------------------- the chart
def _curve(own: Sequence[float], other: Sequence[float | None]) -> ResultChart:
    start = datetime(2024, 1, 1, 21, tzinfo=UTC)
    return ResultChart(
        [
            CurvePoint(start + timedelta(days=n), a, b)
            for n, (a, b) in enumerate(zip(own, other, strict=True))
        ]
    )


def _wave(n: int, size: float, drift: float) -> float:
    return size * ((n * 37 % 23) / 23 - 0.5) + drift * n


CURVES = {
    "apart": (
        [_wave(n, 0.02, 0.002) for n in range(200)],
        [_wave(n, 0.02, -0.002) for n in range(200)],
    ),
    "close": (
        [_wave(n, 0.01, 0.001) for n in range(200)],
        [_wave(n + 1, 0.01, 0.001) for n in range(200)],
    ),
    "same": ([0.001 * n for n in range(200)], [0.001 * n for n in range(200)]),
}


@pytest.mark.parametrize("name", CURVES)
def test_each_line_name_stands_by_its_own_line(name: str) -> None:
    chart = _curve(*CURVES[name])
    for point in chart.points:
        share = chart._x(point.at)
        for width, y, x in ((WIDE_NAME, "--y", "--x"), (NARROW_NAME, "--ny", "--nx")):
            places = []
            values = (point.strategy, point.benchmark)
            for n, tag in enumerate(chart.day(point.at)["tags"]):
                middle, left = float(tag[y][:-1]), tag[x] != "12px"
                start, stop = (share - width, share) if left else (share, share + width)
                assert start >= 0 and stop <= 100
                low, high = middle - NAME_HEIGHT / 2, middle + NAME_HEIGHT / 2
                assert low >= 0 and high <= 100
                # Never on the other line, and nearer to its own while the two are apart.
                for near in chart.points:
                    value = (near.strategy, near.benchmark)[1 - n]
                    assert value is not None
                    if start <= chart._x(near.at) <= stop:
                        assert not low < chart._y(value) < high, (point.at, tag)
                own, other = (chart._y(value or 0.0) for value in (values[n], values[1 - n]))
                if abs(own - other) > NAME_HEIGHT:
                    assert abs(middle - own) < abs(middle - other), (point.at, tag)
                places.append((middle, left))
            (one, one_left), (two, two_left) = places
            assert one_left != two_left or abs(one - two) >= NAME_HEIGHT


def test_the_chart_reads_saved_values_and_handles_a_missing_benchmark() -> None:
    chart = _curve([0.0, 0.1, -0.05], [None, None, None])
    html = chart.html(chart.end)
    assert ">Strategy</s>" in html and "Benchmark" not in html
    assert [row[2:] for row in chart.readings()][1] == ["+10.00%", 0.0, None, None]
    assert chart.day(chart.start - timedelta(days=5))["s"] == 0.0
    with pytest.raises(ValueError, match="two points"):
        ResultChart(chart.points[:1])
    assert so_far(chart.points, chart.start - timedelta(days=1)) is None
    assert "et-bad" in so_far_figures(chart.points[2])


# ------------------------------------------------------ with and without movement
@pytest.fixture(scope="module")
def saved(
    demo_prototype: Path, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, BacktestResult]:
    directory = tmp_path_factory.mktemp("date-line") / "demo"
    shutil.copytree(demo_prototype, directory)
    service = DemoService(directory)
    outcome = service.validate_strategy(service.presets()[0].payload)
    assert outcome.strategy is not None
    return directory, service.run_strategy(outcome.strategy, token="date-line")


def _open(directory: Path, screen: str, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    monkeypatch.setenv("EQUITYTRACE_DEMO_DIR", str(directory))
    app = AppTest.from_file(APP, default_timeout=180)
    app.session_state["screen"] = screen
    app.run()
    assert not app.exception, [e.value for e in app.exception]
    return app


def _html(app: AppTest) -> str:
    parts = [str(item.proto.body) for item in app.get("html")]
    return "\n".join(part for part in parts if not part.startswith("<style>"))


def _moving(app: AppTest) -> int:
    """How many screen parts can move; the script that opens a screen at its top is not one."""
    return sum("equitytrace_motion" in str(item.proto) for item in app.get("bidi_component"))


DAY_SCREENS = ("Overview", "Results", "Inspect decisions")


@pytest.mark.parametrize("screen", DAY_SCREENS)
def test_an_older_streamlit_gets_the_same_page_with_the_normal_slider(
    saved: tuple[Path, BacktestResult], monkeypatch: pytest.MonkeyPatch, screen: str
) -> None:
    app = _open(saved[0], screen, monkeypatch)
    assert _moving(app) == 1 and not app.select_slider
    page = _html(app)
    monkeypatch.setitem(sys.modules, "streamlit.components.v2", None)  # as if it did not exist
    old = _open(saved[0], screen, monkeypatch)
    assert _moving(old) == 0
    hint = '<p class="et-hint">or drag the date on the line</p>\n'
    assert _html(old) == page.replace(hint, "")
    old.select_slider(key="insp_idx").set_value(0).run()
    assert not old.exception and "31 Jul 2023" in _html(old)


def test_each_motion_has_its_own_switch(
    saved: tuple[Path, BacktestResult], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(MOTION, "date_line", {**MOTION["date_line"], "on": False})
    app = _open(saved[0], "Inspect decisions", monkeypatch)
    assert len(app.select_slider) == 1 and _moving(app) == 1  # figures and chart still move
    for part in ("figures", "chart"):
        monkeypatch.setitem(MOTION, part, {**MOTION[part], "on": False})
    app = _open(saved[0], "Inspect decisions", monkeypatch)
    assert _moving(app) == 0
    assert "et-moves" in _html(app)
    monkeypatch.setitem(MOTION, "menu", {**MOTION["menu"], "on": False})
    assert "et-moves" not in _html(_open(saved[0], "Inspect decisions", monkeypatch))
    assert all(part["ms"] < 300 for part in MOTION.values())


def test_the_browser_gets_exactly_the_texts_python_draws(
    saved: tuple[Path, BacktestResult], monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[dict[str, Any]] = []
    monkeypatch.setattr(motion, "_component", lambda: lambda **given: sent.append(given))
    app = _open(saved[0], "Inspect decisions", monkeypatch)
    data = sent[-1]["data"]
    json.dumps(data)
    # Every part that moves names the run and the screen it was drawn for.
    assert data["view"] == f"decisions/{saved[1].run_id}"
    for part in ("h1", 'p class="et-lead"', 'div class="et-line"', 'dl class="et-figures"'):
        assert f'<{part} data-view="{data["view"]}"' in _html(app), part
    assert f'<div class="et-chart" data-view="{data["view"]}"' in _html(app)
    count = len(saved[1].rebalances)
    assert all(len(data[name]) == count for name in ("heads", "say", "line", "chart", "figures"))
    for index in (0, count - 1):
        app.session_state["insp_idx"] = index
        app.run()
        page = _html(app)
        assert data["heads"][index][0] in _Tags(page).words
        assert [text for text, _ in data["figures"][index]] == re.findall(
            r'<div class="(?:et-bad)?"><dd>(.+?)</dd>', page
        )
        used = re.findall(r'<i class="et-now et-used" data-from="\d+" data-id="(.+?)"', page)
        assert sorted(used) == sorted(data["line"][index]["used"])


def test_only_a_real_day_can_be_chosen_from_the_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    import streamlit as st

    given: dict[str, Any] = {}
    state: dict[str, Any] = {"day": 1}
    monkeypatch.setattr(st, "session_state", state)
    monkeypatch.setattr(motion, "_component", lambda: lambda **kwargs: given.update(kwargs))

    def mount(view: str) -> Any:
        motion.mount(key="day", view=view, index=1, heads=[("a", "b")] * 3, say=["x"] * 3)
        return given["on_day_change"]

    chosen = mount("one")
    for sent, expected in ((2, 2), (3, 2), (-1, 2), ("0", 2), (True, 2), (None, 2), (0, 0)):
        state["day_motion"] = {"day": {"view": "one", "day": sent, "n": 5}}
        chosen()
        assert state["day"] == expected, sent
    for bad in (None, 2, {"day": 2, "n": 6}, {"view": "two", "day": 2, "n": 6}, {"view": "one"}):
        state["day_motion"] = {"day": bad}
        chosen()
        assert state["day"] == 0, bad
    # The browser learns which of its choices was taken over last.
    mount("one")
    assert given["data"]["seen"] == 5
    # Another run is on screen now: a choice that was still on its way for the first one is dropped.
    mount("two")
    assert (given["data"]["view"], given["data"]["seen"]) == ("two", 0)
    state["day_motion"] = {"day": {"view": "one", "day": 2, "n": 6}}
    chosen()
    assert state["day"] == 0
