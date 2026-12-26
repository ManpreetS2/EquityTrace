"""Screen F — downloads regenerated from the persisted run (never re-running research)."""

from __future__ import annotations

import hashlib

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from equitytrace.demo.service import DemoService, strategy_pretty_json
from equitytrace.portfolio.models import BacktestResult
from equitytrace.strategy.models import ResearchStrategy
from equitytrace.ui.components import (
    hero,
    hypothetical_notice,
    id_field,
    limitations_list,
    not_prepared,
    status_label,
)
from equitytrace.ui.state import pick_run


def strategy_json_for(result: BacktestResult) -> str:
    """Economic strategy fields of a saved run (display name is not persisted)."""
    request = result.request
    strategy = ResearchStrategy(
        name=f"Persisted run {result.run_id[:8]}",
        description="Economic fields recovered from the saved request; original name not stored.",
        tickers=request.tickers,
        factor=request.factor,
        top_n=request.top_n,
        baseline=request.baseline,
        start_date=request.start_date,
        end_date=request.end_date,
        schedule=request.schedule,
        explicit_dates=request.explicit_dates,
        calendar_symbol=request.calendar_symbol,
        benchmark_symbol=request.benchmark_symbol,
        cost_bps=request.cost_bps,
        initial_nav=request.initial_nav,
        provider=request.provider,
        adjustment_mode=request.adjustment_mode,
    )
    return strategy_pretty_json(strategy)


def render(service: DemoService, top: DeltaGenerator) -> None:
    title = "Take the evidence with you."
    lead = "Download a saved run as a report or as data."
    if not service.status().prepared:
        not_prepared(top, title, lead, key="exp_goto_overview")
        hypothetical_notice()
        return
    with hero(top, title, lead):
        result = pick_run(service, key="exports")
    hypothetical_notice()
    if result is None:
        return
    id_field("Run ID", result.run_id, key="exp_run_id")
    st.caption(
        f"{status_label(result.status.value)}. Files are regenerated from the saved run; no "
        "research is executed."
    )
    # key: (title, what it is for, content, file name, media type)
    files = {
        "report": (
            "Report to read or share",
            "The whole run on one page that opens in any browser: settings, results, decisions, "
            "warnings and limits.",
            DemoService.report_html(result),
            "report.html",
            "text/html",
        ),
        "result": (
            "Full record of the run",
            "Everything the run produced, with the evidence behind each decision. For checking "
            "it or for use in other software.",
            DemoService.result_json(result),
            "result.json",
            "application/json",
        ),
        "request": (
            "What the engine was asked",
            "The exact settings this run was started with, as the engine received them.",
            DemoService.request_json(result),
            "request.json",
            "application/json",
        ),
        "strategy": (
            "Strategy to run again",
            "The rule on its own. Paste it into the Strategy screen to load it. The run does "
            "not store the original name, so the file carries a new one.",
            strategy_json_for(result),
            "strategy.json",
            "application/json",
        ),
    }
    entries = list(files.items())
    for start in range(0, len(entries), 2):
        for column, (key, (title, use, content, suffix, mime)) in zip(
            st.columns(2, gap="large"), entries[start : start + 2], strict=True
        ):
            data = content.encode("utf-8")
            with column, st.container(key=f"et_card_{key}"):
                st.markdown(f"#### {title}")
                st.markdown(use)
                st.download_button(
                    f"Download {suffix}",
                    data=data,
                    file_name=DemoService.download_name(result, suffix),
                    mime=mime,
                    key=f"exp_dl_{key}",
                    type="primary" if key == "report" else "secondary",
                )
                st.caption(f"{len(data):,} bytes")
                id_field("SHA-256", hashlib.sha256(data).hexdigest(), key=f"exp_sha_{key}")
    with st.expander("Will I get the same file twice?"):
        st.markdown(
            "Regenerating a file from the same saved run produces identical bytes. Two separate "
            "runs of the same strategy have different run IDs and timestamps, so their "
            "result.json files differ even though the economic fingerprint matches."
        )
    st.header("What every export carries", anchor=False)
    limitations_list()
