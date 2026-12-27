"""Screen A — the date line, what was held on it, and the explicit "load demo" action."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from equitytrace.demo.data import SYNTHETIC_NOTICE
from equitytrace.demo.prepare import DemoPreparationError
from equitytrace.demo.service import DemoService, DemoStatus, decision_time
from equitytrace.demo.views import decision_detail
from equitytrace.factors.registry import list_factors
from equitytrace.portfolio.models import BacktestResult, RebalanceStatus
from equitytrace.ui.components import (
    NAV,
    day_control,
    goto_button,
    hero,
    id_field,
    limitations_list,
    with_code,
)
from equitytrace.ui.dateline import Lane, date_line, filings_sentence, line_days, pick_cards
from equitytrace.ui.markup import fmt_day, show
from equitytrace.ui.motion import mount
from equitytrace.ui.picks import picks_of, run_lanes
from equitytrace.ui.state import (
    CompanyFilings,
    clear_dataset_state,
    company_filings,
    decision_index,
    lanes_at,
    load_run_cached,
    telling_day,
)

# (title, screen it opens, what happens there)
STEPS = (
    ("1. See the evidence", "Data explorer", "Pick a company and a date. See what was public."),
    ("2. Set a rule", "Strategy builder", "Start from a preset, adjust it and check it."),
    ("3. Run it", "Strategy builder", "Nothing runs until you press Run backtest."),
    ("4. Read the result", "Results", "Value over time, falls, benchmark and weights."),
    ("5. Check the decisions", "Inspect decisions", "Why each name was chosen, and from what."),
    ("6. Take it with you", "Reports & exports", "An HTML report and JSON records."),
)
COLUMNS = 3


def render(service: DemoService, top: DeltaGenerator) -> None:
    status = service.status()
    if not status.prepared:
        with hero(
            top,
            "What could you have known on that day?",
            "EquityTrace tests a stock-picking rule using only what was public at the time of each "
            "decision, and keeps the evidence behind every choice.",
        ):
            if st.button("Load synthetic demo", type="primary", key="load_demo"):
                _prepare(service, overwrite=False)
        st.info(status.message, icon=":material/database:")
    else:
        result = _latest_run(service)
        if result is not None:
            _line_of_run(service, top, result)
        else:
            _line_without_run(service, top, status)
    st.markdown(
        "This demo is about **how decisions are made, not profit**. Its prices are made up, so "
        "its returns say nothing about real markets."
    )

    st.header("Six steps", anchor=False)
    with st.container(key="et_steps"):
        for start in range(0, len(STEPS), COLUMNS):
            for column, (title, screen, text) in zip(
                st.columns(COLUMNS, gap="large"), STEPS[start : start + COLUMNS], strict=True
            ):
                with column, st.container(key=f"et_card_step{title[0]}"):
                    st.markdown(f"#### {title}")
                    st.markdown(text)
                    if status.prepared:
                        goto_button(f"Open {NAV[screen]}", screen, key=f"overview_open_{title[0]}")

    st.header("Limits you should keep in mind", anchor=False)
    st.markdown(SYNTHETIC_NOTICE)
    limitations_list()

    if status.prepared:
        _demo_data(service, status)
    with st.expander("The measures it can rank companies by"):
        for code in list_factors():
            st.markdown(f"- {with_code(code)}")
        st.caption(
            "Valuation measures need share counts and raw prices, which this dataset does not "
            "store; they report Unavailable instead of a guess."
        )


# --------------------------------------------------------------- the date line
def _latest_run(service: DemoService) -> BacktestResult | None:
    """The run chosen on another screen, else the newest saved one that made decisions."""
    chosen = st.session_state.get("selected_run_id")
    ids = [run.run_id for run in service.list_runs() if run.status == "success"]
    for run_id in dict.fromkeys(([chosen] if chosen in ids else []) + ids):
        result = load_run_cached(service, run_id)
        if result is not None and result.rebalances:
            return result
    return None


def _headline(lanes: list[Lane], at: datetime) -> tuple[str, str]:
    marks = [mark for lane in lanes for mark in lane.marks]
    public, later = sum(m.public for m in marks), sum(not m.public for m in marks)
    lead = f"{public} of the {len(marks)} filings below were public. "
    if later:
        lead += f"The other {later} came later, so EquityTrace could not use them. "
    if len(marks) < 2:
        lead = f"{filings_sentence(lanes, at)[0]} "
    return f"What could you have known on {fmt_day(at)}?", lead + "Move the day and see."


def _line(
    top: DeltaGenerator,
    by_day: list[list[Lane]],
    days: list[datetime],
    index: int,
    *,
    key: str,
    run: str,
) -> None:
    view = f"overview/{run}"
    heads = [_headline(lanes, at) for lanes, at in zip(by_day, days, strict=True)]
    with hero(top, *heads[index], view=view):
        day_control(days, key)
    with top, st.container(key="et_linebox"):
        show(date_line(by_day[index], days, index, view))
        mount(
            key=key,
            view=view,
            index=index,
            heads=heads,
            say=[f"{fmt_day(at)}. {lead}" for at, (_, lead) in zip(days, heads, strict=True)],
            line=line_days(by_day, days),
        )


def _line_of_run(service: DemoService, top: DeltaGenerator, result: BacktestResult) -> None:
    companies = company_filings(service, result.universe or result.request.tickers)
    index = decision_index(result, companies)
    days = [record.decision_at for record in result.rebalances]
    rebalance = result.rebalances[index]
    _line(top, run_lanes(result, companies), days, index, key="insp_idx", run=result.run_id)

    detail = decision_detail(rebalance)
    st.header("What it held after that day", anchor=False)
    picks = picks_of(service, detail, companies, with_filings=False)
    if rebalance.status is RebalanceStatus.SUCCESS and picks:
        show(pick_cards(picks))
    else:
        st.markdown("No new picks were made on this day. *Decisions* says why.")
    with st.container(horizontal=True):
        goto_button(
            "See the filings behind each pick",
            "Inspect decisions",
            key="overview_start",
            primary=True,
        )
        goto_button("See how it turned out", "Results", key="overview_results")


def _month_ends(companies: list[CompanyFilings], last: date) -> list[datetime]:
    """One decision moment at the end of each month from the first filing on."""
    first = min((f.available_at.date() for c in companies for f in c.filings), default=last)
    days: list[datetime] = []
    year, month = first.year, first.month
    while True:
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        day = date(year, month, 1) - timedelta(days=1)
        if day >= last:
            return [*days, decision_time(last)]
        days.append(decision_time(day))


def _line_without_run(service: DemoService, top: DeltaGenerator, status: DemoStatus) -> None:
    """No run yet: the same line over the stored filings, with a day per month."""
    companies = company_filings(service, status.tickers)
    days = _month_ends(companies, status.price_end)
    index = st.session_state.get("ov_idx")
    if not isinstance(index, int) or index >= len(days):
        index = st.session_state["ov_idx"] = telling_day(days, companies)
    _line(top, [lanes_at(companies, day) for day in days], days, index, key="ov_idx", run="none")
    st.header("Now let a rule choose", anchor=False)
    st.markdown(
        "No strategy has been run yet. Run one, and this line also shows which companies it held "
        "and which filings were behind each pick."
    )
    goto_button("Set a rule", "Strategy builder", key="overview_start", primary=True)


def _demo_data(service: DemoService, status: DemoStatus) -> None:
    runs = status.saved_run_count
    with st.expander("Demo data: what is loaded, and how to rebuild it"):
        st.markdown(
            f"**{len(status.tickers)}** fictional securities · "
            f"**{status.fact_count}** financial facts · **{status.bar_count:,}** daily prices "
            f"from {fmt_day(status.price_start)} to {fmt_day(status.price_end)} · "
            f"**{runs}** saved {'run' if runs == 1 else 'runs'}"
        )
        st.caption(f"Tickers: {', '.join(status.tickers)} · benchmark SYNX (fictional)")
        if status.content_digest:
            id_field("Content digest", status.content_digest, key="overview_digest")
        st.markdown(
            "**Rebuild the demo database.** This recreates the synthetic dataset and **deletes "
            "saved demo runs**. Only a database that carries the EquityTrace demo marker can be "
            "replaced."
        )
        confirmed = st.checkbox("I understand saved demo runs will be deleted", key="rebuild_ok")
        if st.button("Rebuild demo", disabled=not confirmed, key="rebuild_demo"):
            _prepare(service, overwrite=True)


def _prepare(service: DemoService, *, overwrite: bool) -> None:
    try:
        with st.spinner("Building the synthetic demo database…"):
            outcome = service.prepare(overwrite=overwrite)
    except DemoPreparationError as exc:
        st.error(f"The demo could not be prepared: {exc}")
        return
    except Exception as exc:
        st.error(f"Unexpected error while preparing the demo: {type(exc).__name__}: {exc}")
        return
    clear_dataset_state()
    st.session_state["prepare_message"] = f"Demo {outcome.action}."
    st.rerun()
