"""The moving date line in a real browser, under hasty use.

Needs Playwright for Python and its Chromium, which are not project dependencies, so this file is
skipped where they are missing (as in CI). To run it:

    uv run --with playwright playwright install chromium
    uv run --with playwright pytest tests/test_demo_browser.py

``CHROMIUM`` can name another Chromium program to use.
"""

from __future__ import annotations

import os
import random
import re
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from equitytrace.demo.service import DemoService
from equitytrace.demo.views import decision_detail
from equitytrace.portfolio.models import BacktestResult
from equitytrace.ui.dateline import figure_cells, so_far
from equitytrace.ui.markup import fmt_day
from equitytrace.ui.screens.decisions import saved_curve
from equitytrace.ui.screens.results import day_sentence
from equitytrace.ui.state import company_name

sync_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parents[1]
STEPS = 200
# Runs whose decision days differ in number and in date.
CHANGES: tuple[dict[str, Any], ...] = (
    {},
    {"schedule": "quarterly", "factor": "operating_margin", "top_n": 2},
    {"start_date": "2024-02-01", "top_n": 1},
    {
        "schedule": "explicit",
        "explicit_dates": ["2023-08-15", "2023-12-29", "2024-02-27", "2024-03-13", "2024-06-05"],
        "tickers": ["SYAL", "SYBR", "SYCD", "SYDL", "SYEN"],
    },
    {"benchmark_symbol": None, "end_date": "2024-03-28", "top_n": 2},
)


@dataclass(frozen=True)
class Day:
    """What the database says about one decision of one run."""

    flag: str
    public: int
    held: tuple[str, ...]
    figures: tuple[str, ...]
    sentence: str


def _days(service: DemoService, result: BacktestResult) -> list[Day]:
    names = {row.ticker: company_name(row.issuer_name) for row in service.securities()}
    points, _ = saved_curve(result)
    tickers = result.universe or result.request.tickers
    days = []
    for record in result.rebalances:
        at = record.decision_at
        now = so_far(points, at)
        weights = decision_detail(record).rows
        days.append(
            Day(
                fmt_day(at),
                sum(
                    f.available_at <= at for ticker in tickers for f in service.filings(ticker, at)
                ),
                tuple(sorted(names[r["Symbol"]] for r in weights if r["Target weight after"] > 0)),
                () if now is None else tuple(text for text, _, _ in figure_cells(now)),
                day_sentence(now, at)[0],
            )
        )
    return days


@pytest.fixture(scope="module")
def runs(
    demo_prototype: Path, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, dict[str, list[Day]]]:
    directory = tmp_path_factory.mktemp("browser") / "demo"
    shutil.copytree(demo_prototype, directory)
    service = DemoService(directory)
    known = {}
    for number, change in enumerate(CHANGES):
        outcome = service.validate_strategy({**service.presets()[0].payload, **change})
        assert outcome.strategy is not None, outcome
        result = service.run_strategy(outcome.strategy, token=f"browser-{number}")
        assert result.rebalances and result.equity
        known[result.run_id] = _days(service, result)
    return directory, known


