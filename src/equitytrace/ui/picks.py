"""The companies held after a decision, with the figure and the filings behind each one."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import streamlit as st

from equitytrace.demo.service import DemoService, FilingRow
from equitytrace.demo.views import DecisionDetail, decision_detail
from equitytrace.portfolio.models import BacktestResult, RebalanceRecord, RebalanceStatus
from equitytrace.ui.dateline import Lane, Pick, PickFiling, filing_label, signed
from equitytrace.ui.labels import plain
from equitytrace.ui.markup import fmt_day
from equitytrace.ui.state import CompanyFilings, lanes_at

# Measures that are a share of something and read best as a percentage.
_PERCENT = frozenset({"roa", "revenue_growth", "fcf_yield", "accrual_ratio"})


def digits_apart(values: Sequence[float], digits: int, *, most: int = 8) -> int:
    """Decimals needed so that rounding hides no difference between ``values``.

    Different values must print differently and a non-zero value must not print as zero. Values
    that are equal down to ``most`` decimals keep the usual ``digits``.
    """
    exact = {*values, 0.0}
    for count in range(digits, most + 1):
        if len({round(value, count) for value in exact}) == len(exact):
            return count
    return digits


def held_symbols(rebalance: RebalanceRecord) -> list[str]:
    return [item.symbol for item in rebalance.transitions if item.target_weight_after > 0]


def held_after(result: BacktestResult, index: int) -> list[str]:
    """What it held after a decision. A decision that failed kept what the last good one set."""
    for record in reversed(result.rebalances[: index + 1]):
        if record.status is RebalanceStatus.SUCCESS:
            return held_symbols(record)
    return []


def run_lanes(result: BacktestResult, companies: Sequence[CompanyFilings]) -> list[list[Lane]]:
    """The rows of the date line for every decision of a run. Saved runs never change."""
    cache: dict[str, list[list[Lane]]] = st.session_state.setdefault("lanes_cache", {})
    if result.run_id not in cache:
        cache[result.run_id] = [
            lanes_at(
                companies,
                record.decision_at,
                held=(held := held_after(result, index)),
                cited={s for s in decision_detail(record).source_filings if s[0] in held},
            )
            for index, record in enumerate(result.rebalances)
        ]
    return cache[result.run_id]


def _money(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    millions = f"{abs(value) / 1e6:,.1f}".removesuffix(".0")
    return f"{'\N{MINUS SIGN}' if value < 0 else ''}${millions}M"


def _how(factor: str | None, inputs: dict[str, Any]) -> str:
    """The stored inputs of the measure in one line. Empty when they do not read as one."""

    def line(first: str, second: str, words: str) -> str:
        a, b = _money(inputs.get(first)), _money(inputs.get(second))
        return words.format(a, b) if a and b else ""

    if factor == "roa":
        return line("net_income", "average_total_assets", "{} net income ÷ {} average assets")
    if factor == "revenue_growth":
        return line("revenue", "prior_revenue", "{} revenue, {} the year before")
    if factor == "operating_margin_change":
        now, before = inputs.get("operating_margin"), inputs.get("prior_operating_margin")
        if isinstance(now, float) and isinstance(before, float):
            return f"{now:.1%} operating margin, {before:.1%} the year before"
    if factor == "free_cash_flow":
        return line(
            "operating_cash_flow",
            "capital_expenditures",
            "{} operating cash flow, {} capital expenditures",
        )
    return ""


def _value_text(factor: str | None, values: Sequence[float]) -> Callable[[float], str]:
    """One format for all picks, with enough decimals to tell their values apart."""
    if factor in _PERCENT:
        digits = digits_apart(values, 3) - 2
        return lambda value: signed(value, digits).removeprefix("+")
    if factor == "operating_margin_change":
        digits = digits_apart(values, 3) - 2
        return lambda value: signed(value, digits).replace("%", " points")
    if factor == "free_cash_flow":
        return lambda value: _money(value) or "Unavailable"
    digits = digits_apart(values, 4)
    return lambda value: f"{value:,.{digits}f}"


def picks_of(
    service: DemoService,
    detail: DecisionDetail,
    companies: Sequence[CompanyFilings],
    *,
    with_filings: bool = True,
) -> list[Pick]:
    names = {ticker: company.name for company in companies for ticker in company.tickers}
    rows = [row for row in detail.rows if row["Target weight after"] > 0]
    rows.sort(key=lambda row: (row["Rank"] is None, row["Rank"] or 0, row["Symbol"]))
    values = [row["Factor value"] for row in rows if row["Factor value"] is not None]
    weights = [row["Target weight after"] for row in rows]
    weight_digits = digits_apart(weights, 3) - 2
    picks = []
    for row in rows:
        symbol, value = row["Symbol"], row["Factor value"]
        provenance = detail.provenance.get(symbol, {})
        factor = provenance.get("factor")
        picks.append(
            Pick(
                rank=row["Rank"],
                name=names.get(symbol, symbol),
                ticker=symbol,
                weight=f"{row['Target weight after']:.{weight_digits}%}",
                measure=plain(factor) if factor else "Value",
                value="Unavailable" if value is None else _value_text(factor, values)(value),
                how=_how(factor, provenance.get("inputs") or {}),
                filings=_filings(service, detail, symbol) if with_filings else (),
            )
        )
    return picks


def _filings(service: DemoService, detail: DecisionDetail, symbol: str) -> tuple[PickFiling, ...]:
    cited = tuple(source for source in detail.source_filings if source[0] == symbol)
    stored = service.source_filings(cited)
    found = {filing.accession for filing in stored}
    return tuple(_filing(filing, detail) for filing in reversed(stored)) + tuple(
        PickFiling(accession, "not in the demo database", False)
        for _, accession in cited
        if accession not in found
    )


def _filing(filing: FilingRow, detail: DecisionDetail) -> PickFiling:
    in_time = filing.available_at <= detail.rebalance.decision_at
    when = f"public {fmt_day(filing.available_at)}"
    return PickFiling(filing_label(filing), when if in_time else f"NOT PUBLIC YET: {when}", in_time)
