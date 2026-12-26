"""Screen D — results of a saved run, read from persistence only."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import streamlit as st

from equitytrace.demo.explain import METRIC_HELP, WARNING_TEXT, explain_reason
from equitytrace.demo.service import DemoService
from equitytrace.demo.views import (
    BENCHMARK_COLOR,
    NAV_AXIS_NOTE,
    PORTFOLIO_COLOR,
    allocation_rows,
    drawdown_points,
    equity_rows,
    metric_cells,
    nav_points,
    rebalance_summary_rows,
)
from equitytrace.factors.registry import UnknownFactorError, get_factor
from equitytrace.portfolio.models import BacktestResult, PortfolioRunStatus
from equitytrace.strategy.models import fingerprint_request
from equitytrace.ui.components import (
    fmt_date,
    goto_button,
    hypothetical_notice,
    id_field,
    metric_grid,
    page_header,
    plain,
    status_badge,
    status_label,
    status_message,
    table,
    with_code,
)
from equitytrace.ui.state import pick_run

HEADLINE = ("total_return", "final_nav", "max_drawdown", "sharpe_ratio")
_NAV_HEIGHT = 320
# Two labels closer than this share of the axis would overlap.
_LABEL_GAP = 0.07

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
        "grid": False,
        "ticks": False,
        "domain": False,
        "title": None,
    }


def nav_figure(
    rows: list[dict[str, Any]], initial_nav: float
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Portfolio and benchmark NAV, each line named at its own end."""
    data = nav_points(rows)
    ends = {row["series"]: row for row in data}  # the last row of each series
    values = [row["nav"] for row in data] + [initial_nav]
    room = (max(values) - min(values)) * _LABEL_GAP
    portfolio = ends["Portfolio NAV"]["nav"]
    labels = [(portfolio, "Portfolio")]
    legend = None
    if "Benchmark NAV" in ends:
        benchmark = ends["Benchmark NAV"]["nav"]
        if abs(benchmark - portfolio) > room:
            labels.append((benchmark, "Benchmark"))
        else:  # the two ends touch: a legend names them instead
            labels, legend = [], {"orient": "top", "title": None}
    if labels and all(abs(initial_nav - value) > room for value, _ in labels):
        labels.append((initial_nav, f"Start {initial_nav:g}"))

    colour = {
        "field": "series",
        "type": "nominal",
        "scale": {
            "domain": ["Portfolio NAV", "Benchmark NAV"],
            "range": [PORTFOLIO_COLOR, BENCHMARK_COLOR],
        },
        "legend": legend,
    }
    nav = {"field": "nav", "type": "quantitative", "scale": {"zero": False}}
    left = {
        **nav,
        "title": f"NAV (starts at {initial_nav:g})",
        "axis": {"tickCount": 5, "grid": True},
    }
    spec: dict[str, Any] = {
        "height": _NAV_HEIGHT,
        "encoding": {"x": _DATE_AXIS},
        "layer": [
            {
                "mark": {"type": "rule", "strokeDash": [4, 4], "color": BENCHMARK_COLOR},
                "encoding": {"x": None, "y": {"datum": initial_nav, "axis": None}},
            },
            {
                "mark": {"type": "line", "strokeCap": "round", "strokeJoin": "round"},
                "encoding": {
                    "y": left,
                    "color": colour,
                    "strokeWidth": {
                        "condition": {"test": "datum.series === 'Portfolio NAV'", "value": 2.5},
                        "value": 1.5,
                    },
                },
            },
            {
                "data": {"values": list(ends.values())},
                "mark": {"type": "point", "filled": True, "size": 70, "opacity": 1},
                "encoding": {
                    "y": {**nav, "axis": _end_labels(labels) if labels else None},
                    "color": colour,
                },
            },
            _crosshair("series", "nav", [(name, name, ".4f") for name in ends]),
        ],
        "resolve": {"axis": {"y": "independent"}},
    }
    return data, spec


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
        "mark": {"type": "rule", "color": BENCHMARK_COLOR, "strokeWidth": 1},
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
                "color": PORTFOLIO_COLOR,
                "opacity": 0.15,
                "line": {"color": PORTFOLIO_COLOR, "strokeWidth": 2, "opacity": 1},
            },
            "encoding": {"y": {**left, "axis": {"format": "~%", "tickCount": 4}}},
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
                    "color": PORTFOLIO_COLOR,
                },
                "encoding": {"y": {**drawdown, "axis": _end_labels([(lowest["drawdown"], name)])}},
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
            "color": PORTFOLIO_COLOR,
            "size": {"expr": "min(24, 0.8 * bandwidth('x'))"},
            "cornerRadiusTopLeft": 3,
            "cornerRadiusTopRight": 3,
        },
        "encoding": {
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
def render(service: DemoService) -> None:
    page_header(
        "Results",
        "How a saved run turned out, read back exactly as it was saved.",
    )
    if not service.status().prepared:
        st.info("Load the synthetic demo on the *Overview* screen first.")
        goto_button("Go to Overview", "Overview", key="res_goto_overview", primary=True)
        return
    result = pick_run(service, key="results")
    if result is None:
        goto_button("Build a strategy", "Strategy builder", key="res_goto_strategy", primary=True)
        return

    run_header(result)
    if result.status is not PortfolioRunStatus.SUCCESS:
        st.caption("Failed and unavailable runs never display NAV, return or drawdown figures.")
        hypothetical_notice()
        _warnings(result)
        _run_details(service, result)
        return

    st.markdown(benchmark_sentence(result))
    cells = {cell.key: cell for cell in metric_cells(result)}
    metric_grid([cells[key] for key in HEADLINE], columns=4)
    with st.expander("More numbers: yearly return, volatility, turnover and costs"):
        metric_grid([cell for key, cell in cells.items() if key not in HEADLINE])
    hypothetical_notice()

    _charts(result)
    st.subheader("Rebalances", anchor=False)
    _rebalances(result)
    goto_button("Inspect individual decisions", "Inspect decisions", key="res_goto_inspect")
    _warnings(result)
    st.subheader("Details", anchor=False)
    with st.expander("Metric definitions and units"):
        for name, text in METRIC_HELP.items():
            st.markdown(f"- **{name.replace('_', ' ')}** - {text}")
        st.markdown(
            "- Returns and drawdowns are fractions shown as percentages; NAV is in units of "
            "the initial NAV; costs are in NAV units."
        )
    _run_details(service, result)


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
        f"{plain(request.schedule.value)} · {fmt_date(request.start_date)} → "
        f"{fmt_date(request.end_date)}"
    )


