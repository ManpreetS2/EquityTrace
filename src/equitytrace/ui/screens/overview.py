"""Screen A — research overview and the explicit "load demo" action."""

from __future__ import annotations

import streamlit as st

from equitytrace.demo.data import SYNTHETIC_NOTICE
from equitytrace.demo.prepare import DemoPreparationError
from equitytrace.demo.service import DemoService
from equitytrace.factors.registry import list_factors
from equitytrace.ui.components import (
    goto_button,
    id_field,
    limitations_list,
    page_header,
    with_code,
)
from equitytrace.ui.state import clear_dataset_state

# (title, screen it opens, what happens there)
STEPS = (
    ("1. Explore the evidence", "Data explorer", "Pick a company and a date. See what was public."),
    ("2. Build a strategy", "Strategy builder", "Start from a preset, adjust it and check it."),
    ("3. Run it", "Strategy builder", "Nothing runs until you press Run backtest."),
    ("4. Read the results", "Results", "Value over time, falls, benchmark and weights."),
    ("5. Check the decisions", "Inspect decisions", "Why each name was chosen, and from what."),
    ("6. Take it with you", "Reports & exports", "An HTML report and JSON records."),
)
COLUMNS = 3


def render(service: DemoService) -> None:
    page_header(
        "Research decisions, traced to their evidence",
        "EquityTrace tests a stock-picking rule using only what was **public at the time of each "
        "decision**, and keeps the evidence behind every choice.",
    )
    status = service.status()
    if status.prepared:
        goto_button("Explore the evidence", "Data explorer", key="overview_start", primary=True)
    else:
        st.info(status.message, icon=":material/database:")
        if st.button("Load synthetic demo", type="primary", key="load_demo"):
            _prepare(service, overwrite=False)
    st.markdown(
        "This demo is about **how decisions are made, not profit**. Its prices are made up, so "
        "its returns say nothing about real markets."
    )

    st.subheader("Six steps", anchor=False)
    for start in range(0, len(STEPS), COLUMNS):
        for column, (title, screen, text) in zip(
            st.columns(COLUMNS), STEPS[start : start + COLUMNS], strict=True
        ):
            with column, st.container(border=True, height="stretch"):
                st.markdown(f"**{title}**")
                st.markdown(text)
                if status.prepared:
                    goto_button(f"Open {screen}", screen, key=f"overview_open_{title[0]}")

    if status.prepared:
        st.subheader("Demo data", anchor=False)
        st.success("Synthetic demo is loaded.", icon=":material/check_circle:")
        st.markdown(
            f"**{len(status.tickers)}** fictional securities · "
            f"**{status.fact_count}** financial facts · **{status.bar_count:,}** daily prices "
            f"from {status.price_start.isoformat()} to {status.price_end.isoformat()} · "
            f"**{status.saved_run_count}** saved run(s)"
        )
        st.caption(f"Tickers: {', '.join(status.tickers)} · benchmark SYNX (fictional)")
        if status.content_digest:
            id_field("Content digest", status.content_digest, key="overview_digest")
        with st.expander("Rebuild the demo database"):
            st.write(
                "Rebuilding recreates the synthetic dataset and **deletes saved demo runs**. "
                "Only a database that carries the EquityTrace demo marker can be replaced."
            )
            confirmed = st.checkbox(
                "I understand saved demo runs will be deleted", key="rebuild_ok"
            )
            if st.button("Rebuild demo", disabled=not confirmed, key="rebuild_demo"):
                _prepare(service, overwrite=True)

    with st.expander("The measures it can rank companies by"):
        for code in list_factors():
            st.markdown(f"- {with_code(code)}")
        st.caption(
            "Valuation measures need share counts and raw prices, which this dataset does not "
            "store; they report Unavailable instead of a guess."
        )

    st.subheader("Limits you should keep in mind", anchor=False)
    st.markdown(SYNTHETIC_NOTICE)
    limitations_list()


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
