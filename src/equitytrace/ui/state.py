"""Session helpers: one service per browser session, immutable cached runs.

No DuckDB connection is ever stored. The service opens and closes a short-lived
session per call, and saved runs are cached by id because persisted runs never
change (a different dataset or a rebuild clears the cache).
"""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

import streamlit as st

from equitytrace.demo.service import DemoService, FilingRow, RunSummary
from equitytrace.portfolio.models import BacktestResult, PortfolioRunStatus
from equitytrace.ui.components import fmt_dt, plain, status_label
from equitytrace.ui.dateline import MANY_LANES, Lane, Mark, filing_label

_RUN_ID = re.compile(r"[0-9a-f]{32}")


def get_service() -> DemoService:
    service = st.session_state.get("service")
    if not isinstance(service, DemoService):
        service = DemoService()
        st.session_state["service"] = service
    return service


# Data-entry widgets whose values must survive navigating to another screen. Streamlit discards
# the state of any widget that is not rendered in a run, which would silently throw away a
# half-edited strategy as soon as the user opened the Results screen. Buttons are excluded:
# their keys cannot be assigned.
PERSISTENT_WIDGET_KEYS: tuple[str, ...] = (
    "sb_preset",
    "sb_name",
    "sb_desc",
    "sb_tickers",
    "sb_factor",
    "sb_top_n",
    "sb_baseline",
    "sb_start",
    "sb_end",
    "sb_schedule",
    "sb_explicit",
    "sb_cost",
    "sb_nav",
    "sb_benchmark",
    "sb_calendar",
    "sb_json_text",
    "ex_ticker",
    "ex_asof",
    "ex_period",
    "ex_factor",
    "cmp_a",
    "cmp_b",
    "cmp_fy",
    "insp_idx",
    "ov_idx",
    "rebuild_ok",
)
# Widgets that hold a run identity; meaningless once the dataset is rebuilt.
RUN_BOUND_KEYS: tuple[str, ...] = (
    *(
        f"{screen}_{suffix}"
        for screen in ("results", "inspect", "exports")
        for suffix in ("run_select", "run_id_input")
    ),
    "insp_idx",
    "ov_idx",
)


def persist_widget_state() -> None:
    """Re-assign data-entry values at the top of every run so they are not discarded."""
    for key in PERSISTENT_WIDGET_KEYS:
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]


def clear_dataset_state() -> None:
    """Drop everything derived from the stored dataset (after prepare or rebuild)."""
    for key in (
        "run_cache",
        "selected_run_id",
        "last_run_id",
        "filings_cache",
        "lanes_cache",
        "day_run",
        "day_at",
        *RUN_BOUND_KEYS,
    ):
        st.session_state.pop(key, None)


def load_run_cached(service: DemoService, run_id: str) -> BacktestResult | None:
    cache: dict[str, BacktestResult] = st.session_state.setdefault("run_cache", {})
    if run_id in cache:
        return cache[run_id]
    loaded = service.load_run(run_id)
    if loaded is not None:
        cache[run_id] = loaded
    return loaded


def run_label(summary: RunSummary) -> str:
    return (
        f"{status_label(summary.status)} · {plain(summary.factor)} · {plain(summary.baseline)} · "
        f"{fmt_dt(summary.created_at)} · {summary.run_id[:8]}"
    )


def pick_run(service: DemoService, *, key: str) -> BacktestResult | None:
    """Select a saved run, folded behind one button. Reading a saved run never executes research."""
    summaries = service.list_runs()
    if not summaries:
        st.info("No saved runs yet. Build and run a strategy on the *Strategy* screen.")
        return None
    by_id = {summary.run_id: summary for summary in summaries}
    select, lookup = f"{key}_run_select", f"{key}_run_id_input"
    preferred = st.session_state.get("selected_run_id")
    ids = list(by_id)
    chosen = preferred if preferred in by_id else ids[0]
    shown = by_id[chosen]

    def chose() -> None:
        # At once, so that the choice also counts when the reader opens another screen right after.
        st.session_state["selected_run_id"] = st.session_state[select]

    with st.popover(
        f"Saved run: {plain(shown.factor)}, top {shown.top_n}, {plain(shown.baseline).lower()}"
        + ("" if shown.status == "success" else f" ({plain(shown.status).lower()})"),
        key=f"{key}_run",
    ):
        chosen = st.selectbox(
            "Saved run",
            ids,
            index=ids.index(chosen),
            format_func=lambda rid: run_label(by_id[rid]),
            key=select,
            on_change=chose,
        )
        typed = st.text_input("Or open a run by ID (32 hex characters)", key=lookup).strip().lower()
        if typed:
            if not _RUN_ID.fullmatch(typed):
                st.error("A run ID is exactly 32 lowercase hexadecimal characters.")
            elif typed not in by_id and service.load_run(typed) is None:
                st.error("No saved run has that ID in this demo database.")
            else:
                chosen = typed
    if chosen != shown.run_id and chosen in by_id:
        # The button is already drawn with the previous run's name.
        st.session_state["selected_run_id"] = chosen
        st.rerun()
    st.session_state["selected_run_id"] = chosen
    result = load_run_cached(service, chosen)
    if result is None:
        st.error("That run could not be loaded from the demo database.")
    return result