def _charts(result: BacktestResult) -> None:
    rows = equity_rows(result)
    if rows:
        st.subheader("Portfolio against benchmark", anchor=False)
        if not any(row["Benchmark NAV"] is not None for row in rows):
            st.caption("No benchmark series is available for this run.")
        st.vega_lite_chart(*nav_figure(rows, result.request.initial_nav), width="stretch")
        st.caption(NAV_AXIS_NOTE)
        st.subheader("Drawdown", anchor=False)
        st.vega_lite_chart(*drawdown_figure(rows), width="stretch")
        st.caption(
            "Drawdown is measured from the highest NAV reached so far; zero means at a peak."
        )
    st.subheader("Target allocation at each rebalance", anchor=False)
    allocations = allocation_rows(result)
    if allocations:
        tallest = max(row["target_weight"] for row in allocations)
        st.vega_lite_chart(*allocation_figure(allocations), width="stretch")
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
            st.markdown(f"**Dates** {fmt_date(request.start_date)} → {fmt_date(request.end_date)}")
            st.markdown(f"**Benchmark** {request.benchmark_symbol or 'none'}")
            st.markdown(f"**Trading calendar** {request.calendar_symbol}")
            st.markdown(
                f"**Dataset** SYNTHETIC · `{manifest.dataset_id}` v{manifest.dataset_version}"
            )
            st.markdown(f"**Package version** `{result.package_version}`")


def _warnings(result: BacktestResult) -> None:
    st.subheader("Warnings and audit", anchor=False)
    for warning in result.warnings:
        st.markdown(
            f"- **{plain(warning)}** (`{warning}`) — "
            f"{WARNING_TEXT.get(warning, 'See *Methodology & guide*.')}"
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
