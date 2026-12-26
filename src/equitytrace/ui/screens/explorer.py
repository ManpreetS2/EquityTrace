"""Screen B — financial data explorer with point-in-time as-of selection."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

import pandas as pd  # type: ignore[import-untyped]  # comes with Streamlit
import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from equitytrace.demo.data import PRICE_END, PRICE_START
from equitytrace.demo.service import DemoService, FilingRow, SecurityRow, decision_time
from equitytrace.factors.models import FactorResult
from equitytrace.factors.registry import list_factors
from equitytrace.financials.models import CanonicalValue, FinancialSnapshot
from equitytrace.ui.components import (
    escape_markdown,
    fmt_date,
    fmt_dt,
    fmt_money_m,
    fmt_num,
    hero,
    not_prepared,
    plain,
    status_message,
    table,
    text_table,
    with_code,
)
from equitytrace.ui.dateline import date_line, filings_sentence
from equitytrace.ui.markup import show
from equitytrace.ui.state import company_filings, company_name, lanes_at

DEFAULT_ASOF = date(2024, 3, 20)
# SYBR's FY2023 10-K is accepted 2024-03-14 16:30 Eastern: the cleanest availability example.
EXAMPLE = ("SYBR", date(2024, 3, 13), date(2024, 3, 15), 2023)
_NO_FACT = "No matching facts available at as_of for period"
_CODE = re.compile(r"\b[a-z]+(?:_[a-z]+)+\b")


def _use_example() -> None:
    ticker, before, after, year = EXAMPLE
    st.session_state.update(
        {"ex_ticker": ticker, "cmp_a": before, "cmp_b": after, "cmp_fy": year, "ex_asof": after}
    )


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


def _source_rows(sections: Sequence[dict[str, CanonicalValue]], year: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for section in sections:
        for name, item in section.items():
            if item.value is None:
                continue
            prov = item.provenance
            rows.append(
                {
                    "Line": plain(name),
                    "Fiscal year": year,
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


def render(service: DemoService, top: DeltaGenerator) -> None:
    if not service.status().prepared:
        not_prepared(
            top,
            "What was public about a company?",
            "Any company, any day, and where each number came from.",
            key="ex_goto_overview",
        )
        return

    st.session_state.setdefault("ex_asof", DEFAULT_ASOF)
    st.session_state.setdefault("cmp_a", EXAMPLE[1])
    st.session_state.setdefault("cmp_b", EXAMPLE[2])
    st.session_state.setdefault("cmp_fy", EXAMPLE[3])
    securities = service.securities()
    by_ticker: dict[str, SecurityRow] = {item.ticker: item for item in securities}
    # The headline needs the two choices, and stands above the fields that make them.
    chosen = st.session_state.get("ex_ticker")
    shown = chosen if chosen in by_ticker else next(iter(by_ticker))
    moment = decision_time(st.session_state["ex_asof"])
    lanes = lanes_at(company_filings(service, [shown]), moment)
    title, rest = filings_sentence(lanes, moment)
    name = company_name(by_ticker[shown].issuer_name)
    title = title.replace("of these", f"of {name}'s").replace("the one filing here", "its filing")
    with hero(top, title, rest), st.container(key="et_pick"):
        left, right = st.columns([1.5, 1])
        with left:
            ticker = st.selectbox(
                "Fictional company",
                list(by_ticker),
                format_func=lambda t: f"{t} — {company_name(by_ticker[t].issuer_name)}",
                key="ex_ticker",
            )
        with right:
            day = st.date_input(
                "Show what was public on",
                min_value=PRICE_START,
                max_value=PRICE_END,
                key="ex_asof",
            )
    with top:
        show(date_line(lanes, [moment]))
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
            # Listed years are the ones already public at ``as_of``; no other year is ever read.
            prior = (
                (
                    service.snapshot_view(ticker, year - 1, as_of, with_factors=False).snapshot,
                    labels[year - 1],
                )
                if year - 1 in labels
                else None
            )
            _statements((view.snapshot, labels[year]), prior)
            if prior is None:
                st.caption(f"No annual values for FY{year - 1} are public on this date.")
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


def _sections(snapshot: FinancialSnapshot) -> dict[str, dict[str, CanonicalValue]]:
    return {
        "Income statement": snapshot.income_statement,
        "Balance sheet": snapshot.balance_sheet,
        "Cash flow": snapshot.cash_flow,
        "Calculated from the lines above": snapshot.derived,
    }


def _statement_table(columns: Sequence[str], rows: Sequence[Sequence[str]]) -> None:
    """One statement at full width. Fixed column shares line the statements up with each other."""
    figures = list(range(1, len(columns)))
    share = 30
    frame = pd.DataFrame(
        [[escape_markdown(cell) for cell in row] for row in rows],
        columns=[escape_markdown(name) for name in columns],
    )
    styler = frame.style.set_properties(
        subset=[frame.columns[0]], width=f"{100 - share * len(figures)}%"
    )
    styler = styler.set_properties(
        subset=[frame.columns[n] for n in figures],
        **{"width": f"{share}%", "text-align": "right !important"},
    ).set_table_styles(
        [{"selector": f"th.col{n}", "props": [("text-align", "right !important")]} for n in figures]
    )
    st.table(styler, hide_index=True)


def _public_since(snapshot: FinancialSnapshot, year: str) -> str:
    """When the year's values became public. Several filings: the time of the newest one."""
    times = {
        item.provenance.available_at
        for section in _sections(snapshot).values()
        for item in section.values()
        if item.value is not None and item.provenance.available_at is not None
    }
    if not times:
        return f"No {year} value is public on this date."
    if len(times) == 1:
        return f"Every {year} value below has been public since **{fmt_dt(times.pop())}**."
    return (
        f"The {year} values below come from filings public between {fmt_dt(min(times))} and "
        f"**{fmt_dt(max(times))}**."
    )


