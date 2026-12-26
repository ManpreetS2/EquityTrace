"""Results and Inspect decisions: true sentences, honest rounding and nothing left out."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from equitytrace.demo.service import DemoService
from equitytrace.demo.views import allocation_rows, decision_detail, equity_rows, metric_cells
from equitytrace.portfolio.models import BacktestResult, RebalanceStatus
from equitytrace.ui.components import format_metric
from equitytrace.ui.screens.results import (
    allocation_figure,
    benchmark_sentence,
    digits_apart,
    drawdown_figure,
    nav_figure,
)

APP = str(Path(__file__).resolve().parents[1] / "src" / "equitytrace" / "ui" / "app.py")


@pytest.fixture(scope="module")
def saved(
    demo_prototype: Path, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, BacktestResult]:
    directory = tmp_path_factory.mktemp("results-ui") / "demo"
    shutil.copytree(demo_prototype, directory)
    service = DemoService(directory)
    preset = next(p for p in service.presets() if p.key == "growth-inverse-vol-quarterly")
    outcome = service.validate_strategy(preset.payload)
    assert outcome.strategy is not None
    return directory, service.run_strategy(outcome.strategy, token="results-ui")


def _with_returns(result: BacktestResult, own: float, benchmark: float | None) -> BacktestResult:
    assert result.metrics is not None
    last = result.equity[-1].model_copy(
        update={
            "benchmark_nav": None
            if benchmark is None
            else result.request.initial_nav * (1 + benchmark)
        }
    )
    return result.model_copy(
        update={
            "metrics": result.metrics.model_copy(update={"total_return": own}),
            "equity": (*result.equity[:-1], last),
        }
    )


@pytest.mark.parametrize(
    ("own", "benchmark", "expected"),
    [
        (0.25, 0.10, ["ahead of its benchmark", "+25.00%", "+10.00%"]),
        (-0.25, -0.10, ["behind its benchmark", "-25.00%", "-10.00%"]),
        (0.100001, 0.100002, ["behind its benchmark", "+10.0001%", "+10.0002%"]),
        (0.1, 0.1, ["level with its benchmark", "+10.00%"]),
        (0.1, None, ["no value at the end"]),
    ],
)
def test_the_benchmark_sentence_is_true_and_never_rounds_a_difference_away(
    saved: tuple[Path, BacktestResult], own: float, benchmark: float | None, expected: list[str]
) -> None:
    sentence = benchmark_sentence(_with_returns(saved[1], own, benchmark))
    assert all(part in sentence for part in expected), sentence


def test_a_run_without_a_benchmark_says_so(saved: tuple[Path, BacktestResult]) -> None:
    result = saved[1]
    request = result.request.model_copy(update={"benchmark_symbol": None})
    assert "has no benchmark" in benchmark_sentence(result.model_copy(update={"request": request}))


def test_rounding_keeps_different_values_apart() -> None:
    assert digits_apart((0.15, 0.13), 4) == 4
    assert digits_apart((0.150001, 0.150002), 4) == 6
    assert digits_apart((0.00000012,), 4) == 7  # a small cost is not shown as zero
    assert digits_apart((1 / 3, 1 / 3 + 1e-16), 4) == 4  # floating-point noise


def test_charts_draw_the_saved_values_and_name_their_lines(
    saved: tuple[Path, BacktestResult],
) -> None:
    result = saved[1]
    rows = equity_rows(result)
    data, spec = nav_figure(rows, result.request.initial_nav)
    json.dumps([data, spec])
    assert [r["nav"] for r in data if r["series"] == "Portfolio NAV"] == [
        p.nav for p in result.equity
    ]
    assert [r["nav"] for r in data if r["series"] == "Benchmark NAV"] == [
        p.benchmark_nav for p in result.equity
    ]
    ends = spec["layer"][2]["encoding"]["y"]["axis"]
    assert ends["values"][:2] == [result.equity[-1].nav, result.equity[-1].benchmark_nav]
    assert '"Portfolio", "Benchmark"' in ends["labelExpr"]
    assert spec["layer"][1]["encoding"]["color"]["legend"] is None

    drawdown, drawdown_spec = drawdown_figure(rows)
    json.dumps([drawdown, drawdown_spec])
    assert [r["drawdown"] for r in drawdown] == [p.drawdown for p in result.equity]

    allocations = allocation_rows(result)
    bars, bars_spec = allocation_figure(allocations)
    json.dumps([bars, bars_spec])
    assert [r["target_weight"] for r in bars] == [r["target_weight"] for r in allocations]
    # Heights are proportional to weights.
    ratios = [(r["bottom"] - r["top"]) / r["target_weight"] for r in bars]
    assert ratios == pytest.approx([ratios[0]] * len(ratios))


def test_lines_that_end_together_or_lack_a_benchmark_are_still_named(
    saved: tuple[Path, BacktestResult],
) -> None:
    rows = [dict(row) for row in equity_rows(saved[1])]
    rows[-1]["Benchmark NAV"] = rows[-1]["Portfolio NAV"]
    _, touching = nav_figure(rows, 1.0)
    assert touching["layer"][1]["encoding"]["color"]["legend"] == {"orient": "top", "title": None}
    for row in rows:
        row["Benchmark NAV"] = None
    data, alone = nav_figure(rows, 1.0)
    assert {row["series"] for row in data} == {"Portfolio NAV"}
    assert "Portfolio" in alone["layer"][2]["encoding"]["y"]["axis"]["labelExpr"]


def _open(directory: Path, screen: str, run_id: str, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    monkeypatch.setenv("EQUITYTRACE_DEMO_DIR", str(directory))
    app = AppTest.from_file(APP, default_timeout=180).run()
    app.session_state["selected_run_id"] = run_id
    app.session_state["screen"] = screen
    app.run()
    assert not app.exception
    return app


def _words(app: AppTest) -> str:
    return "\n".join(str(item.value) for item in (*app.markdown, *app.caption, *app.warning))


def test_results_show_every_metric_warning_and_id(
    saved: tuple[Path, BacktestResult], monkeypatch: pytest.MonkeyPatch
) -> None:
    directory, result = saved
    app = _open(directory, "Results", result.run_id, monkeypatch)
    assert {m.label: m.value for m in app.metric} == {
        cell.label: format_metric(cell) for cell in metric_cells(result)
    }
    assert benchmark_sentence(result) in _words(app)
    assert all(f"`{warning}`" in _words(app) for warning in result.warnings)
    assert result.run_id in [code.value for code in app.code]


def test_each_card_shows_rank_value_filings_and_labelled_inputs(
    saved: tuple[Path, BacktestResult], monkeypatch: pytest.MonkeyPatch
) -> None:
    directory, result = saved
    app = _open(directory, "Inspect decisions", result.run_id, monkeypatch)
    app.selectbox(key="insp_idx").select_index(2).run()
    assert not app.exception
    words = _words(app)
    detail = decision_detail(result.rebalances[2])
    for row in detail.rows:
        if row["Rank"] is None:
            assert f"- **{row['Symbol']}** · Weight" in words  # sold names stay visible
            continue
        assert f"#### #{row['Rank']} · {row['Symbol']}" in words
        assert f"{row['Factor value']:.4f}" in words
    for filing in DemoService(directory).source_filings(detail.source_filings):
        assert filing.accession in words
        assert f"Public {filing.available_at:%Y-%m-%d %H:%M} UTC" in words
    assert "Prior revenue: 1,000,000,000" in words
    assert "NO — LEAK" not in words
    assert len(app.json) == len(detail.provenance)


def test_a_rebalance_that_failed_is_explained_and_keeps_its_totals(
    saved: tuple[Path, BacktestResult], monkeypatch: pytest.MonkeyPatch
) -> None:
    directory, result = saved
    failed = result.rebalances[0].model_copy(
        update={
            "status": RebalanceStatus.UNAVAILABLE,
            "reason": "baseline_unavailable",
            "transitions": (),
        }
    )
    changed = result.model_copy(update={"rebalances": (failed, *result.rebalances[1:])})
    monkeypatch.setattr(DemoService, "load_run", lambda self, run_id: changed)
    app = _open(directory, "Inspect decisions", result.run_id, monkeypatch)
    warning = "\n".join(str(w.value) for w in app.warning)
    assert "`baseline_unavailable`" in warning
    assert "kept its prior weights and no costs were charged" in warning
    assert len(app.metric) == 4


def test_a_filing_published_after_the_decision_is_called_a_leak(
    saved: tuple[Path, BacktestResult], monkeypatch: pytest.MonkeyPatch
) -> None:
    directory, result = saved
    first = result.rebalances[0]
    early = first.model_copy(update={"decision_at": first.decision_at.replace(year=2022, month=6)})
    changed = result.model_copy(update={"rebalances": (early, *result.rebalances[1:])})
    monkeypatch.setattr(DemoService, "load_run", lambda self, run_id: changed)
    app = _open(directory, "Inspect decisions", result.run_id, monkeypatch)
    assert "Public by decision? **NO — LEAK**" in _words(app)
