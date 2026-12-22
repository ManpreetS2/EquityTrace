"""Ordinary mistakes end in a short message, never a traceback."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import duckdb
import pytest
from typer.testing import CliRunner

from equitytrace.cli import app
from equitytrace.config import clear_settings_cache
from equitytrace.database import initialize_database
from test_portfolio_backtest import D0, D1, D3, _seed_two_name_path

runner = CliRunner()

COMMANDS = [
    ["init-db"],
    ["db-info"],
    ["filings", "AAA"],
    ["market", "prices", "AAA", "--start", "2024-01-02", "--end", "2024-01-31"],
    ["research", "show", "abc"],
]


def _fails_on_one_line(args: list[str], *expected: str) -> str:
    result = runner.invoke(app, args)
    assert result.exit_code == 1, (result.output, result.exception)
    assert isinstance(result.exception, SystemExit), result.exception
    lines = result.output.strip().splitlines()
    assert len(lines) == 1, result.output
    assert lines[0].startswith("Error:")
    for text in expected:
        assert text in lines[0]
    return lines[0]


@pytest.fixture
def locked(tmp_path: Path) -> Iterator[Path]:
    path = tmp_path / "locked.duckdb"
    initialize_database(path)
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import duckdb,sys; c = duckdb.connect(sys.argv[1]); print(1, flush=True); input()",
            str(path),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    assert holder.stdout is not None and holder.stdout.readline()
    yield path
    holder.communicate(b"\n", timeout=30)


@pytest.mark.parametrize("command", COMMANDS)
def test_locked_database(locked: Path, command: list[str]) -> None:
    _fails_on_one_line([*command, "--database", str(locked)], "lock")


@pytest.mark.parametrize("command", COMMANDS)
def test_database_is_a_directory(tmp_path: Path, command: list[str]) -> None:
    _fails_on_one_line([*command, "--database", str(tmp_path)])


@pytest.mark.parametrize("command", COMMANDS)
def test_file_is_not_a_database(tmp_path: Path, command: list[str]) -> None:
    path = tmp_path / "notes.duckdb"
    path.write_text("hello " * 1000, encoding="utf-8")
    _fails_on_one_line([*command, "--database", str(path)], "not a valid DuckDB database")


def test_database_cannot_be_created_under_a_file(tmp_path: Path) -> None:
    (tmp_path / "plain").write_text("x", encoding="utf-8")
    _fails_on_one_line(["init-db", "--database", str(tmp_path / "plain" / "db.duckdb")], "plain")


def test_unwritable_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Simulated: permission bits do not stop a test run by an administrator.
    def _denied(*_args: object, **_kwargs: object) -> None:
        raise duckdb.IOException('IO Error: Cannot open file "x.duckdb": Permission denied')

    monkeypatch.setattr("duckdb.connect", _denied)
    _fails_on_one_line(["init-db", "--database", str(tmp_path / "x.duckdb")], "Permission denied")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("EQUITYTRACE_HTTP_TIMEOUT_SECONDS", "soon"),
        ("EQUITYTRACE_MAX_REQUESTS_PER_SECOND", "100"),
        ("EQUITYTRACE_MARKET_DATA_MAX_RETRIES", "0"),
    ],
)
@pytest.mark.parametrize("command", COMMANDS)
def test_bad_numeric_setting(
    monkeypatch: pytest.MonkeyPatch, command: list[str], name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    _fails_on_one_line(command, name)


@pytest.fixture
def seeded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "p.duckdb"
    monkeypatch.setenv("EQUITYTRACE_DATABASE_PATH", str(path))
    clear_settings_cache()
    _seed_two_name_path(initialize_database(path))
    return path


def _backtest(*extra: str, tickers: str = "AAA,BBB") -> list[str]:
    return [
        *("portfolio", "backtest", "--tickers", tickers, "--factor", "roa", "--top-n", "2"),
        *("--start", D0.isoformat(), "--end", D3.isoformat()),
        *extra,
    ]


def _text(args: list[str], code: int) -> str:
    result = runner.invoke(app, args)
    assert result.exit_code == code, (result.output, result.exception)
    return " ".join(result.output.replace("│", " ").split())


def test_unknown_issuer_says_to_ingest(seeded: Path) -> None:
    output = _text(_backtest(tickers="AAA,ZZZ"), 2)
    assert "issuer_identity_unavailable" in output
    assert "equitytrace ingest" in output


def test_missing_calendar_says_to_ingest_prices(seeded: Path) -> None:
    args = _backtest("--calendar-symbol", "QQQ", "--schedule", "explicit")
    output = _text([*args, "--explicit-dates", D1.isoformat()], 2)
    assert "calendar_missing" in output
    assert "equitytrace market ingest QQQ" in output


def test_research_run_gives_the_same_hint(seeded: Path, tmp_path: Path) -> None:
    strategy = tmp_path / "s.json"
    strategy.write_text(
        json.dumps(
            {
                "name": "x",
                "tickers": ["AAA", "ZZZ"],
                "factor": "roa",
                "top_n": 1,
                "baseline": "equal_weight",
                "start_date": D0.isoformat(),
                "end_date": D3.isoformat(),
                "schedule": "monthly",
            }
        ),
        encoding="utf-8",
    )
    assert "equitytrace ingest" in _text(["research", "run", "--strategy", str(strategy)], 2)


@pytest.mark.parametrize(
    "command",
    [
        ["rank", "--factor", "roa", "--period", "FY2023", "--tickers", "AAA BBB"],
        _backtest(tickers="AAA BBB"),
    ],
)
def test_space_separated_tickers_ask_for_commas(seeded: Path, command: list[str]) -> None:
    line = _fails_on_one_line(command, "comma")
    assert "AAA,BBB" in line


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        (["--top-n", "0"], "--top-n: top_n must be >= 1."),
        (["--cost-bps", "-1"], "--cost-bps"),
        (["--initial-nav", "0"], "--initial-nav"),
        (["--start", "2030-01-01"], "start_date must be on or before end_date."),
    ],
)
def test_backtest_validation_errors_are_one_line(
    seeded: Path, extra: list[str], expected: str
) -> None:
    line = _fails_on_one_line(_backtest(*extra), expected)
    assert "pydantic" not in line and "BacktestRequest" not in line
