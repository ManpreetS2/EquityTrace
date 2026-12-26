"""Screen E — inspect each rebalance decision and its evidence."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

import streamlit as st

from equitytrace.demo.explain import explain_reason
from equitytrace.demo.service import DemoService, FilingRow
from equitytrace.demo.views import DecisionDetail, decision_detail, decision_vs_effective_text
from equitytrace.portfolio.models import BacktestResult, RebalanceRecord, RebalanceStatus
from equitytrace.ui.components import (
    fmt_dt,
    goto_button,
    id_field,
    page_header,
    plain,
    status_badge,
    status_message,
    table,
    with_code,
)
from equitytrace.ui.screens.results import digits_apart
from equitytrace.ui.state import pick_run

# Factor inputs that are not statement lines. Anything unknown is shown by its code name.
_INPUT_WORDS = {
    "accruals": "Accruals",
    "average_total_assets": "Average total assets",
    "beginning_total_assets": "Total assets at the start",
    "ending_total_assets": "Total assets at the end",
    "components_available": "Quality checks available",
    "components_hit": "Quality checks passed",
    "current_duration_days": "Days in this period",
    "prior_duration_days": "Days in the prior period",
    "debt_change_pct": "Debt change relative to prior debt",
    "market_cap": "Market capitalisation",
    "operating_margin": "Operating margin",
    "prior_operating_income": "Prior operating income",
    "prior_operating_margin": "Prior operating margin",
    "prior_revenue": "Prior revenue",
    "prior_total_debt": "Prior total debt",
}


def render(service: DemoService) -> None:
    page_header(
        "Inspect decisions",
        "Why each name was chosen at each rebalance, and the filings behind it.",
    )
    if not service.status().prepared:
        st.info("Load the synthetic demo on the *Overview* screen first.")
        goto_button("Go to Overview", "Overview", key="insp_goto_overview", primary=True)
        return
    result = pick_run(service, key="inspect")
    if result is None:
        return
    with st.container(horizontal=True, vertical_alignment="center"):
        status_badge(result.status.value)
        id_field("Run ID", result.run_id, key="insp_run_id")
    if not result.rebalances:
        status_message(
            "unavailable",
            f"This run has no rebalance records (status {plain(result.status.value)}, reason: "
            f"{with_code(result.failure_reason)}). Nothing was decided, so there is nothing to "
            "inspect.",
        )
        return

    labels = [
        f"#{i + 1} · decided {fmt_dt(r.decision_at)} · {plain(r.status.value)}"
        for i, r in enumerate(result.rebalances)
    ]
    index = st.selectbox(
        "Rebalance", range(len(labels)), format_func=lambda i: labels[i], key="insp_idx"
    )
    rebalance = result.rebalances[index]

    if rebalance.status is not RebalanceStatus.SUCCESS:
        status_message(
            rebalance.status.value,
            f"This rebalance was **{plain(rebalance.status.value).lower()}**: "
            f"{with_code(rebalance.reason)}. {explain_reason(rebalance.reason)}\n\n"
            "The portfolio kept its prior weights and no costs were charged.",
        )
        _timing(rebalance)
        _totals(rebalance)
        return

    detail = decision_detail(rebalance)
    _names(service, detail)
    for note in detail.tie_notes:
        st.warning(note, icon=":material/warning:")
    _timing(rebalance)
    _totals(rebalance)
    _raw(detail)
    _audit(result)


# --------------------------------------------------------------------- names
def _names(service: DemoService, detail: DecisionDetail) -> None:
    st.subheader("Why these names", anchor=False)
    if not detail.evidence:
        st.caption("No signal provenance was stored for this rebalance.")
    ranked_by = dict.fromkeys(
        (item["Factor"], item["Ranking direction"]) for item in detail.evidence
    )
    for factor, direction in ranked_by:
        st.markdown(
            f"Ranked by **{plain(factor)}** (`{factor}`). {plain(direction)}, so rank 1 has the "
            f"{'lowest' if direction == 'lower_is_better' else 'highest'} value."
        )
    chosen = [
        row for row in detail.rows if row["Rank"] is not None or row["Target weight after"] > 0
    ]
    chosen.sort(key=lambda row: (row["Rank"] is None, row["Rank"] or 0, row["Symbol"]))
    left = [row for row in detail.rows if row not in chosen]
    values = [row["Factor value"] for row in chosen if row["Factor value"] is not None]
    digits = digits_apart(values, 4)
    for start in range(0, len(chosen), 3):
        columns = st.columns(3)
        for column, row in zip(columns, chosen[start : start + 3], strict=False):
            with column, st.container(border=True, height="stretch"):
                _name_card(service, detail, row, digits)
    if left:
        st.markdown("**No longer selected**")
        for row in left:
            st.markdown(f"- **{row['Symbol']}** · {_weight(row)}. {_trade(row)}")
    st.caption(
        "The weight before is the drifted weight: the weight just before this rebalance after "
        "returns since the last one. Traded amounts are turnover notional in NAV units, not "
        "shares: EquityTrace models weight transitions and does not create fills, share counts "
        "or prices paid."
    )


def _name_card(
    service: DemoService, detail: DecisionDetail, row: dict[str, Any], digits: int
) -> None:
    symbol = row["Symbol"]
    provenance = detail.provenance.get(symbol, {})
    rank, value = row["Rank"], row["Factor value"]
    st.markdown(f"#### {'No rank' if rank is None else f'#{rank}'} · {symbol}")
    st.markdown(
        f"{plain(provenance.get('factor')) if provenance else 'Factor value'} "
        f"**{'Unavailable' if value is None else _number(value, digits)}** · "
        f"{row['Report period'] or 'period not stored'}"
    )
    st.markdown(f"{_weight(row)}. {_trade(row)}")
    if not provenance:
        return
    st.markdown("**Source filings**")
    _filings(
        service.source_filings(tuple(s for s in detail.source_filings if s[0] == symbol)),
        [accession for name, accession in detail.source_filings if name == symbol],
        detail.rebalance.decision_at,
    )
    st.markdown("**Inputs**")
    inputs = provenance.get("inputs") or {}
    st.markdown(
        "\n".join(f"- {_input_words(name)}: {_exact(inputs[name])}" for name in inputs)
        or "None stored."
    )
    for warning in provenance.get("warnings", []):
        st.markdown(f":material/warning: {with_code(warning)}")


def _filings(filings: Sequence[FilingRow], cited: Sequence[str], decision_at: datetime) -> None:
    """Each cited filing: its form and period, when it became public, and its accession number."""
    lines = []
    for filing in reversed(filings):  # newest first
        in_time = filing.available_at <= decision_at
        period = filing.report_date.isoformat() if filing.report_date else "—"
        lines.append(
            f"- **{filing.form}** for the period to {period}  \n"
            f"  Public {fmt_dt(filing.available_at)}  \n"
            f"  Public by decision? **{'YES' if in_time else 'NO — LEAK'}**  \n"
            f"  `{filing.accession}`"
        )
    found = {filing.accession for filing in filings}
    lines += [
        f"- `{accession}`: this filing is not in the demo database"
        for accession in cited
        if accession not in found
    ]
    st.markdown("\n".join(lines) or "None stored.")


def _input_words(name: str) -> str:
    return _INPUT_WORDS.get(name) or plain(name)


def _number(value: float, digits: int) -> str:
    text = f"{value:,.{digits}f}"
    return text.removesuffix("." + "0" * digits) if abs(value) >= 1000 else text


def _exact(value: Any) -> str:
    """An input exactly as stored, with thousands separators."""
    if value is None:
        return "not available"
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    return f"{value:,}".removesuffix(".0")


def _weight(row: dict[str, Any]) -> str:
    before, after, change = (
        row["Drifted weight before"],
        row["Target weight after"],
        row["Weight change"],
    )
    digits = digits_apart((before, after), 4)
    digits = max(digits, digits_apart((change,), 4)) - 2
    return (
        f"Weight {before:.{digits}%} → **{after:.{digits}%}** ({change * 100:+.{digits}f} points)"
    )


def _trade(row: dict[str, Any]) -> str:
    traded, cost = row["Turnover notional (NAV units)"], row["Allocated cost (NAV)"]
    return (
        f"Traded {traded:.{digits_apart((traded,), 4)}f} NAV, "
        f"cost {cost:.{digits_apart((cost,), 6, most=12)}f} NAV."
    )


# ------------------------------------------------------------- the rebalance
def _timing(rebalance: RebalanceRecord) -> None:
    st.info(
        "**Decision time and effective time are different events.** "
        + decision_vs_effective_text(rebalance),
        icon=":material/schedule:",
    )


def _totals(rebalance: RebalanceRecord) -> None:
    st.subheader("The whole rebalance", anchor=False)
    cost, before, after = rebalance.cost_amount, rebalance.pre_cost_nav, rebalance.post_cost_nav
    cost_digits = digits_apart((cost,), 6, most=12)
    nav_digits = digits_apart((before, after), 6, most=12)
    cells = (
        ("Gross turnover", f"{rebalance.gross_turnover:.4f}"),
        ("Cost (NAV units)", f"{cost:.{cost_digits}f}"),
        ("NAV before cost", f"{before:.{nav_digits}f}"),
        ("NAV after cost", f"{after:.{nav_digits}f}"),
    )
    for column, (label, text) in zip(st.columns(4), cells, strict=True):
        column.metric(label, text, border=True)


def _raw(detail: DecisionDetail) -> None:
    with st.expander("Raw data as stored"):
        table(detail.rows)
        table(detail.evidence, empty="No signal provenance was stored for this rebalance.")
        for symbol, provenance in detail.provenance.items():
            st.markdown(f"**Raw signal provenance for {symbol}**")
            st.json(provenance, expanded=1)


def _audit(result: BacktestResult) -> None:
    if result.audit is None:
        return
    st.caption(
        "Run-level audit: "
        + ("passed" if result.audit.passed else "FAILED — " + "; ".join(result.audit.failures))
    )
