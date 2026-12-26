# Start here

Exact commands for EquityTrace **v1.1.0**. Read the release
notes for [v1.1.0](docs/releases/v1.1.0.md), [v1.0.1](docs/releases/v1.0.1.md) and [v1.0.0](docs/releases/v1.0.0.md)
first: they list the known issues and what was not tested.

Read [PROJECT.md](PROJECT.md) and [release readiness](docs/releases/v1.0-readiness.md) for scope and what was checked. Read [docs/PROJECT_MAP.md](docs/PROJECT_MAP.md) first. Then skim
[docs/architecture.md](docs/architecture.md) and [docs/metrics.md](docs/metrics.md)
before searching the tree.

For a zero-credential walkthrough, launch the interactive offline demo first
(synthetic data, no SEC email or API key, local-only server):

```bash
uv run --extra demo python scripts/launch_demo.py
```

Open <http://127.0.0.1:8501> and press **Load synthetic demo**. A fast
command-line smoke fixture is also available:

```bash
uv sync --all-groups --locked
uv run python scripts/demo_research.py
```

On macOS, first set `UV_NO_EDITABLE` as shown in §2. Runs you make in the
interactive demo are saved in its own database, not yours. To open one from the
command line, add `--database`; without it you see `No portfolio run found`, or
`Database not found` if you have no database yet:

```bash
uv run equitytrace research show RUN_ID --database data/demo/equitytrace_demo.duckdb
```

`research report` and `research export` need the same option for demo runs.

See [examples/demo/README.md](examples/demo/README.md).

## 1. Configure environment

```bash
cp .env.example .env
```

Edit `.env` and set a real contact email:

```text
EQUITYTRACE_SEC_EMAIL=you@example.com
EQUITYTRACE_SEC_ORGANIZATION=EquityTrace Development
```

Replace `you@example.com` with your own address; the placeholder is refused.
The SEC requires an identifying User-Agent for EDGAR fair access. Tests do **not** need this email.

Legacy `FILINGEDGE_*` variables still work temporarily when the matching
`EQUITYTRACE_*` variable is unset.

Run every command in this guide from the repository root (the folder that
contains `.env`). `.env` and the default `data/` paths are resolved relative to
the current folder. From any other folder, `.env` is silently ignored (you see
`EQUITYTRACE_SEC_EMAIL is required`) and a new empty `data/` folder is created
there.

To keep using an older local database path without moving files:

```text
EQUITYTRACE_DATABASE_PATH=data/filingedge.duckdb
```

## 2. Install dependencies

