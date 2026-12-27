"""Shared presentation helpers for the Streamlit demo.

Display only: formatting, banners and small widgets. No research logic, no
database access and no unescaped user text.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime
from typing import Any, Literal

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from equitytrace.demo.explain import GENERIC_LIMITATIONS, METRIC_HELP
from equitytrace.demo.views import MetricCell
from equitytrace.reporting.html import HYPOTHETICAL_NOTICE
from equitytrace.ui.labels import plain, with_code
from equitytrace.ui.markup import esc, fmt_day, show
from equitytrace.ui.motion import can_drag

__all__ = ["plain", "with_code"]

SCREENS: tuple[str, ...] = (
    "Overview",
    "Data explorer",
    "Strategy builder",
    "Results",
    "Inspect decisions",
    "Reports & exports",
    "Methodology & guide",
)
# What the navigation shows for each screen.
NAV: dict[str, str] = {
    "Overview": "Overview",
    "Data explorer": "Companies",
    "Strategy builder": "Strategy",
    "Results": "Results",
    "Inspect decisions": "Decisions",
    "Reports & exports": "Reports",
    "Methodology & guide": "Guide",
}
# Text and icon always go together, so status never depends on colour alone.
_STATUS_ICON = {
    "success": ":material/check_circle:",
    "unavailable": ":material/block:",
    "failed": ":material/error:",
    "running": ":material/schedule:",
}
_STATUS_COLOR: dict[str, Literal["green", "yellow", "red"]] = {
    "success": "green",
    "unavailable": "yellow",
    "failed": "red",
}
_SYNTHETIC_NOTE = (
    "Made-up companies, filings and prices. This shows how EquityTrace works. "
    "It is not real performance and not investment advice."
)
_MARKDOWN = re.compile(r"([\\`*_{}\[\]<>|$~:#])")


def fmt_pct(value: float | None, digits: int = 2) -> str:
    return "Unavailable" if value is None else f"{value:+.{digits}%}"


def fmt_num(value: float | None, digits: int = 4) -> str:
    return "Unavailable" if value is None else f"{value:,.{digits}f}"


def fmt_money_m(value: float | None) -> str:
    return "—" if value is None else f"${value / 1e6:,.1f}M"


def fmt_dt(value: datetime | None) -> str:
    return "—" if value is None else value.strftime("%Y-%m-%d %H:%M UTC")


def fmt_date(value: date | None) -> str:
    return "—" if value is None else value.isoformat()


def format_metric(cell: MetricCell) -> str:
    if cell.value is None:
        return "Unavailable"
    if cell.kind == "pct":
        return fmt_pct(cell.value)
    if cell.kind == "pct_plain":
        return "Unavailable" if cell.value is None else f"{cell.value:.2%}"
    if cell.kind == "count":
        return f"{int(cell.value)}"
    return fmt_num(cell.value)


def synthetic_note() -> None:
    """The strip on every screen. ``app.py`` shows it; screens must not repeat it."""
    with st.container(key="et_note"):
        show(f'<p role="note">{esc(_SYNTHETIC_NOTE)}</p>')


def hero(top: DeltaGenerator, title: str, lead: str = "", *, view: str = "") -> DeltaGenerator:
    """The headline of a screen. Returns the space beside it, under the lead, for controls.

    ``view`` is the one passed to ``motion.mount`` where the headline follows the chosen day.
    """
    owner = f' data-view="{esc(view)}"'
    left, right = top.columns([1.25, 1], gap="large", vertical_alignment="bottom")
    with left:
        show(f"<h1{owner}>{esc(title)}</h1>")
    if lead:
        with right:
            show(f'<p class="et-lead"{owner}>{esc(lead)}</p>')
    return right


def _step(key: str, by: int, last: int) -> None:
    st.session_state[key] = max(0, min(last, st.session_state[key] + by))


def day_control(days: Sequence[datetime], key: str) -> None:
    """Earlier and Later. The chosen index is in ``session_state[key]``.

    Where the date line itself cannot be dragged, a slider over the days stands between them.
    """
    if len(days) < 2:
        return
    index = int(st.session_state[key])
    with st.container(key="et_day", horizontal=True, vertical_alignment="center", gap="small"):
        st.button(
            "Earlier",
            key=f"{key}_earlier",
            on_click=_step,
            args=(key, -1, len(days) - 1),
            disabled=index == 0,
        )
        if not can_drag():
            st.select_slider(
                "Decision day",
                options=range(len(days)),
                format_func=lambda i: fmt_day(days[i]),
                key=key,
                label_visibility="collapsed",
            )
        st.button(
            "Later",
            key=f"{key}_later",
            on_click=_step,
            args=(key, 1, len(days) - 1),
            disabled=index == len(days) - 1,
        )
        if can_drag():
            show('<p class="et-hint">or drag the date on the line</p>')


def not_prepared(top: DeltaGenerator, title: str, lead: str, *, key: str) -> None:
    """A screen before the demo is loaded."""
    with hero(top, title, lead):
        goto_button("Go to Overview", "Overview", key=key, primary=True)
    st.info("Load the synthetic demo on the *Overview* screen first.")


def hypothetical_notice() -> None:
    st.info(HYPOTHETICAL_NOTICE, icon=":material/info:")


def status_message(status: str, text: str) -> None:
    """A panel in the status's own colour. ``text`` is Markdown: put code names in backticks."""
    show = {"success": st.success, "unavailable": st.warning, "failed": st.error}.get(
        status, st.info
    )
    show(text, icon=_STATUS_ICON.get(status, ":material/info:"))