# ------------------------------------------------------------------ the chosen day
@dataclass(frozen=True, slots=True)
class CompanyFilings:
    """One company of the date line: its tickers and every filing stored for it."""

    name: str
    tickers: tuple[str, ...]
    filings: tuple[FilingRow, ...]


def company_name(legal_name: str) -> str:
    """The demo adds "(Synthetic ...)" to every name; the note on every screen says it already."""
    return legal_name.split(" (Synthetic", 1)[0]


def company_filings(service: DemoService, tickers: Sequence[str]) -> list[CompanyFilings]:
    """The companies behind ``tickers`` with their filings, one entry per company.

    Two share classes of one company are one entry. Filings do not change until the demo is
    rebuilt, which clears this cache.
    """
    cache: dict[tuple[str, ...], list[CompanyFilings]] = st.session_state.setdefault(
        "filings_cache", {}
    )
    wanted = tuple(tickers)
    if wanted not in cache:
        known = {row.ticker: row for row in service.securities()}
        groups: dict[str, list[str]] = {}
        for ticker in dict.fromkeys(wanted):
            groups.setdefault(known[ticker].cik if ticker in known else ticker, []).append(ticker)
        anytime = datetime.max.replace(tzinfo=UTC)
        cache[wanted] = [
            CompanyFilings(
                company_name(known[group[0]].issuer_name) if group[0] in known else group[0],
                tuple(group),
                tuple(service.filings(group[0], anytime)) if group[0] in known else (),
            )
            for group in groups.values()
        ]
    return cache[wanted]


def lanes_at(
    companies: Sequence[CompanyFilings],
    at: datetime,
    *,
    held: Collection[str] = (),
    cited: Collection[tuple[str, str]] = (),
) -> list[Lane]:
    """The rows of the date line at one moment. ``cited`` holds (ticker, accession) pairs."""
    lanes = [
        Lane(
            company.name,
            tuple(
                Mark(
                    filing.available_at,
                    filing_label(filing),
                    filing.available_at <= at,
                    any((ticker, filing.accession) in cited for ticker in company.tickers),
                )
                for filing in company.filings
            ),
            any(ticker in held for ticker in company.tickers),
            number,
        )
        for number, company in enumerate(companies)
    ]
    if len(lanes) > MANY_LANES:  # what it held stays in view without scrolling
        lanes.sort(key=lambda lane: not lane.held)
    return lanes


def telling_day(days: Sequence[datetime], companies: Sequence[CompanyFilings]) -> int:
    """The day to open on: the last one on which a filing was still to come, else the last."""
    newest = max((f.available_at for c in companies for f in c.filings), default=None)
    before = [i for i, day in enumerate(days) if newest is not None and day < newest]
    return before[-1] if before else len(days) - 1


def decision_index(result: BacktestResult, companies: Sequence[CompanyFilings]) -> int:
    """The chosen decision. Another run opens on its last decision up to the same day."""
    days = [record.decision_at for record in result.rebalances]
    state = st.session_state
    index = state.get("insp_idx")
    if state.get("day_run") != result.run_id or not isinstance(index, int) or index >= len(days):
        previous = state.get("day_at")
        earlier = [i for i, day in enumerate(days) if previous is not None and day <= previous]
        index = earlier[-1] if earlier else telling_day(days, companies)
        state["insp_idx"] = index
    state["day_run"], state["day_at"] = result.run_id, days[index]
    return index


def has_result(result: BacktestResult) -> bool:
    return result.status is PortfolioRunStatus.SUCCESS and bool(result.equity)