Requires [uv](https://github.com/astral-sh/uv) and Python 3.12+.

```bash
export UV_NO_EDITABLE=1
uv sync --all-groups
```

`UV_NO_EDITABLE=1` keeps the `equitytrace` CLI importable on macOS. Set it in
every new terminal. Passing `--no-editable` to `uv sync` alone is not enough: the
next plain `uv run` switches back to an editable install. Linux and Windows do
not need it. If you change the source code while it is set, run
`uv sync --all-groups --reinstall-package equitytrace` to use the change.
Python 3.12+ ignores `.pth` files marked `UF_HIDDEN`, which can happen with
editable installs under recent macOS provenance rules.

## 3. Initialize the database

```bash
uv run equitytrace init-db
```

Existing v0.1 / v0.2 / v0.3.0 / v0.3.1 / v0.3.2 databases are upgraded by the
same command. Copy the database file first and do not stop the command: if
it stops, run it again.

## 4. Ingest a company (live SEC)

```bash
uv run equitytrace ingest AAPL
```

The research strategy in §7 (`examples/strategies/basic_quality.json`) ranks
**AAPL, MSFT and GOOGL** with `top_n: 2`. If fewer than two names have valid
factor values the run is UNAVAILABLE (exit `2`), so ingest all three now:

```bash
uv run equitytrace ingest MSFT
uv run equitytrace ingest GOOGL
```

## 5. Explore statements and factors

```bash
uv run equitytrace filings AAPL
uv run equitytrace facts AAPL --concept Revenue
uv run equitytrace facts-as-of AAPL --date 2024-01-15
uv run equitytrace statements AAPL --period FY2023
uv run equitytrace factor AAPL revenue-growth --period FY2023
uv run equitytrace factors AAPL --period FY2023
uv run equitytrace db-info
```

In the `factors` list, FCF yield, P/E, P/S and P/B show no value yet: they need
the market data in §6. `--market-cap` is an optional override.

## 6. Optional market-data smoke (requires Twelve Data key)

```bash
# set EQUITYTRACE_TWELVE_DATA_API_KEY in .env first
uv run equitytrace market ingest AAPL --start 2020-01-01 --end 2024-12-31
uv run equitytrace market ingest MSFT --start 2020-01-01 --end 2024-12-31
uv run equitytrace market ingest GOOGL --start 2020-01-01 --end 2024-12-31
uv run equitytrace market ingest SPY --asset-type etf --start 2020-01-01 --end 2024-12-31
# Market cap and valuation factors need verified split coverage for each ticker (see below):
uv run equitytrace market ingest-splits AAPL --start 2020-01-01 --end 2024-12-31
uv run equitytrace market ingest-splits MSFT --start 2020-01-01 --end 2024-12-31
uv run equitytrace market cap AAPL --date 2023-03-31
uv run equitytrace market analytics AAPL --as-of 2024-12-31 --benchmark SPY
uv run equitytrace market rank-metric momentum_12_1 AAPL MSFT --as-of 2024-12-31
uv run equitytrace factor AAPL price-to-book --period FY2023 --as-of 2024-12-31
uv run equitytrace rank \
  --tickers AAPL,MSFT,GOOGL \
  --factor price-to-book \
  --period FY2023 \
  --as-of 2024-12-31
```

The two price-to-book commands need `--as-of`. Without it they use today's date,
and a stored price more than 7 days older gives no value (`price_stale`). `rank`
lists every ticker it leaves out, with the reason. GOOGL is always left out here
(`multi_class_issuer_ambiguous`): Alphabet has two listed share classes, so
EquityTrace does not guess its market cap.

SEC-only workflows do not need a market-data key. Beta ranking is refused.

Live ingestion makes several Twelve Data calls (four `market ingest` commands
above, plus one `ingest-splits` per ticker you value). The free tier is rate
limited; if a command reports a rate-limit error, wait a minute and re-run it.
`ingest-splits` uses Twelve Data `/splits`, which needs a paid plan; without it,
market cap and the valuation factors that depend on it are reported unavailable
(never silently wrong). The §7 strategy (`basic_quality_score`) does not use
market cap, and it needs the SPY and per-ticker bars from `market ingest`.

Every `--as-of` / `--date` cutoff uses one rule: a date-only value means the
end of that day in U.S. Eastern time, a datetime without a zone is U.S. Eastern,
and an explicit `Z` or offset is honored as given.

## 7. Research strategy and reports (v1.0)

Validate a typed strategy JSON without opening DuckDB:

```bash
uv run equitytrace research validate \
  --strategy examples/strategies/basic_quality.json
```

Run and show use the same BacktestEngine / portfolio persistence as before.
Strategy **name** is file metadata only; durable identity is `run_id` plus the
economic fingerprint recomputed from the persisted request.

```bash
uv run equitytrace research run --strategy examples/strategies/basic_quality.json
uv run equitytrace research show RUN_ID
```

Exit codes for `research run`: `0` SUCCESS, `2` UNAVAILABLE, `1` FAILED.

Generate a standalone HTML report or deterministic JSON exports from a
**persisted** run (read-only DuckDB; no engine, SEC, or Twelve Data calls):

```bash
uv run equitytrace research report RUN_ID --output reports/research.html
uv run equitytrace research export RUN_ID --output exports/RUN_ID
```

`research report` refuses to overwrite a database, even with `--force`.

Report/export exit `0` means the artifact was written; research status may still
be UNAVAILABLE/FAILED. Diagnostic reports must not invent success metrics.
Strategy name is not persisted; the report shows the economic fingerprint and
stored package version.

## 8. Research backtest (offline fixtures or a local DuckDB)

`equitytrace portfolio backtest` remains available and unchanged:

```bash
uv run equitytrace portfolio backtest \
  --tickers AAPL,MSFT,GOOGL \
  --factor roa \
  --top-n 2 \
  --baseline equal-weight \
  --start 2020-01-01 \
  --end 2024-12-31 \
  --schedule monthly \
  --cost-bps 10
```

`--schedule explicit` takes `--explicit-dates YYYY-MM-DD,YYYY-MM-DD` that must
match stored calendar sessions (default calendar symbol SPY). Duplicate dates
collapse to the first occurrence; remaining dates are executed in chronological
order. Every remaining date must sit in `[start, end]`, exist as a stored
calendar session, and have a later effective session on or before `--end` —
otherwise the run is unavailable rather than quietly skipping a date. The CLI
always runs with `adjustment_mode=all`; v0.3c native backtests currently require
that provider-adjusted research path. Exit `2` means the run is
research-unavailable; exit `1` is a failed run.

## 9. Run the offline test suite

```bash
uv run pytest
```

## Optional quality checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

## One-shot bootstrap

```bash
./scripts/bootstrap.sh
```
