"""Screen D — results of a saved run, read from persistence only."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from equitytrace.demo.explain import METRIC_HELP, WARNING_TEXT, explain_reason
from equitytrace.demo.service import DemoService
from equitytrace.demo.views import (
    allocation_rows,
    drawdown_points,
    equity_rows,
    metric_cells,
    rebalance_summary_rows,
)
from equitytrace.factors.registry import UnknownFactorError, get_factor
from equitytrace.portfolio.models import BacktestResult, PortfolioRunStatus
from equitytrace.strategy.models import fingerprint_request
from equitytrace.ui.components import (
    day_control,
    goto_button,
    hero,
    hypothetical_notice,
    id_field,
    metric_grid,
    not_prepared,
    plain,
    status_badge,
    status_label,
    status_message,
    table,
    with_code,
)
from equitytrace.ui.dateline import CurvePoint, signed, so_far
from equitytrace.ui.markup import fmt_day, show
from equitytrace.ui.motion import mount
from equitytrace.ui.picks import digits_apart
from equitytrace.ui.screens.decisions import saved_curve
from equitytrace.ui.state import company_filings, decision_index, has_result, pick_run
from equitytrace.ui.theme import muted_text

HEADLINE = ("total_return", "final_nav", "max_drawdown", "sharpe_ratio")
# The first chart colour of the theme in use, so that it fits both light and dark.
_STRATEGY = {"datum": "Strategy", "type": "nominal", "legend": None}

# Each date is a calendar day without a time. Reading it as UTC keeps it on that day in every
# time zone. January shows its year, the first tick shows month and year, the rest the month.
_DATE_AXIS: dict[str, Any] = {
    "field": "date",
    "type": "temporal",
    "timeUnit": "utcyearmonthdate",
    "title": None,
    "axis": {
        "grid": False,
        "tickCount": {"expr": "width < 420 ? 4 : 8"},
        "labelExpr": (
            "utcmonth(datum.value) === 0 ? utcFormat(datum.value, '%Y') : datum.index === 0 ? "
            "[utcFormat(datum.value, '%b'), utcFormat(datum.value, '%Y')] : "
            "utcFormat(datum.value, '%b')"
        ),
        "labelOverlap": True,
    },
}


# ------------------------------------------------------------------- numbers
def benchmark_sentence(result: BacktestResult) -> str:
    """One plain sentence on the run against its benchmark, from saved values only."""
    symbol = result.request.benchmark_symbol
    if not symbol:
        return "This run has no benchmark, so there is nothing to compare it with."
    if result.metrics is None or result.metrics.total_return is None or not result.equity:
        return "This run has no total return, so it cannot be compared with its benchmark."
    last = result.equity[-1].benchmark_nav
    if last is None:
        return (
            f"The benchmark `{symbol}` has no value at the end of this run, so the two cannot be "
            "compared."
        )
    own = result.metrics.total_return
    other = last / result.request.initial_nav - 1.0
    # The two returns are printed in percent, so two decimals there are four here.
    digits = digits_apart((own, other), 4, most=12) - 2
    if abs(own - other) < 1e-12:
        return (
            f"The portfolio finished **level with its benchmark** `{symbol}`: both returned "
            f"{own:+.{digits}%}."
        )
    word = "ahead of" if own > other else "behind"
    return (
        f"The portfolio finished **{word} its benchmark**: it returned **{own:+.{digits}%}**, "
        f"`{symbol}` returned **{other:+.{digits}%}**."
    )


# -------------------------------------------------------------------- charts
def _end_labels(labels: list[tuple[float, str]]) -> dict[str, Any]:
    """Names at the right end of the lines, drawn as a second axis so they use the text colour."""
    names = json.dumps([name for _, name in labels])
    values = [value for value, _ in labels]
    return {
        "orient": "right",
        "values": values,
        "labelExpr": f"{names}[indexof({json.dumps(values)}, datum.value)]",
        "labelOverlap": False,
        "labelPadding": 8,
        "labelLimit": 0,
        "minExtent": 92,
        "grid": False,
        "ticks": False,
        "domain": False,
        "title": None,
    }


def _crosshair(series: str, value: str, shown: list[tuple[str, str, str]]) -> dict[str, Any]:
    """A vertical line that follows the pointer and lists every value of that day."""
    return {
        "transform": [{"pivot": series, "value": value, "groupby": ["date"]}],
        "params": [
            {
                "name": "day",
                "select": {
                    "type": "point",
                    "encodings": ["x"],
                    "nearest": True,
                    "on": "pointerover",
                    "clear": "pointerout",
                },
            }
        ],
        "mark": {"type": "rule", "strokeWidth": 1},
        "encoding": {
            "opacity": {"condition": {"param": "day", "empty": False, "value": 1}, "value": 0},
            "tooltip": [
                {
                    "field": "date",
                    "type": "temporal",
                    "timeUnit": "utcyearmonthdate",
                    "title": "Date",
                },
                *(
                    {"field": field, "type": "quantitative", "title": title, "format": style}
                    for field, title, style in shown
                ),
            ],
        },
    }


def drawdown_figure(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Drawdown in the portfolio's colour, with its lowest point named."""
    data = drawdown_points(rows)
    lowest = min(data, key=lambda row: row["drawdown"])
    drawdown = {"field": "drawdown", "type": "quantitative"}
    left = {**drawdown, "title": "Below the peak"}
    # "~%" prints every tick in full: 2.5% does not become 3%.
    layer: list[dict[str, Any]] = [
        {
            "mark": {
                "type": "area",
                "opacity": 0.15,
                "line": {"strokeWidth": 2, "opacity": 1},
            },
            "encoding": {
                "color": _STRATEGY,
                "y": {**left, "axis": {"format": "~%", "tickCount": 4}},
            },
        }
    ]
    if lowest["drawdown"] < 0:
        digits = digits_apart([lowest["drawdown"]], 4) - 2
        name = f"Low {lowest['drawdown']:.{digits}%}"
        layer.append(
            {
                "data": {"values": [lowest]},
                "mark": {
                    "type": "point",
                    "filled": True,
                    "size": 70,
                    "opacity": 1,
                },
                "encoding": {
                    "color": _STRATEGY,
                    "y": {**drawdown, "axis": _end_labels([(lowest["drawdown"], name)])},
                },
            }
        )
    layer.append(
        {
            **_crosshair("series", "drawdown", [("drawdown", "Drawdown", ".2%")]),
            "transform": [],
        }
    )
    spec = {
        "height": 200,
        "encoding": {"x": _DATE_AXIS},
        "layer": layer,
        "resolve": {"axis": {"y": "independent"}},
    }
    return data, spec


