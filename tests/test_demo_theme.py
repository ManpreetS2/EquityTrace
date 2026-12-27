"""The demo's colours stay readable, work offline, and every code name has plain words."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import pytest

from equitytrace.demo.explain import REASONS, WARNING_TEXT
from equitytrace.demo.views import BENCHMARK_COLOR, PORTFOLIO_COLOR
from equitytrace.factors.registry import get_factor, list_factors
from equitytrace.portfolio.models import PortfolioBaseline, PortfolioRunStatus
from equitytrace.ui.labels import PLAIN, plain, with_code
from equitytrace.ui.theme import LOOK

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "src" / "equitytrace" / "ui"
CONFIG: dict[str, Any] = tomllib.loads(
    (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
)


def _luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(first: str, second: str) -> float:
    high, low = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _blend(front: str, back: str, opacity: float) -> str:
    pairs = [(int(front[i : i + 2], 16), int(back[i : i + 2], 16)) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(f * opacity + b * (1 - opacity)):02X}" for f, b in pairs)


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_text_and_chart_colours_meet_wcag_aa(mode: str) -> None:
    theme = CONFIG["theme"][mode]
    page, panel = theme["backgroundColor"], theme["secondaryBackgroundColor"]
    pairs = {
        "text": (theme["textColor"], page),
        "text on panel": (theme["textColor"], panel),
        "caption (0.75 is the faintest used)": (_blend(theme["textColor"], page, 0.75), page),
        "link": (theme["linkColor"], page),
        "button": ("#FFFFFF", theme["primaryColor"]),
        "code": (theme["codeTextColor"], theme["codeBackgroundColor"]),
        "table heading": (
            theme["dataframeHeaderTextColor"],
            theme["dataframeHeaderBackgroundColor"],
        ),
    }
    for name in ("green", "yellow", "red", "blue", "gray"):
        pairs[name] = (theme[f"{name}TextColor"], theme[f"{name}BackgroundColor"])
    failing = {k: round(contrast(*v), 2) for k, v in pairs.items() if contrast(*v) < 4.5}
    assert not failing
    # Graphics need 3:1 against the page.
    drawn = [*theme["chartCategoricalColors"], PORTFOLIO_COLOR, BENCHMARK_COLOR]
    assert not {c: round(contrast(c, page), 2) for c in drawn if contrast(c, page) < 3}


@pytest.mark.parametrize("mode", [0, 1])
def test_the_date_line_colours_can_be_read(mode: int) -> None:
    look = {name: pair[mode] for name, pair in LOOK.items()}
    texts = {
        "page": ("ink", "muted", "accent", "bad", "strategy", "bench-ink"),
        "note": ("note-ink",),
        "band": ("band-ink", "band-muted", "band-held"),
        "hot": ("hot-ink",),
        "band-button": ("band-button-ink",),
    }
    for back, fronts in texts.items():
        for front in fronts:
            assert contrast(look[front], look[back]) >= 4.5, (front, back)
    # Lines and marks need 3:1. "band-muted" also draws the dashed ring of a later filing.
    for front, back in (
        ("bench", "page"),
        ("hot", "band"),
        ("band-later", "band"),
        ("band-muted", "band"),
        ("heavy", "page"),
    ):
        assert contrast(look[front], look[back]) >= 3, (front, back)


def test_the_look_needs_no_internet() -> None:
    sources = [
        ROOT / ".streamlit" / "config.toml",
        UI / "theme.py",
        UI / "motion.py",
    ]
    for path in sources:
        text = path.read_text(encoding="utf-8").replace("http://www.w3.org/2000/svg", "")
        assert "http" not in text and "@import" not in text and "url(" not in text, path
    for face in CONFIG["theme"]["fontFaces"]:
        assert face["url"].startswith("app/static/")
        font = UI / "static" / face["url"].removeprefix("app/static/")
        assert font.read_bytes()[:4] == b"wOF2", font
    assert CONFIG["server"]["enableStaticServing"] is True
    assert "SIL OPEN FONT LICENSE" in (UI / "static" / "inter-tight-OFL.txt").read_text("utf-8")
    notices = (UI / "THIRD_PARTY_NOTICES.md").read_text("utf-8")
    assert "Saurabh Chauhan" in notices and "Permission is hereby granted" in notices
    assert CONFIG["browser"]["gatherUsageStats"] is False
    assert CONFIG["server"]["showEmailPrompt"] is False


def test_the_wheel_takes_every_file_of_the_demo_along() -> None:
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["tool"]["setuptools"]
    globs = settings["package-data"]["equitytrace.ui"]
    packed = {path for glob in globs for path in UI.glob(glob)}
    files = {p for p in UI.rglob("*") if p.is_file() and p.suffix not in (".py", ".pyc")}
    assert files and files == packed


def test_every_code_name_the_demo_shows_has_plain_words() -> None:
    codes = {*list_factors(), *REASONS, *WARNING_TEXT}
    codes |= {get_factor(name).ranking_direction for name in list_factors()}
    codes |= {item.value for item in (*PortfolioBaseline, *PortfolioRunStatus)}
    assert not codes - set(PLAIN)
    assert plain("roa") == "Return on assets"
    assert plain("higher_is_better") == "Higher is better"
    assert with_code("roa") == "Return on assets (`roa`)"
    assert plain("something_new") == "something_new"  # never guessed
    assert plain(None) == "—"