def status_badge(status: str) -> None:
    st.badge(plain(status), icon=_STATUS_ICON.get(status), color=_STATUS_COLOR.get(status, "gray"))


def short_id(value: str, length: int = 8) -> str:
    return value if len(value) <= length else f"{value[:length]}…"


def id_field(label: str, value: str, *, key: str) -> None:
    """A long ID shown short; opening it shows the full value with a copy button."""
    with st.popover(f"{label} {short_id(value)}", key=key):
        st.caption(f"Full {label}")
        st.code(value, language=None, wrap_lines=True)


def limitations_list() -> None:
    with st.container(key="et_limits"):
        st.markdown("\n".join(f"- {item}" for item in GENERIC_LIMITATIONS))


def metric_grid(cells: Sequence[MetricCell], columns: int = 3) -> None:
    for start in range(0, len(cells), columns):
        row = st.columns(columns)
        for column, cell in zip(row, cells[start : start + columns], strict=False):
            with column:
                help_text = METRIC_HELP.get(cell.key)
                if cell.value is None and cell.unavailable_reason:
                    help_text = cell.unavailable_reason
                st.metric(cell.label, format_metric(cell), help=help_text)


def status_label(status: str) -> str:
    """One-word status for places that take only text, such as a list of saved runs."""
    return status.upper()


def table(
    rows: list[dict[str, Any]],
    *,
    headings: Mapping[str, str] | None = None,
    formats: Mapping[str, str] | None = None,
    empty: str = "No rows to show.",
    height: int | None = None,
) -> None:
    """Bounded table; values are shown as data, never interpreted as HTML.

    ``headings`` maps a row key to the heading to show. ``formats`` maps a row key holding numbers
    to a Streamlit number format such as ``"percent"`` or ``"%.4f"``. Neither changes the data.
    """
    if not rows:
        st.caption(empty)
        return
    names, styles = headings or {}, formats or {}
    config: dict[str, Any] = {
        key: (
            st.column_config.NumberColumn(names.get(key, key), format=styles[key])
            if key in styles
            else st.column_config.Column(names.get(key, key))
        )
        for key in {**names, **styles}
    }
    st.dataframe(
        rows[:500],
        hide_index=True,
        width="stretch",
        height="auto" if height is None else height,
        column_config=config,
    )
    if len(rows) > 500:
        st.caption(f"Showing the first 500 of {len(rows)} rows.")


def escape_markdown(text: str) -> str:
    """Text as data: Markdown characters are shown, not obeyed."""
    return _MARKDOWN.sub(r"\\\1", text)


def text_table(columns: Sequence[str], rows: Sequence[Sequence[str]], *, figures: int = 0) -> None:
    """A short table as plain text: cells wrap instead of being cut off.

    The last ``figures`` columns are aligned right. Every cell is escaped, so it is shown as data.
    """

    def line(cells: Sequence[str]) -> str:
        return "| " + " | ".join(escape_markdown(cell) for cell in cells) + " |"

    left = len(columns) - figures
    rule = "|" + "|".join([":--"] * left + ["--:"] * figures) + "|"
    st.markdown("\n".join([line(columns), rule, *(line(row) for row in rows)]))


def goto(screen: str) -> Callable[[], None]:
    def callback() -> None:
        st.session_state["screen"] = screen

    return callback


def goto_button(label: str, screen: str, *, key: str, primary: bool = False) -> None:
    st.button(
        label,
        key=key,
        on_click=goto(screen),
        type="primary" if primary else "secondary",
    )