def allocation_figure(
    allocations: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """One row per company, one bar per rebalance; the bar's height is the target weight.

    Rows name the companies directly, so no colour stands for a company and any number of them
    stays readable. All bars belong to the portfolio and carry its colour.
    """
    symbols = sorted({row["symbol"] for row in allocations})
    sessions = sorted({row["effective"] for row in allocations})
    tallest = max(row["target_weight"] for row in allocations)
    data = [
        {
            **row,
            "bottom": symbols.index(row["symbol"]) + 0.92,
            "top": symbols.index(row["symbol"]) + 0.92 - 0.8 * row["target_weight"] / tallest,
        }
        for row in allocations
    ]
    first_of_year = [
        day for i, day in enumerate(sessions) if i == 0 or day[:4] != sessions[i - 1][:4]
    ]
    spec: dict[str, Any] = {
        "height": 44 * len(symbols),
        "mark": {
            "type": "bar",
            "size": {"expr": "min(24, 0.8 * bandwidth('x'))"},
            "cornerRadiusTopLeft": 3,
            "cornerRadiusTopRight": 3,
        },
        "encoding": {
            "color": _STRATEGY,
            "x": {
                "field": "effective",
                "type": "ordinal",
                "title": None,
                "scale": {"domain": sessions},
                "axis": {
                    "values": first_of_year,
                    "labelExpr": "slice(datum.value, 0, 4)",
                    "labelAngle": 0,
                    "labelOverlap": True,
                },
            },
            "y": {
                "field": "top",
                "type": "quantitative",
                "title": None,
                "scale": {"domain": [len(symbols), 0], "nice": False, "zero": False},
                "axis": {
                    "values": [i + 0.92 for i in range(len(symbols))],
                    "labelExpr": f"{json.dumps(symbols)}[floor(datum.value)]",
                    "labelBaseline": "bottom",
                    "ticks": False,
                    "domain": False,
                },
            },
            "y2": {"field": "bottom"},
            "tooltip": [
                {"field": "effective", "type": "nominal", "title": "Takes effect"},
                {"field": "symbol", "type": "nominal", "title": "Company"},
                {
                    "field": "target_weight",
                    "type": "quantitative",
                    "format": ".2%",
                    "title": "Target weight",
                },
            ],
        },
    }
    return data, spec


# -------------------------------------------------------------------- screen
def render(service: DemoService, top: DeltaGenerator) -> None:
    title, lead = "How did it turn out?", "A saved run, read back exactly as it was saved."
    if not service.status().prepared:
        not_prepared(top, title, lead, key="res_goto_overview")
        return
    main, foot = top.container(), top.container()
    with foot:
        result = pick_run(service, key="results")
    if result is None:
        with hero(main, title, lead):
            goto_button("Build a strategy", "Strategy builder", key="res_goto_strategy")
        return

    if not has_result(result):
        hero(main, "This run has no result.", "It stopped, and says why, instead of guessing.")
        run_header(result)
        st.caption("Failed and unavailable runs never display NAV, return or drawdown figures.")
        hypothetical_notice()
        _warnings(result)
        _run_details(service, result)
        return

    _result_line(service, main, result)
    st.header("The whole run", anchor=False)
    run_header(result)
    st.markdown(benchmark_sentence(result))
    cells = {cell.key: cell for cell in metric_cells(result)}
    metric_grid([cells[key] for key in HEADLINE], columns=4)
    with st.expander("More numbers: yearly return, volatility, turnover and costs"):
        metric_grid([cell for key, cell in cells.items() if key not in HEADLINE])
    hypothetical_notice()

    _charts(result)
    st.header("Every decision", anchor=False)
    _rebalances(result)
    goto_button("See the filings behind each decision", "Inspect decisions", key="res_goto_inspect")
    _warnings(result)
    st.header("Details", anchor=False)
    with st.expander("Metric definitions and units"):
        for name, text in METRIC_HELP.items():
            st.markdown(f"- **{name.replace('_', ' ')}** - {text}")
        st.markdown(
            "- Returns and drawdowns are fractions shown as percentages; NAV is in units of "
            "the initial NAV; costs are in NAV units."
        )
    _run_details(service, result)


def day_sentence(point: CurvePoint | None, at: datetime) -> tuple[str, str]:
    """The headline of the result up to a day, and the two figures behind it."""
    day = fmt_day(at)
    if point is None:
        return f"On {day}, the run had not started.", "Move the day later to see its result."
    own = signed(point.strategy)
    if point.benchmark is None:
        return f"On {day}, the strategy stood at {own}.", "It has no benchmark to compare with."
    other, gap = signed(point.benchmark), (point.strategy - point.benchmark) * 100
    figures = f"Strategy {own} after costs, benchmark {other}, both since the start."
    if not round(gap, 1):
        return f"On {day}, it was level with its benchmark.", figures
    word = "ahead of" if gap > 0 else "behind"
    points = "point" if f"{abs(gap):.1f}" == "1.0" else "points"
    return f"On {day}, it was {abs(gap):.1f} {points} {word} its benchmark.", figures


def _result_line(service: DemoService, main: DeltaGenerator, result: BacktestResult) -> None:
    """The date line of this screen: the result, cut at the chosen decision day."""
    points, chart = saved_curve(result)
    days, index = [points[-1].at], 0
    if result.rebalances:
        days = [record.decision_at for record in result.rebalances]
        companies = company_filings(service, result.universe or result.request.tickers)
        index = decision_index(result, companies)
    heads = [day_sentence(so_far(points, at), at) for at in days]
    view = f"results/{result.run_id}"
    with hero(main, *heads[index], view=view):
        day_control(days, "insp_idx")
    if chart is None:
        return
    with main, st.container(key="et_linebox"):
        show(chart.html(days[index], index, view))
        mount(
            key="insp_idx",
            view=view,
            index=index,
            heads=heads,
            say=[f"{title} {figures}" for title, figures in heads],
            chart=[chart.day(at) for at in days],
            points=chart.readings(),
        )
        st.caption(
            "Growth since the start, after costs. Solid up to the chosen day, faint after it. The "
            "scale fits the data and does not start at zero value."
        )


def run_header(result: BacktestResult) -> None:
    request = result.request
    status = result.status
    if status is PortfolioRunStatus.SUCCESS:
        status_badge(status.value)
    else:
        nothing = (
            "no performance exists"
            if status is PortfolioRunStatus.UNAVAILABLE
            else "no performance is shown"
        )
        status_message(
            status.value,
            f"**Research status: {status_label(status.value)} — {nothing}.**\n\n"
            f"**Reason:** {with_code(result.failure_reason)}. "
            f"{explain_reason(result.failure_reason)}",
        )
    st.caption(
        f"{plain(request.factor)} · top {request.top_n} of "
        f"{len(result.universe or request.tickers)} · {plain(request.baseline.value)} · "
        f"{plain(request.schedule.value)} · {fmt_day(request.start_date)} → "
        f"{fmt_day(request.end_date)}"
    )


def _draw(figure: tuple[list[dict[str, Any]], dict[str, Any]]) -> None:
    """A chart with axis texts dark (or light) enough to read; Streamlit's own are too faint."""
    data, spec = figure
    words = {"labelColor": muted_text(), "titleColor": muted_text()}
    st.vega_lite_chart(data, {**spec, "config": {"axis": words}}, width="stretch")


def _charts(result: BacktestResult) -> None:
    rows = equity_rows(result)
    if rows:
        if not any(row["Benchmark NAV"] is not None for row in rows):
            st.caption("No benchmark series is available for this run.")
        st.header("How far it fell", anchor=False)
        _draw(drawdown_figure(rows))
        st.caption(
            "Drawdown is measured from the highest NAV reached so far; zero means at a peak."
        )
    st.header("What it held over time", anchor=False)
    allocations = allocation_rows(result)
    if allocations:
        tallest = max(row["target_weight"] for row in allocations)
        _draw(allocation_figure(allocations))
        st.caption(
            f"One bar per rebalance: the taller the bar, the larger the weight. The tallest is "
            f"{tallest:.2%}; no bar means the company was not held. "
            "Target weights set at each successful rebalance's effective time. Weights then "
            "drift with returns between rebalances; daily drifted weights are not stored."
        )
    else:
        st.caption("No successful rebalance, so there is no allocation to chart.")
    if rows:
        with st.expander("Daily values behind the charts"):
            table(
                [
                    {
                        "Date": row["date"].isoformat(),
                        "Portfolio NAV": row["Portfolio NAV"],
                        "Benchmark NAV": row["Benchmark NAV"],
                        "Drawdown": row["Drawdown"],
                    }
                    for row in rows
                ],
                formats={
                    "Portfolio NAV": "%.6f",
                    "Benchmark NAV": "%.6f",
                    "Drawdown": "percent",
                },
                height=320,
            )


def _rebalances(result: BacktestResult) -> None:
    rows = [
        {**row, "Status": plain(row["Status"]), "Reason": plain(row["Reason"])}
        for row in rebalance_summary_rows(result)
    ]
    if all(row["Reason"] == "—" for row in rows):
        for row in rows:
            del row["Reason"]
    table(
        rows,
        headings={"Decision (ET)": "Decided (ET)", "Target effective (ET)": "Takes effect (ET)"},
        formats={
            "Gross turnover": "%.4f",
            "Cost (NAV)": "%.6f",
            "Pre-cost NAV": "%.6f",
            "Post-cost NAV": "%.6f",
        },
        height=320 if len(rows) > 8 else None,
    )


def _run_details(service: DemoService, result: BacktestResult) -> None:
    request = result.request
    manifest = service.status()
    try:
        direction = with_code(get_factor(request.factor).ranking_direction)
    except UnknownFactorError:
        direction = "unknown"
    with st.expander("Run settings and IDs"):
        with st.container(horizontal=True):
            id_field("Run ID", result.run_id, key="res_run_id")
            id_field("Economic fingerprint", fingerprint_request(request), key="res_fingerprint")
        left, right = st.columns(2)
        with left:
            st.markdown(f"**Measure** {with_code(request.factor)}")
            st.markdown(f"**Ranking** {direction}")
            st.markdown(f"**How many to hold (top N)** {request.top_n}")
            st.markdown(f"**Weights** {with_code(request.baseline.value)}")
            st.markdown(f"**How often it chose again** {with_code(request.schedule.value)}")
            st.markdown(f"**Transaction cost** {request.cost_bps:g} basis points of turnover")
        with right:
            st.markdown(
                f"**Companies to choose from** {', '.join(result.universe or request.tickers)}"
            )
            st.markdown(f"**Dates** {fmt_day(request.start_date)} → {fmt_day(request.end_date)}")
            st.markdown(f"**Benchmark** {request.benchmark_symbol or 'none'}")
            st.markdown(f"**Trading calendar** {request.calendar_symbol}")
            st.markdown(
                f"**Dataset** SYNTHETIC · `{manifest.dataset_id}` v{manifest.dataset_version}"
            )
            st.markdown(f"**Package version** `{result.package_version}`")


def _warnings(result: BacktestResult) -> None:
    st.header("Warnings and audit", anchor=False)
    for warning in result.warnings:
        st.markdown(
            f"- **{plain(warning)}** (`{warning}`) — "
            f"{WARNING_TEXT.get(warning, 'See the *Guide*.')}"
        )
    audit = result.audit
    if audit is None:
        st.caption("No leakage audit was recorded for this run.")
    elif audit.passed:
        st.success(
            "Point-in-time leakage audit passed: no decision used evidence from its future.",
            icon=":material/verified_user:",
        )
    else:
        st.error("Leakage audit FAILED: " + "; ".join(audit.failures), icon=":material/error:")