def _statements(
    chosen: tuple[FinancialSnapshot, str], prior: tuple[FinancialSnapshot, str] | None
) -> None:
    """The chosen fiscal year, beside the year before it when that was public too."""
    snapshot, year = chosen
    shown = [chosen] if prior is None else [chosen, prior]
    st.markdown("  \n".join(_public_since(*item) for item in shown))
    for title, section in _sections(snapshot).items():
        st.subheader(title, anchor=False)
        parts = [_sections(item)[title] for item, _ in shown]
        rows = [
            [plain(name), *(_value_text(part[name]) for part in parts)]
            for name in section
            if any(part[name].value is not None for part in parts)
        ]
        if rows:
            _statement_table(["Line", *(label for _, label in shown)], rows)
        else:
            st.caption(f"No line of this statement has a value for {year}.")
    current = {k: v for section in _sections(snapshot).values() for k, v in section.items()}
    gaps = [(name, item.missing_reason) for name, item in current.items() if item.value is None]
    _missing(
        gaps,
        f"{len(gaps)} lines have no {year} value, and why",
        "The synthetic filings report only what the demo's measures need. These lines are "
        "Unavailable rather than guessed.",
    )
    if prior is not None:
        earlier = [
            (name, item.missing_reason)
            for section in _sections(prior[0]).values()
            for name, item in section.items()
            if item.value is None and current[name].value is not None
        ]
        _missing(
            earlier,
            f"Lines above without an {prior[1]} value ({len(earlier)}), and why",
            "These lines have a value for the chosen year only.",
        )
    with st.expander("Where each number came from"):
        sources = sorted({number for item, _ in shown for number in item.source_accessions})
        st.markdown(f"Source filings: {', '.join(sources) or 'none'}")
        table(
            [
                row
                for item, label in shown
                for row in _source_rows(list(_sections(item).values()), label)
            ]
        )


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
