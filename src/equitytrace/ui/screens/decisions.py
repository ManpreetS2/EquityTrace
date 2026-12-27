"""Screen E — inspect each rebalance decision and its evidence."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from equitytrace.demo.explain import explain_reason
from equitytrace.demo.service import DemoService, FilingRow
from equitytrace.demo.views import (
    DecisionDetail,
    decision_detail,
    equity_rows,
)
from equitytrace.portfolio.models import BacktestResult, RebalanceRecord, RebalanceStatus
from equitytrace.ui.components import (
    day_control,
    escape_markdown,
    fmt_dt,
    hero,
    id_field,
    not_prepared,
    plain,
    status_badge,
    status_message,
    table,
    with_code,
)
from equitytrace.ui.dateline import (
    CurvePoint,
    Lane,
    ResultChart,
    curve_points,
    date_line,
    figure_cells,
    filings_sentence,
    line_days,
    pick_cards,
    so_far,
    so_far_figures,
)
from equitytrace.ui.markup import esc, fmt_day, show
from equitytrace.ui.motion import mount
from equitytrace.ui.picks import digits_apart, picks_of, run_lanes
from equitytrace.ui.state import (
    CompanyFilings,
    company_filings,
    decision_index,
    has_result,
    pick_run,
)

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
    "market_cap": "Market capitalization",
    "operating_margin": "Operating margin",
    "prior_operating_income": "Prior operating income",
    "prior_operating_margin": "Prior operating margin",
    "prior_revenue": "Prior revenue",
    "prior_total_debt": "Prior total debt",
}


def render(service: DemoService, top: DeltaGenerator) -> None:
    if not service.status().prepared:
        not_prepared(
            top,
            "What was public when it decided?",
            "Every decision of a saved run, and the filings behind it.",
            key="insp_goto_overview",
        )
        return
    main, foot = top.container(), top.container()
    with foot:
        result = pick_run(service, key="inspect")
    if result is None:
        hero(
            main,
            "What was public when it decided?",
            "Every decision of a saved run, and the filings behind it.",
        )
        return
    if not result.rebalances:
        hero(main, "This run made no decisions.", "It stopped before the first one.")
        _run_line(result)
        status_message(
            "unavailable",
            f"This run has no rebalance records (status {plain(result.status.value)}, reason: "
            f"{with_code(result.failure_reason)}). Nothing was decided, so there is nothing to "
            "inspect.",
        )
        return

    companies = company_filings(service, result.universe or result.request.tickers)
    index = decision_index(result, companies)
    days = [record.decision_at for record in result.rebalances]
    rebalance, decided_at = result.rebalances[index], days[index]
    detail = decision_detail(rebalance)
    by_day = run_lanes(result, companies)
    heads = [_headline(lanes, at) for lanes, at in zip(by_day, days, strict=True)]
    view = f"decisions/{result.run_id}"
    with hero(main, *heads[index], view=view):
        day_control(days, "insp_idx")
    points, chart = saved_curve(result)
    with main, st.container(key="et_linebox"):
        show(date_line(by_day[index], days, index, view))
        mount(
            key="insp_idx",
            view=view,
            index=index,
            heads=heads,
            say=[title for title, _ in heads],
            line=line_days(by_day, days),
            chart=None if chart is None else [chart.day(at) for at in days],
            points=None if chart is None else chart.readings(),
            figures=[
                None if now is None else [(text, bad) for text, _, bad in figure_cells(now)]
                for now in (so_far(points, at) for at in days)
            ],
        )

    if rebalance.status is RebalanceStatus.SUCCESS:
        _picks(service, detail, companies)
    else:
        st.subheader("No new picks on this day", anchor=False)
        status_message(
            rebalance.status.value,
            f"This rebalance was **{plain(rebalance.status.value).lower()}**: "
            f"{with_code(rebalance.reason)}. {explain_reason(rebalance.reason)}\n\n"
            "The portfolio kept its prior weights and no costs were charged.",
        )
    _so_far(points, chart, decided_at, index, view)
    st.header("The decision in full", anchor=False)
    _timing(rebalance)
    _totals(rebalance)
    if rebalance.status is RebalanceStatus.SUCCESS:
        with st.expander("Each company in full: weights, trades, inputs and filing numbers"):
            _names(service, detail)
        _raw(detail)
    with st.expander("Every filing on the date line, as a table"):
        table(
            [
                {
                    "Company": lane.name,
                    "Filing": mark.label,
                    "Public since": fmt_day(mark.at),
                    "Public that day": "Yes" if mark.public else "No, it came later",
                    "Behind a pick": "Yes" if mark.used else "",
                }
                for lane in by_day[index]
                for mark in lane.marks
            ]
        )
    _run_line(result)


def _headline(lanes: Sequence[Lane], at: datetime) -> tuple[str, str]:
    title, rest = filings_sentence(lanes, at)
    return title, f"{rest} Move the day and see what changes."


def saved_curve(result: BacktestResult) -> tuple[list[CurvePoint], ResultChart | None]:
    """The saved result as points and as a chart. Neither exists for a run without a result."""
    if not has_result(result):
        return [], None
    points = curve_points(equity_rows(result), result.request.initial_nav)
    return points, ResultChart(points) if len(points) > 1 else None


def _run_line(result: BacktestResult) -> None:
    """Status, audit and ID of the run on one line."""
    with st.container(key="et_runline", horizontal=True, vertical_alignment="center"):
        status_badge(result.status.value)
        if result.audit is not None and result.audit.passed:
            st.markdown("Run-level audit: passed", width="content")
        id_field("Run ID", result.run_id, key="insp_run_id")
    if result.audit is not None and not result.audit.passed:
        st.error(
            f"Run-level audit: FAILED — {escape_markdown('; '.join(result.audit.failures))}",
            icon=":material/error:",
        )


def _picks(service: DemoService, detail: DecisionDetail, companies: list[CompanyFilings]) -> None:
    st.header("What it held, and the filings behind each pick", anchor=False)
    picks = picks_of(service, detail, companies)
    if picks:
        show(pick_cards(picks))
    else:
        st.markdown("It held no company after this day.")
    names = {ticker: company.name for company in companies for ticker in company.tickers}
    sold = [
        names.get(row["Symbol"], row["Symbol"])
        for row in detail.rows
        if row["Target weight after"] <= 0 < row["Drifted weight before"]
    ]
    if sold:
        st.markdown(f"No longer held: {escape_markdown(', '.join(sold))}.")
    for note in detail.tie_notes:
        st.warning(note, icon=":material/warning:")


def _so_far(
    points: Sequence[CurvePoint], chart: ResultChart | None, at: datetime, index: int, view: str
) -> None:
    """Growth since the start, up to the chosen day, beside the chart."""
    if not points:
        st.caption("This run has no result, so no NAV, return or drawdown is shown.")
        return
    now = so_far(points, at)
    with st.container(key="et_sofar"):
        left, right = st.columns([1, 3.6], gap="large")
        with left:
            st.header("Result so far", anchor=False)
            if now is None:
                st.markdown("The run had not started on this day.")
            else:
                show(so_far_figures(now, index, view))
        with right:
            if chart is not None:
                show(chart.html(at, index, view))
    st.caption(
        "Growth since the start. Solid up to the chosen day, faint after it. The scale fits the "
        "data and does not start at zero value. Every daily value is in a table on *Results*."
    )


# --------------------------------------------------------------------- names
def _names(service: DemoService, detail: DecisionDetail) -> None:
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
            with column, st.container(key=f"et_card_{row['Symbol']}"):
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
        f"{plain(provenance.get('factor')) if provenance else 'Value'} "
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
def _later(gap: timedelta) -> str:
    """``1 day later``, ``3 days later``, ``1 day 2 h later``."""
    minutes = round(gap.total_seconds() / 60)
    days, hours, rest = minutes // 1440, minutes % 1440 // 60, minutes % 60
    parts = [f"{days} {'day' if days == 1 else 'days'}"] if days else []
    parts += [f"{hours} h"] if hours else []
    parts += [f"{rest} min"] if rest or not parts else []
    return f"{' '.join(parts)} later"


def _timing(rebalance: RebalanceRecord) -> None:
    decided, effective = rebalance.decision_at, rebalance.target_effective_at
    st.markdown(
        f"Decided on **{fmt_day(decided)}**, using only what was public by then. The new weights "
        f"take effect on **{fmt_day(effective)}**, {_later(effective - decided)}. Weight changes "
        "are modelled transitions, not broker fills."
    )
    st.caption(
        f"Exact times: decided {fmt_dt(decided)}, in effect {fmt_dt(effective)}. Decision time "
        "and effective time are different events."
    )


def _totals(rebalance: RebalanceRecord) -> None:
    cost, before, after = rebalance.cost_amount, rebalance.pre_cost_nav, rebalance.post_cost_nav
    cost_digits = digits_apart((cost,), 6, most=12)
    nav_digits = digits_apart((before, after), 6, most=12)
    cells = (
        ("Share of the portfolio traded", f"{rebalance.gross_turnover:.4f}", "Gross turnover"),
        ("Trading cost", f"{cost:.{cost_digits}f}", "Cost, in NAV units"),
        ("Value before cost", f"{before:.{nav_digits}f}", "NAV before cost"),
        ("Value after cost", f"{after:.{nav_digits}f}", "NAV after cost"),
    )
    show(
        '<dl class="et-terms">'
        + "".join(
            f"<div><dt>{esc(label)}</dt><dd>{esc(text)}</dd><small>{esc(term)}</small></div>"
            for label, text, term in cells
        )
        + "</dl>"
    )


def _raw(detail: DecisionDetail) -> None:
    with st.expander("Raw data as stored"):
        table(detail.rows)
        table(detail.evidence, empty="No signal provenance was stored for this rebalance.")
        for symbol, provenance in detail.provenance.items():
            st.markdown(f"**Raw signal provenance for {symbol}**")
            st.json(provenance, expanded=1)
