"""Screen B — financial data explorer with point-in-time as-of selection."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

import streamlit as st

from equitytrace.demo.data import PRICE_END, PRICE_START
from equitytrace.demo.service import DemoService, FilingRow, SecurityRow, decision_time
from equitytrace.factors.models import FactorResult
from equitytrace.factors.registry import list_factors
from equitytrace.financials.models import CanonicalValue, FinancialSnapshot
from equitytrace.ui.components import (
    fmt_date,
    fmt_dt,
    fmt_money_m,
    fmt_num,
    goto_button,
    page_header,
    plain,
    status_message,
    table,
    with_code,
)

DEFAULT_ASOF = date(2024, 3, 20)
# SYBR's FY2023 10-K is accepted 2024-03-14 16:30 Eastern: the cleanest availability example.
EXAMPLE = ("SYBR", date(2024, 3, 13), date(2024, 3, 15), 2023)
_NO_FACT = "No matching facts available at as_of for period"
_CODE = re.compile(r"\b[a-z]+(?:_[a-z]+)+\b")
_MARKDOWN = re.compile(r"([\\`*_{}\[\]<>|$~:#])")


def _use_example() -> None:
    ticker, before, after, year = EXAMPLE
    st.session_state.update(
        {"ex_ticker": ticker, "cmp_a": before, "cmp_b": after, "cmp_fy": year, "ex_asof": after}
    )


def text_table(columns: Sequence[str], rows: Sequence[Sequence[str]], *, figures: int = 0) -> None:
    """A short table as plain text: cells wrap instead of being cut off.

    The last ``figures`` columns are aligned right. Every cell is escaped, so it is shown as data.
    """

    def line(cells: Sequence[str]) -> str:
        return "| " + " | ".join(_MARKDOWN.sub(r"\\\1", cell) for cell in cells) + " |"

    left = len(columns) - figures
    rule = "|" + "|".join([":--"] * left + ["--:"] * figures) + "|"
    st.markdown("\n".join([line(columns), rule, *(line(row) for row in rows)]))


def _value_text(item: CanonicalValue) -> str:
    if item.value is None:
        return "Unavailable"
    if item.unit == "USD":
        return fmt_money_m(item.value)
    return fmt_num(item.value, 4)


def _number(value: float) -> str:
    """Up to six decimals, without trailing zeros."""
    return f"{value:,.6f}".rstrip("0").rstrip(".")


def _reason(text: str | None) -> str:
    """A recorded reason with its code names in plain words."""
    if not text:
        return "No reason recorded"
    if text == _NO_FACT:
        return "No matching fact for this fiscal year in the filings public on this date"
    return _CODE.sub(lambda m: plain(m[0]).lower() if plain(m[0]) != m[0] else m[0], text)


def _source_rows(sections: Sequence[dict[str, CanonicalValue]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for section in sections:
        for name, item in section.items():
            if item.value is None:
                continue
            prov = item.provenance
            rows.append(
                {
                    "Line": plain(name),
                    "Value": _value_text(item),
                    "Public since": fmt_dt(prov.available_at),
                    "Filing": prov.accession_number or "—",
                    "Form": prov.form or "—",
                    "Filed": fmt_date(prov.filing_date),
                    "Period": (
                        f"{prov.period_start or '…'} → {prov.period_end}"
                        if prov.period_end
                        else "—"
                    ),
                    "Reported as": prov.source_concept or "—",
                    "Calculated from": (prov.derivation or "yes") if prov.is_derived else "—",
                    "Notes": ", ".join(item.warnings),
                    "Code name": name,
                }
            )
    return rows


def _missing(items: Sequence[tuple[str, str | None]], title: str, intro: str) -> None:
    """Names without a value, folded, listed under the reason they share."""
    if not items:
        return
    by_reason: dict[str, list[str]] = {}
    for name, reason in items:
        by_reason.setdefault(_reason(reason), []).append(plain(name))
    with st.expander(title):
        st.markdown(intro)
        for reason, names in by_reason.items():
            st.markdown(f"- **{reason}:** {', '.join(names)}")


def _public_panel(ticker: str, day: date, as_of: datetime, filings: Sequence[FilingRow]) -> None:
    """What the chosen date means: which filings count, and which do not yet."""
    public = [f for f in filings if f.public_at_as_of]
    later = [f for f in filings if not f.public_at_as_of]
    lines = [
        f"**On {day.isoformat()}, {len(public)} of {ticker}'s {len(filings)} filings "
        "were public.** The statements and measures below use only those."
    ]
    if public:
        newest = public[-1]
        lines.append(
            f"- Newest: {newest.form} for the period ended {fmt_date(newest.report_date)}, "
            f"public since {fmt_dt(newest.available_at)}"
        )
    if later:
        following = later[0]
        lines.append(
            f"- Not public yet, so not used: {following.form} for the period ended "
            f"{fmt_date(following.report_date)}, public from {fmt_dt(following.available_at)}"
        )
    status_message("success" if public else "unavailable", "\n".join(lines))
    st.caption(
        f"The date counts at 16:15 Eastern ({fmt_dt(as_of)}), when the engine takes its decisions."
    )


def render(service: DemoService) -> None:
    page_header(
        "Data explorer",
        "What was public about a company on any date, and where each number came from.",
    )
    if not service.status().prepared:
        st.info("Load the synthetic demo on the *Overview* screen first.")
        goto_button("Go to Overview", "Overview", key="ex_goto_overview", primary=True)
        return

    st.session_state.setdefault("ex_asof", DEFAULT_ASOF)
    st.session_state.setdefault("cmp_a", EXAMPLE[1])
    st.session_state.setdefault("cmp_b", EXAMPLE[2])
    st.session_state.setdefault("cmp_fy", EXAMPLE[3])
    securities = service.securities()
    by_ticker: dict[str, SecurityRow] = {item.ticker: item for item in securities}
    left, right = st.columns([2, 1])
    with left:
        ticker = st.selectbox(
            "Fictional company",
            list(by_ticker),
            format_func=lambda t: f"{t} — {by_ticker[t].issuer_name}",
            key="ex_ticker",
        )
    with right:
        day = st.date_input(
            "Show what was public on",
            min_value=PRICE_START,
            max_value=PRICE_END,
            key="ex_asof",
        )
    as_of = decision_time(day)
    row = by_ticker[ticker]
    filings = service.filings(ticker, as_of)
    _public_panel(ticker, day, as_of, filings)
    securities_word = "security" if row.securities_for_issuer == 1 else "securities"
    st.caption(
        f"{service.company_story(ticker) or ''} Issuer CIK {row.cik} (fictional range), "
        f"{row.securities_for_issuer} {securities_word}."
    )
    if row.securities_for_issuer > 1:
        st.warning(
            "This issuer has more than one share class. Fundamentals are issuer-level, so a "
            "strategy cannot hold two classes of it; the engine will refuse rather than choose.",
            icon=":material/content_copy:",
        )

    tabs = st.tabs(["Statements", "Measures", "Filings", "Compare companies", "Compare two dates"])
    periods = service.available_periods(ticker, as_of)
    with tabs[0]:
        if periods:
            labels = {p.fiscal_year: p.label() for p in periods}
            year = st.selectbox(
                "Fiscal year (newest public first)",
                list(labels),
                format_func=lambda y: labels[y],
                key="ex_period",
            )
            view = service.snapshot_view(ticker, year, as_of)
            _statements(view.snapshot, labels[year])
        else:
            st.warning(
                f"No annual report from {ticker} is public as of {fmt_dt(as_of)}, so no "
                "statement values exist yet. Move the date later.",
                icon=":material/hourglass_empty:",
            )
    with tabs[1]:
        if periods:
            _measures(view.factors, labels[year])
        else:
            st.info("Measures appear once an annual report is public.")
    with tabs[2]:
        _filings(filings, day)
    with tabs[3]:
        _cross_section(service, securities, day, as_of)
    with tabs[4]:
        _comparison(service, ticker)


def _statements(snapshot: FinancialSnapshot, year: str) -> None:
    sections = (
        ("Income statement", snapshot.income_statement),
        ("Balance sheet", snapshot.balance_sheet),
        ("Cash flow", snapshot.cash_flow),
        ("Calculated from the lines above", snapshot.derived),
    )
    # One filing usually gives every line. Its time is then said once instead of on every line.
    times = {
        item.provenance.available_at
        for _, section in sections
        for item in section.values()
        if item.value is not None
    }
    shared = len(times) == 1
    if shared:
        st.markdown(f"Every value below has been public since **{fmt_dt(times.pop())}**.")
    for title, section in sections:
        st.subheader(title, anchor=False)
        present = {name: item for name, item in section.items() if item.value is not None}
        if present:
            rows = [
                [plain(name), _value_text(item), fmt_dt(item.provenance.available_at)]
                for name, item in present.items()
            ]
            if shared:
                text_table(["Line", year], [row[:2] for row in rows], figures=1)
            else:
                text_table(["Line", year, "Public since"], rows, figures=2)
        else:
            st.caption(f"No line of this statement has a value for {year}.")
    contents = [section for _, section in sections]
    gaps = [
        (name, item.missing_reason)
        for section in contents
        for name, item in section.items()
        if item.value is None
    ]
    _missing(
        gaps,
        f"{len(gaps)} lines have no value, and why",
        "The synthetic filings report only what the demo's measures need. These lines are "
        "Unavailable rather than guessed.",
    )
    with st.expander("Where each number came from"):
        st.markdown(f"Source filings: {', '.join(snapshot.source_accessions) or 'none'}")
        table(_source_rows(contents))


def _measures(factors: Sequence[FactorResult], year: str) -> None:
    st.markdown(
        f"The numbers a strategy can rank companies by, for {year} and using only what was "
        "public on the chosen date."
    )
    usable = [item for item in factors if item.valid and item.value is not None]
    if usable:
        text_table(
            ["Measure", "Better when", "Value"],
            [
                [
                    plain(item.factor),
                    plain(item.ranking_direction).removesuffix(" is better"),
                    _number(item.value),
                ]
                for item in usable
                if item.value is not None
            ],
            figures=1,
        )
    else:
        st.caption("No measure has a value on this date.")
    noted = [item for item in usable if item.warnings]
    if noted:
        st.markdown("**Notes from the engine**")
        for item in noted:
            codes = ", ".join(f"`{code}`" for code in item.warnings)
            st.markdown(f"- {plain(item.factor)}: {codes}")
    gaps = [(f.factor, f.unavailable_reason) for f in factors if f not in usable]
    _missing(
        gaps,
        f"{len(gaps)} measures are unavailable, and why",
        "Valuation measures need market capitalization from raw prices and share counts. The "
        "demo has neither, so they are Unavailable by design.",
    )
    with st.expander("Inputs and source filings of every measure"):
        table(
            [
                {
                    "Measure": plain(item.factor),
                    "Value": None if item.value is None else round(item.value, 6),
                    "Status": "valid" if item.valid else "UNAVAILABLE",
                    "Inputs": json.dumps(item.inputs, sort_keys=True),
                    "Source filings": ", ".join(item.source_filings),
                    "Warnings": ", ".join(item.warnings),
                    "Why unavailable": item.unavailable_reason or "",
                    "Code name": item.factor,
                }
                for item in factors
            ]
        )


def _filings(filings: Sequence[FilingRow], day: date) -> None:
    st.markdown(
        "A filing can be used only from the moment it became public, after it was accepted. "
        "The period it covers ended long before that."
    )
    if not filings:
        st.caption("No filings are stored for this company.")
        return
    text_table(
        ["Form", "Period ended", "Public since", f"Public on {day.isoformat()}?"],
        [
            [
                f.form,
                fmt_date(f.report_date),
                fmt_dt(f.available_at),
                "Yes" if f.public_at_as_of else "Not yet",
            ]
            for f in filings
        ],
    )
    with st.expander("Filing numbers and sources"):
        table(
            [
                {
                    "Filing": f.accession,
                    "Form": f.form,
                    "Filed": f.filing_date.isoformat(),
                    "Source": f.source_url or "",
                }
                for f in filings
            ]
        )


def _cross_section(
    service: DemoService, securities: Sequence[SecurityRow], day: date, as_of: datetime
) -> None:
    factors = list_factors()
    factor = st.selectbox(
        "Rank by", factors, index=factors.index("roa"), format_func=plain, key="ex_factor"
    )
    singles = [s.ticker for s in securities if s.securities_for_issuer == 1 or s.is_primary]
    ranked = service.ranking_at(singles, factor, as_of)
    st.markdown(
        f"{with_code(factor)} on {day.isoformat()}. Each company uses its own newest public "
        "annual report, exactly as the backtest does."
    )
    placed = [(r.rank, r.ticker, r.result) for r in ranked if r.result is not None]
    if placed:
        st.caption(plain(placed[0][2].ranking_direction))
        text_table(
            ["Rank", "Company", "Fiscal year", "Value"],
            [
                [
                    "—" if rank is None else str(rank),
                    ticker,
                    result.period.label(),
                    "—" if result.value is None else _number(result.value),
                ]
                for rank, ticker, result in placed
            ],
            figures=1,
        )
    else:
        st.info("No company has a usable value for this measure on this date.")
    left_out = [r for r in ranked if r.result is None]
    if left_out:
        st.markdown("**Not ranked, because no value could be used**")
        for item in left_out:
            st.markdown(f"- {item.ticker}: {_reason(item.reason)}")


def _comparison(service: DemoService, ticker: str) -> None:
    st.markdown(
        "See the same statement on two dates and watch a filing become public. Example: SYBR's "
        "FY2023 10-K is accepted on 2024-03-14 after the close."
    )
    st.button("Use the SYBR example", on_click=_use_example, key="cmp_example")
    col_a, col_b, col_y = st.columns(3)
    with col_a:
        day_a = st.date_input("First date", min_value=PRICE_START, max_value=PRICE_END, key="cmp_a")
    with col_b:
        day_b = st.date_input(
            "Second date", min_value=PRICE_START, max_value=PRICE_END, key="cmp_b"
        )
    with col_y:
        year = st.selectbox("Fiscal year", [2023, 2022, 2021], key="cmp_fy")
    snap_a = service.snapshot_view(ticker, year, decision_time(day_a), with_factors=False).snapshot
    snap_b = service.snapshot_view(ticker, year, decision_time(day_b), with_factors=False).snapshot
    lines = [
        (name, section_a[name], item_b)
        for section_a, section_b in (
            (snap_a.income_statement, snap_b.income_statement),
            (snap_a.balance_sheet, snap_b.balance_sheet),
            (snap_a.cash_flow, snap_b.cash_flow),
        )
        for name, item_b in section_b.items()
        if section_a[name].value is not None or item_b.value is not None
    ]
    if not lines:
        st.info(f"No FY{year} values are public at either date for {ticker}.")
        return
    new = [item_b for _, item_a, item_b in lines if item_a.value is None]
    if new:
        sources = dict.fromkeys(
            f"`{item.provenance.accession_number}`, public since "
            f"{fmt_dt(item.provenance.available_at)}"
            for item in new
        )
        status_message(
            "success",
            f"**{len(new)} of {len(lines)} lines became public between the two dates**, in "
            f"filing {'; '.join(sources)}.",
        )
    else:
        st.info("No line became public between the two dates.", icon=":material/info:")
    text_table(
        [f"{ticker}, FY{year}", f"On {day_a.isoformat()}", f"On {day_b.isoformat()}"],
        [[plain(name), _value_text(a), _value_text(b)] for name, a, b in lines],
        figures=2,
    )