@pytest.fixture(scope="module")
def address(runs: tuple[Path, dict[str, list[Day]]]) -> Iterator[str]:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    command = [sys.executable, "-m", "streamlit", "run", str(ROOT / "src/equitytrace/ui/app.py")]
    command += ["--server.address", "127.0.0.1", "--server.port", str(port)]
    command += ["--server.headless", "true"]
    env = {
        **os.environ,
        "EQUITYTRACE_DEMO_DIR": str(runs[0]),
        "PYTHONPATH": os.pathsep.join(sys.path),
    }
    server = subprocess.Popen(
        command, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        for _ in range(300):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.terminate()
        server.wait(10)


@pytest.fixture
def page(address: str) -> Iterator[Any]:
    with sync_api.sync_playwright() as play:
        browser = play.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        page = browser.new_page(viewport={"width": 1280, "height": 1000})
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(address)
        page.get_by_text("What it held after that day").wait_for(timeout=60_000)
        yield page
        browser.close()
        assert not errors, errors[:3]


# Everything on screen that depends on the run or on the day.
_READ = r"""() => {
  const all = (css) => [...document.querySelectorAll(css)];
  const text = (css) => all(css).map((n) => n.textContent.trim());
  return {
    busy: Boolean(document.querySelector('[data-testid="stStatusWidget"]'))
      || all('[data-stale="true"]').length > 0,
    head: text(".st-key-et_hero h1")[0] ?? "",
    lead: text(".st-key-et_hero .et-lead")[0] ?? "",
    flags: text(".et-ptr b"),
    known: all(".et-track i.et-now").length,
    marked: all(".et-lane.et-held").map((n) => n.firstElementChild.textContent.trim()).sort(),
    picks: text(".et-picks h3").sort(),
    figures: text(".et-figures dd"),
    cuts: all(".et-chart").map((n) => [
      parseFloat(n.querySelector(".et-ptr").style.left),
      100 - parseFloat(n.querySelector(".et-solid").style.clipPath.split(" ")[1]),
    ]),
    slider: document.querySelector(".et-slide")?.getAttribute("aria-valuetext") ?? "",
  };
}"""


def _settled(page: Any) -> dict[str, Any]:
    """The page once nothing has changed on it for a while."""
    before: dict[str, Any] = {}
    since = time.monotonic()
    limit = since + 20
    while time.monotonic() < limit:
        now = page.evaluate(_READ)
        if now != before or now["busy"]:
            before, since = now, time.monotonic()
        elif time.monotonic() - since > 0.45:
            return now
        page.wait_for_timeout(40)
    raise AssertionError(f"The page never came to rest: {before}")


def _check(page: Any, screen: str, days: list[Day], wanted: int | None = None) -> int:
    """All parts must show one and the same day of this run. Returns that day."""
    now = _settled(page)
    flags = set(now["flags"])
    assert len(flags) == 1, now
    index = [day.flag for day in days].index(flags.pop())
    day = days[index]
    assert wanted is None or index == wanted, (day.flag, days[wanted].flag, now)
    assert day.flag in now["head"] and day.flag in now["slider"], now
    assert all(line == pytest.approx(cut, abs=0.01) for line, cut in now["cuts"]), now
    if screen == "Results":
        assert now["head"] == day.sentence and len(now["cuts"]) == 1, now
    else:
        assert tuple(now["marked"]) == tuple(now["picks"]) == day.held, (day, now)
        assert now["known"] == day.public, (day, now)
    if screen == "Decisions":
        assert tuple(now["figures"]) == day.figures, (day, now)
        assert re.search(rf"\b{day.public}\b|all came later|were public", now["head"]), now
    return index


def _switch(page: Any, run_id: str) -> None:
    """Choose a saved run. Streamlit may draw the open list anew while it is being used."""
    chooser = page.locator('[data-testid="stPopoverBody"] [data-testid="stSelectbox"] input')
    for _ in range(20):
        try:
            if not chooser.is_visible():
                page.locator(".st-key-et_hero .stPopover button").first.click(timeout=1000)
            chooser.click(timeout=1000)
            page.get_by_role("option").filter(has_text=run_id[:8]).click(timeout=1000)
            break
        except sync_api.TimeoutError:
            continue
    else:
        raise AssertionError("The list of saved runs could not be used.")
    if chooser.is_visible():
        page.keyboard.press("Escape")


def _screen(page: Any, name: str) -> None:
    page.locator('.st-key-screen [data-testid="stRadioOption"]').filter(has_text=name).click()
    # The list of runs of the screen that is going away takes no choice any more.
    page.locator(f'.st-key-et_hero h1[data-view^="{name.lower()}/"]').wait_for()


def _spot(page: Any, days: list[Day], index: int) -> tuple[float, float]:
    """Where that day stands on the line or the chart."""
    place = page.evaluate(
        """() => {
          const box = document.querySelector(".st-key-et_linebox");
          const area = box.querySelector(".et-over") ?? box.querySelector(".et-plot");
          const { left, top, width, height } = area.getBoundingClientRect();
          return [left, top, width, height];
        }"""
    )
    return place[0] + place[2] * index / max(1, len(days) - 1), place[1] + place[3] * 0.55


@pytest.mark.parametrize("screen", ["Decisions", "Results"])
def test_another_run_shows_its_own_days(
    page: Any, runs: tuple[Path, dict[str, list[Day]]], screen: str
) -> None:
    first, second, third, *_ = runs[1]
    _screen(page, screen)
    _switch(page, first)
    _check(page, screen, runs[1][first])
    _switch(page, second)
    _check(page, screen, runs[1][second])
    # A choice on its way when the run changes belongs to the old run and is dropped with it.
    page.locator(".et-slide").focus()
    page.keyboard.press("End")
    _switch(page, third)
    _check(page, screen, runs[1][third])


def test_the_last_choice_wins(page: Any, runs: tuple[Path, dict[str, list[Day]]]) -> None:
    run = next(iter(runs[1]))
    days = runs[1][run]
    _screen(page, "Decisions")
    _switch(page, run)
    start = _check(page, "Decisions", days)
    for wait in (0, 30, 120, 260, 300, 340, 500):
        page.locator(".et-slide").focus()
        page.keyboard.press("ArrowLeft")
        page.wait_for_timeout(wait)
        page.keyboard.press("ArrowRight")
        _check(page, "Decisions", days, start)
    here = page.locator(".st-key-et_linebox .et-ptr b").bounding_box()
    assert here is not None
    x, y = here["x"] + here["width"] / 2, here["y"] + here["height"] / 2
    for wait in (0, 20, 50, 150):
        for place in (x - 260, x):
            page.mouse.move(place, y + 60)
            page.mouse.down()
            page.mouse.up()
            page.wait_for_timeout(wait)
        _check(page, "Decisions", days, start)


def test_hasty_use_never_mixes_runs_or_days(
    page: Any, runs: tuple[Path, dict[str, list[Day]]]
) -> None:
    dice = random.Random(20260229)
    known = runs[1]
    screen, run = "Decisions", next(iter(known))
    _screen(page, screen)
    _switch(page, run)
    _check(page, screen, known[run])
    for step in range(1, STEPS + 1):
        days = known[run]
        action = dice.choices(("keys", "drag", "click", "run", "screen"), (40, 25, 15, 15, 5))[0]
        if action == "keys":
            page.locator(".et-slide").focus()
            for _ in range(dice.randint(1, 5)):
                page.keyboard.press(dice.choice(("ArrowLeft", "ArrowRight", "Home", "End")))
                page.wait_for_timeout(dice.choice((0, 0, 40, 270)))
        elif action == "drag":
            page.mouse.move(*_spot(page, days, dice.randrange(len(days))))
            page.mouse.down()
            for _ in range(dice.randint(0, 3)):
                page.mouse.move(*_spot(page, days, dice.randrange(len(days))), steps=3)
                page.wait_for_timeout(dice.choice((0, 30)))
            page.mouse.up()
        elif action == "click":
            name = dice.choice(("Earlier", "Later"))
            page.evaluate(
                "(n) => [...document.querySelectorAll('.st-key-et_day button')]"
                ".find((b) => b.textContent.trim() === n)?.click()",
                name,
            )
        elif action == "run":
            run = dice.choice([other for other in known if other != run])
            _switch(page, run)
        else:
            screen = dice.choice(("Decisions", "Results", "Overview"))
            _screen(page, screen)
            if screen == "Overview":
                _check(page, screen, known[run])
                screen = "Decisions"
                _screen(page, screen)
                page.locator(".st-key-et_hero .stPopover").wait_for()
        if step % 7 == 0:
            _check(page, screen, known[run])
    _check(page, screen, known[run])
