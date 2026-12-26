"""Screen G — guided walkthrough backed by live calls to the real services."""

from __future__ import annotations

from datetime import date

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from equitytrace.demo.service import DemoService, decision_time
from equitytrace.ui.components import (
    fmt_dt,
    fmt_money_m,
    goto_button,
    hero,
    limitations_list,
    not_prepared,
    text_table,
)
from equitytrace.ui.dateline import date_line
from equitytrace.ui.markup import fmt_day, show
from equitytrace.ui.state import company_filings, lanes_at

PIT_TICKER = "SYBR"
PIT_DATES = (date(2024, 3, 13), date(2024, 3, 14), date(2024, 3, 15))


def render(service: DemoService, top: DeltaGenerator) -> None:
    title = "A filing counts only once it is public."
    lead = "How the engine works in eight short steps, with live examples and its limits in full."
    ready = service.status().prepared
    if ready:
        hero(
            top,
            title,
            f"{lead} Below, one report came out 15 minutes after the decision, so it was not used.",
        )
        moment = decision_time(PIT_DATES[1])
        with top:
            show(date_line(lanes_at(company_filings(service, [PIT_TICKER]), moment), [moment]))
    else:
        not_prepared(top, title, lead, key="meth_goto_overview")

    st.header("How it works", anchor=False)
    with st.expander("1. Only what was public counts", expanded=True):
        st.markdown(
            "- A fiscal year ending 31 December is **not** public on 31 December.\n"
            "- Each filing's acceptance time is kept as `available_at`.\n"
            "- A decision may use a fact only if `available_at ≤ decision time`."
        )
        if ready:
            _availability_example(service)
    with st.expander("2. Reported facts become statement lines"):
        st.markdown(
            "- Each stored fact keeps its XBRL concept, unit, period, filing number, form and "
            "`available_at`.\n"
            "- Fixed rules pick one fact per line: annual spans, 10-K preferred, latest period.\n"
            "- Where a line came from is kept, and calculated lines say how they were derived.\n"
            "- A missing input gives *Unavailable with a reason*, never a zero."
        )
    with st.expander("3. Measures rank the companies"):
        st.markdown(
            "- A measure (a *factor*) is an open formula over statement lines. Return on assets = "
            "net income ÷ average total assets.\n"
            "- Each one declares whether higher or lower is better.\n"
            "- Companies file on different days, so a ranking can mix fiscal years for a few "
            "weeks. The engine reports that as the `mixed_fiscal_periods` warning."
        )
        if ready:
            _ranking_example(service)
    with st.expander("4. A strategy picks the top companies"):
        st.markdown(
            "- A `ResearchStrategy` fixes the companies, measure, number to hold, weighting, "
            "dates, schedule, costs and benchmark.\n"
            "- At each decision, every company's newest public annual value is ranked, and "
            "exactly the top N are kept. Ties are broken by ticker, with a warning.\n"
            "- Fewer than N valid names makes the run *unavailable* instead of padding the "
            "portfolio."
        )
    with st.expander("5. The portfolio moves between decisions"):
        st.markdown(
            "- Decisions are taken at a session's close. The new target weights take effect at "
            "the **next** session.\n"
            "- Between rebalances, weights drift with each holding's return, and cash earns "
            "nothing.\n"
            "- A missing price for a held name fails the run. It is never taken as a zero return."
        )
    with st.expander("6. Costs are charged on real changes"):
        st.markdown(
            "- Cost = NAV x gross turnover x cost rate, only when weights actually change.\n"
            "- Gross turnover is Σ|target - drifted weight|.\n"
            "- *Decisions* shows each name's allocated share of the cost."
        )
    with st.expander("7. Every decision can be traced"):
        st.markdown(
            "1. Open *Decisions* and pick a rebalance.\n"
            "2. Read each name's rank, value, inputs and source filings.\n"
            "3. Compare each filing's public time with the decision time.\n"
            "4. *Reports* downloads the same evidence as HTML and deterministic JSON."
        )
    with st.expander("8. How the parts fit together"):
        st.markdown(
            "Synthetic fixture → existing repositories and services → `ResearchStrategy` → "
            "`BacktestEngine` → persisted run → Streamlit / HTML / JSON.\n\n"
            "The CLI uses the same models and services; Streamlit is one presentation layer, not "
            "the only interface."
        )

    st.header("Limits", anchor=False)
    limitations_list()
    st.markdown(
        "In this dataset prices are generated **independently of the fundamentals**, so no measure "
        "has a built-in edge. A strategy can and often will lose money or trail the benchmark. "
        "That is the honest outcome, not a bug."
    )


def _availability_example(service: DemoService) -> None:
    st.markdown(f"**Example:** {PIT_TICKER} on three dates around its FY2023 10-K acceptance.")
    rows: list[list[str]] = []
    for day in PIT_DATES:
        as_of = decision_time(day)
        periods = service.available_periods(PIT_TICKER, as_of)
        latest = periods[0].label() if periods else "none"
        revenue = "Unavailable"
        if periods:
            snap = service.snapshot_view(
                PIT_TICKER, periods[0].fiscal_year, as_of, with_factors=False
            ).snapshot
            item = snap.income_statement.get("revenue")
            if item is not None and item.value is not None:
                revenue = fmt_money_m(item.value)
        rows.append([f"{fmt_day(day)} 16:15 ET ({fmt_dt(as_of)})", latest, revenue])
    text_table(["Decision time", "Newest public year", "Its revenue"], rows, figures=1)
    st.caption(
        "FY2023 appears only after the 2024-03-14 16:30 ET acceptance: not on the 13th, "
        "and not on the 14th at the 16:15 decision time, only from the 15th."
    )
    goto_button("See this company by date", "Data explorer", key="meth_go_explorer")


def _ranking_example(service: DemoService) -> None:
    days = (date(2024, 2, 29), date(2024, 3, 29))
    for column, day in zip(st.columns(2), days, strict=True):
        with column:
            st.markdown(f"**Return on assets on {fmt_day(day)}**")
            ranked = service.ranking_at(
                ["SYAL", "SYBR", "SYCD", "SYDL", "SYEN", "SYFM", "SYGA"],
                "roa",
                decision_time(day),
            )
            text_table(
                ["Rank", "Company", "Fiscal year", "Value"],
                [
                    [
                        "—" if item.rank is None else str(item.rank),
                        item.ticker,
                        "—" if item.result is None else item.result.period.label(),
                        "—"
                        if item.result is None or item.result.value is None
                        else f"{item.result.value:.6f}",
                    ]
                    for item in ranked
                ],
                figures=1,
            )
