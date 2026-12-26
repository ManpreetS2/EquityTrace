"""Screen C — strategy builder. Validation is pure; only the Run button executes research."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date
from typing import Any

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from equitytrace.demo.explain import explain_reason
from equitytrace.demo.service import DemoService, ValidationOutcome
from equitytrace.factors.registry import get_factor, list_factors
from equitytrace.portfolio.models import BacktestResult, PortfolioBaseline, PortfolioRunStatus
from equitytrace.ui.components import (
    fmt_dt,
    fmt_num,
    goto_button,
    hero,
    id_field,
    not_prepared,
    plain,
    status_label,
    status_message,
    text_table,
    with_code,
)
from equitytrace.ui.state import load_run_cached

SCHEDULES = ("monthly", "quarterly", "explicit")
BENCHMARK_OPTIONS = ("SYNX", "(none)")


def _apply_payload(payload: dict[str, Any]) -> None:
    """Write a strategy payload into the form widgets (runs as a button callback)."""
    st.session_state.update(
        {
            "sb_name": str(payload.get("name", "")),
            "sb_desc": str(payload.get("description") or ""),
            "sb_tickers": [str(t) for t in payload.get("tickers", [])],
            "sb_factor": str(payload.get("factor", "roa")),
            "sb_top_n": int(payload.get("top_n", 3)),
            "sb_baseline": str(payload.get("baseline", "equal_weight")),
            "sb_schedule": str(payload.get("schedule", "monthly")),
            "sb_start": date.fromisoformat(str(payload.get("start_date", "2023-07-03"))),
            "sb_end": date.fromisoformat(str(payload.get("end_date", "2024-12-31"))),
            "sb_explicit": "\n".join(str(d) for d in payload.get("explicit_dates", [])),
            "sb_cost": float(payload.get("cost_bps", 10.0)),
            "sb_nav": float(payload.get("initial_nav", 1.0)),
            "sb_benchmark": str(payload.get("benchmark_symbol") or "(none)"),
            "sb_calendar": str(payload.get("calendar_symbol", "SYNX")),
        }
    )


def _load_preset(service: DemoService) -> None:
    key = st.session_state.get("sb_preset")
    for preset in service.presets():
        if preset.key == key:
            _apply_payload(preset.payload)
            st.session_state["sb_import_error"] = None


def _import_json(service: DemoService) -> None:
    text = str(st.session_state.get("sb_json_text", "")).strip()
    st.session_state["sb_import_error"] = None
    if not text:
        st.session_state["sb_import_error"] = "Paste strategy JSON first."
        return
    try:
        payload = json.loads(text)
    except ValueError as exc:
        st.session_state["sb_import_error"] = f"Not valid JSON: {exc}"
        return
    if not isinstance(payload, dict):
        st.session_state["sb_import_error"] = "Strategy JSON must be an object."
        return
    outcome = service.validate_strategy(payload)
    if not outcome.ok:
        st.session_state["sb_import_error"] = "Invalid strategy: " + "; ".join(outcome.errors)
        return
    _apply_payload(json.loads(outcome.canonical_json or "{}"))


def _bump_epoch() -> None:
    st.session_state["run_epoch"] = int(st.session_state.get("run_epoch", 0)) + 1


def _payload_from_form() -> dict[str, Any]:
    state = st.session_state
    explicit = [
        line.strip() for line in str(state.get("sb_explicit", "")).splitlines() if line.strip()
    ]
    benchmark = state.get("sb_benchmark")
    return {
        "name": state.get("sb_name", ""),
        "description": state.get("sb_desc", ""),
        "tickers": list(state.get("sb_tickers", [])),
        "factor": state.get("sb_factor", "roa"),
        "top_n": state.get("sb_top_n", 3),
        "baseline": state.get("sb_baseline", "equal_weight"),
        "start_date": state.get("sb_start"),
        "end_date": state.get("sb_end"),
        "schedule": state.get("sb_schedule", "monthly"),
        "explicit_dates": explicit if state.get("sb_schedule") == "explicit" else [],
        "calendar_symbol": state.get("sb_calendar", "SYNX"),
        "benchmark_symbol": None if benchmark in (None, "(none)") else benchmark,
        "cost_bps": state.get("sb_cost", 10.0),
        "initial_nav": state.get("sb_nav", 1.0),
        "provider": "twelve_data",
        "adjustment_mode": "all",
    }


def _run_token(outcome: ValidationOutcome) -> str:
    """Stable per (session, exact strategy, epoch): a double click reuses it."""
    session_id = st.session_state.setdefault("session_nonce", uuid.uuid4().hex)
    epoch = int(st.session_state.get("run_epoch", 0))
    raw = f"{session_id}|{epoch}|{outcome.canonical_json}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def render(service: DemoService, top: DeltaGenerator) -> None:
    title = "Set a rule. Test it on what was public."
    lead = "Choose the companies, the measure and the dates. Check the rule, then run it."
    status = service.status()
    if not status.prepared:
        not_prepared(top, title, lead, key="sb_goto_overview")
        return
    hero(top, title, lead)

    presets = service.presets()
    if "sb_name" not in st.session_state:
        _apply_payload(presets[0].payload)
    st.session_state.setdefault("sb_import_error", None)

    st.header("1. Pick a starting point", anchor=False)
    by_key = {p.key: p for p in presets}
    st.selectbox(
        "Preset",
        list(by_key),
        format_func=lambda k: by_key[k].title,
        key="sb_preset",
    )
    chosen = by_key[st.session_state.get("sb_preset", presets[0].key)]
    st.markdown(chosen.summary)
    if chosen.expectation != "success":
        st.caption("Made to end without a result, to show how the engine explains a refusal.")
    st.button("Load preset into the form", on_click=_load_preset, args=(service,), key="sb_load")

    st.header("2. Set the rule", anchor=False)
    _rule_form(status.tickers)
    _extra_settings(service)

    st.header("3. Check and run", anchor=False)
    outcome = service.validate_strategy(_payload_from_form())
    if outcome.ok:
        for warning in outcome.warnings:
            st.warning(warning, icon=":material/warning:")
        status_message(
            "success",
            f"Valid strategy: {plain(str(st.session_state.get('sb_factor')))}, "
            f"**{plain(outcome.ranking_direction).lower()}**. Checking does not run it.",
        )
    else:
        st.error("The strategy is not valid yet:", icon=":material/error:")
        for message in outcome.errors:
            st.markdown(f"- `{message}`")
    run_clicked = st.button("Run backtest", type="primary", disabled=not outcome.ok, key="sb_run")
    st.caption(
        "Only this button starts a backtest; editing a field never does. Pressing it again on "
        "the same unchanged strategy opens the saved run instead of creating a duplicate."
    )
    with st.expander("Run it a second time, download it, or see the technical details"):
        st.markdown(
            "To deliberately create a second run of the same strategy, press *Run again* and then "
            "*Run backtest*."
        )
        st.button("Run again (new run)", on_click=_bump_epoch, key="sb_again")
        st.download_button(
            "Download strategy JSON",
            data=outcome.canonical_json or "",
            file_name="equitytrace-demo-strategy.json",
            mime="application/json",
            disabled=not outcome.ok,
            key="sb_download",
        )
        if outcome.fingerprint:
            id_field("Economic fingerprint", outcome.fingerprint, key="sb_fingerprint")
            st.caption(
                "SHA-256 of the canonical economic request: companies, measure, top N, weights, "
                "dates, schedule, costs, NAV, benchmark and provider. Name, description, run "
                "ID and timestamps are excluded, so the same economics always match."
            )
        if outcome.canonical_json:
            st.markdown("**Canonical JSON**")
            st.code(outcome.canonical_json, language="json", wrap_lines=True)

    if run_clicked and outcome.ok and outcome.strategy is not None:
        try:
            with st.spinner("Running the real backtest engine…"):
                result = service.run_strategy(outcome.strategy, token=_run_token(outcome))
        except Exception as exc:
            st.error(f"The run could not be completed: {type(exc).__name__}: {exc}")
        else:
            st.session_state["selected_run_id"] = result.run_id
            st.session_state.setdefault("run_cache", {})[result.run_id] = result
            st.session_state["last_run_id"] = result.run_id

    last = st.session_state.get("last_run_id")
    if last:
        shown = load_run_cached(service, last)
        if shown is not None:
            _show_outcome(service, shown)


def _rule_form(tickers: tuple[str, ...]) -> None:
    """The settings that make the rule. Everything else is in ``_extra_settings``."""
    st.text_input("Strategy name", key="sb_name", max_chars=120)
    st.multiselect(
        "Companies to choose from",
        options=list(tickers),
        key="sb_tickers",
        accept_new_options=True,
        help="Type a ticker to add one that is not listed. SYGA and SYGB are two classes of one "
        "issuer. Selecting both is refused.",
    )
    left, right = st.columns(2)
    with left:
        st.selectbox("Rank companies by", list_factors(), format_func=plain, key="sb_factor")
        factor = str(st.session_state.get("sb_factor"))
        try:
            direction = plain(get_factor(factor).ranking_direction)
        except Exception:  # unknown factor cannot happen via the selectbox
            direction = "Ranking direction unavailable"
        st.caption(f"{direction}. {with_code(factor)}")
        st.selectbox(
            "Weights",
            [item.value for item in PortfolioBaseline],
            format_func=plain,
            key="sb_baseline",
            help="Inverse-volatility and minimum-variance need 253 aligned closes; there is "
            "no silent fallback to another method.",
        )
    with right:
        st.number_input(
            "How many to hold (top N)", min_value=0, max_value=20, step=1, key="sb_top_n"
        )
        st.caption("The best-ranked companies, exactly this many.")
        st.selectbox("How often to choose again", SCHEDULES, format_func=plain, key="sb_schedule")
    if st.session_state.get("sb_schedule") == "explicit":
        st.text_area(
            "Decision dates (YYYY-MM-DD, one per line)", key="sb_explicit", height="content"
        )
    start, end = st.columns(2)
    with start:
        st.date_input(
            "Start date",
            min_value=date(2000, 1, 1),
            max_value=date(2035, 12, 31),
            key="sb_start",
        )
    with end:
        st.date_input(
            "End date", min_value=date(2000, 1, 1), max_value=date(2035, 12, 31), key="sb_end"
        )


def _extra_settings(service: DemoService) -> None:
    with st.expander("More settings: costs, benchmark, starting value, description"):
        left, right = st.columns(2)
        with left:
            st.number_input(
                "Transaction cost (basis points of turnover)",
                min_value=0.0,
                step=1.0,
                key="sb_cost",
            )
            st.selectbox("Benchmark", BENCHMARK_OPTIONS, key="sb_benchmark")
        with right:
            st.number_input(
                "Starting value (NAV)", min_value=0.0, step=0.5, key="sb_nav", format="%.4f"
            )
            st.selectbox("Trading calendar", ["SYNX"], key="sb_calendar")
        st.text_area("Description", key="sb_desc", max_chars=500, height="content")
    with st.expander("Load a strategy from JSON"):
        st.text_area("Strategy JSON", key="sb_json_text", height=140)
        st.button(
            "Load JSON into the form", on_click=_import_json, args=(service,), key="sb_import"
        )
    # Outside the fold, so that a refused import is always seen.
    if st.session_state.get("sb_import_error"):
        st.error(st.session_state["sb_import_error"], icon=":material/error:")


def _show_outcome(service: DemoService, result: BacktestResult) -> None:
    st.header("Last run", anchor=False)
    status, reason = result.status, result.failure_reason
    if status is PortfolioRunStatus.SUCCESS:
        text = (
            f"Research status {status_label(status.value)} · final NAV "
            f"{fmt_num(result.final_nav)} (hypothetical, synthetic)."
        )
    elif status is PortfolioRunStatus.UNAVAILABLE:
        text = (
            f"Research status {status_label(status.value)} — {with_code(reason)}. No performance "
            "exists for this configuration."
        )
    else:
        text = (
            f"Research status {status_label(status.value)} — {with_code(reason)}. "
            "No performance is shown."
        )
    status_message(status.value, text)
    if status is not PortfolioRunStatus.SUCCESS:
        st.markdown(explain_reason(reason))
    if status is PortfolioRunStatus.UNAVAILABLE:
        probe = service.probe_availability(result.request)
        if probe.note:
            st.caption(probe.note)
        if probe.rows:
            st.caption(
                "Which companies had a usable value at the first decision "
                f"({fmt_dt(probe.probe_time)}):"
            )
            text_table(
                ["Company", "Usable", "Detail"],
                [[t, "Yes" if ok else "No", why] for t, ok, why in probe.rows],
            )
    with st.container(horizontal=True):
        goto_button("Open results", "Results", key="sb_open_results")
        goto_button("See the decisions", "Inspect decisions", key="sb_open_inspect")
    id_field("Run ID", result.run_id, key="sb_run_id")
