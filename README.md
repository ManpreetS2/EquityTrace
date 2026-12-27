# EquityTrace

**Transparent quantitative equity research with point-in-time evidence,
reproducible strategies, and offline HTML reports.**

[![Trailer preview: the date is dragged along a line of company filings, the three picked companies appear with the filings behind them, and a chart follows the result to the chosen day.](docs/images/equitytrace-trailer.gif)](docs/images/equitytrace-trailer.mp4)

*[Watch the 27-second trailer with sound](docs/images/equitytrace-trailer.mp4). All companies, filings and prices in it are made up.*

EquityTrace turns SEC filings and market history into traceable financial
statements, fundamental factors, and research backtests you can validate, run,
inspect, and export—with a CLI, standalone reports, and an optional local demo UI. There is no broker
or live-trading layer.

This is **EquityTrace v1.1.0**. Published versions are listed on
[GitHub Releases](https://github.com/ManpreetS2/EquityTrace/releases); there is no PyPI package.
Read the release notes for [v1.1.0](docs/releases/v1.1.0.md), [v1.0.1](docs/releases/v1.0.1.md) and [v1.0.0](docs/releases/v1.0.0.md) for
known issues and for what was not tested.

The approved planning index is [PROJECT.md](PROJECT.md); see [project map](docs/PROJECT_MAP.md) and [readiness](docs/releases/v1.0-readiness.md) for what was and was not checked.

![Overview screen of the offline demo. The heading asks "What could you have known on 29 Feb 2024?". Below it, seven companies each have a row of filing marks: 19 of 21 were public by that day, two came later. Under the line are the three companies the strategy held.](docs/images/demo-overview.png)

*The Overview screen of the offline demo. All companies, filings and prices in these pictures are made up.*

## Core capabilities

- SEC/XBRL ingestion with issuer vs security identity
- Point-in-time statements filtered by `available_at <= as_of`
- Traceable fundamental and valuation factors + rankings
- Market bars, PIT market cap, momentum / volatility / beta / drawdown
- Native weight-return portfolio research (equal weight, inverse vol, min-variance)
- Typed research strategies with economic fingerprints
- Standalone HTML reports and deterministic JSON exports from persisted runs

## Why point-in-time matters

A backtest that treats a fiscal period-end as the date a number became known
silently cheats. EquityTrace stores `available_at` for filings/facts and
filters:

```text
available_at <= as_of
```

Research decisions use that evidence boundary. Provider-adjusted prices are
still **not** vendor-vintage point-in-time price history—see limitations.

## Quickstart: interactive offline demo (synthetic data)

No SEC email, Twelve Data key, or internet required. Everything shown is
**fictional**: seven synthetic issuers (eight securities, one issuer with two
share classes), 10-K facts with realistic filing chronology, and about two
and a half years of generated daily prices.

```bash
uv run --extra demo python scripts/launch_demo.py
```

Then open <http://127.0.0.1:8501>, press **Load synthetic demo**, and follow the
ten-step walkthrough in [examples/demo/README.md](examples/demo/README.md):
move the date and see which filings were public, look at a company's statements,
build and check a strategy, press **Run backtest** (nothing runs until you do),
read the results and the filings behind each decision, and download the
standalone HTML report and deterministic JSON records.

![Results screen of the offline demo. Two lines, the strategy and its benchmark, are solid up to 29 Feb 2024 and faint after it. On that day the strategy was 12.8 points behind its benchmark.](docs/images/demo-results.png)

*The Results screen. Made-up data: this strategy lost money and trailed its benchmark, and the
demo shows that as it is.*

<img src="docs/images/demo-overview-phone.png" width="260" alt="The Overview screen at phone width: the same question, the Earlier and Later buttons, and one row of filing marks for each company.">

*The Overview screen at phone width, with the same made-up data.*

The UI is a thin local layer over the same models and services the CLI uses
(`ResearchStrategy` → `BacktestEngine` → persisted run → HTML/JSON). Streamlit is
an **optional** extra (`demo`); the core package and CLI do not import it.

The original four-session smoke fixture remains available:

```bash
uv sync --all-groups --locked
uv run python scripts/demo_research.py
```

Synthetic NAV paths are research illustrations, **not** historical investment
performance and **not** advice. The demo does not certify live SEC ingestion
capacity or crash recovery (see Limitations).

## Research workflow

```text
strategy JSON
  -> equitytrace research validate
  -> equitytrace research run        # BacktestEngine + DuckDB persist
  -> equitytrace research show RUN_ID
  -> equitytrace research report RUN_ID --output report.html
  -> equitytrace research export RUN_ID --output export_dir/
```

Strategy **name/description** live in the JSON file only. Durable identity is
`run_id` plus the SHA-256 economic fingerprint of the canonical
`BacktestRequest`.

The `--as-of` option on every command (`statements`, `factor`, `factors`, `rank`,
`facts-as-of`, `market cap`, `market analytics`, `market rank-metric`) uses one parser
(`equitytrace.timeutil.parse_as_of`) and one rule, so the same string always resolves to
the same UTC instant:

- `2024-02-15` (date only) = **end of that day, 23:59:59 U.S. Eastern**.
- `2024-02-15T16:30:00` (no zone) = **U.S. Eastern** wall time, like SEC acceptance times.
- `2024-02-15T16:30:00Z` or with an offset = that exact instant.

The cutoff is `available_at <= as_of`. This replaces the earlier behavior where some
commands treated date-only values as 23:59:59 UTC or midnight UTC and naive datetimes as UTC.

## Architecture overview

```text
SEC / market evidence
  -> DuckDB (issuers, securities, facts, bars, portfolio_* tables)
  -> factors / ranking / market analytics
  -> portfolio BacktestEngine (weights, drift, costs, audit)
  -> research CLI + reporting (HTML / JSON)
```

Module map: [docs/PROJECT_MAP.md](docs/PROJECT_MAP.md).
Formulas: [docs/metrics.md](docs/metrics.md).
Data model: [docs/data-model.md](docs/data-model.md).

## Financial correctness (summary)

- Facts: `available_at <= decision_at` / `as_of`
- Latest eligible FY per security/ticker; no silent older-year fallback
- Exact top-N; ranking direction from the factor registry
- Same-issuer multi-security universes fail closed (no share-class guess)
- Decision after session availability; target effective next calendar session
- Drift, gross turnover, and native bps costs (not broker fills)
- Min-variance adapter supplies **target weights only** (CLARABEL; 252 common returns)
- Standing warnings include adjusted-history and survivorship caveats

## Technologies

Python 3.12 · DuckDB · Pydantic · Typer · uv · skfolio 1.2.3 (min-variance only)

## Installation and live data

```bash
uv sync --all-groups --locked
cp .env.example .env   # SEC email; Twelve Data key only for live market ingest
uv run equitytrace init-db
```

Live SEC/market commands need configuration documented in
[START_HERE.md](START_HERE.md). The offline demo does not.

Run `equitytrace` from the repository root: `.env` and the default `data/` paths are
resolved relative to the current directory, so another directory silently ignores
`.env` and creates a new empty `data/`. Set `EQUITYTRACE_DATABASE_PATH` to an
absolute path to avoid this.

## Testing and reproducibility

```bash
uv run pytest
uv lock --check
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

CI also runs package smoke and `PYTHONHASHSEED` determinism checks. For one
persisted run, HTML and JSON exports regenerate byte-identically.

## Limitations and non-goals

- Not investment advice; no guaranteed correctness or profitability
- Provider-adjusted history ≠ vendor-vintage PIT prices
- SEC mutable-response cache entries expire after 24 hours by default
  (`EQUITYTRACE_SEC_CACHE_TTL_SECONDS`); expired entries require a fresh SEC
  fetch, while archived submissions do not expire by age. `equitytrace ingest
  --refresh` bypasses the cache and replaces entries after a successful fetch.
- Split history used for market cap is retrieved retrospectively (not vendor-vintage PIT); after a
  failed or partial split refresh, market cap is unavailable until `market ingest-splits` is
  re-run over the full range ([recovery](docs/metrics.md))
- Tied factor scores at the top-N cutoff are broken alphabetically and flagged `top_n_tie_at_cutoff`
- User universes may embed survivorship bias
- No share/fill execution ledger, intraday book, or broker APIs
- Optional local Streamlit research demo; no hosted service or broker execution
- No additional optimizer families beyond min-variance
- No historical constituent database
- v1.0.0 (not later code) was tested with large SEC data on a 4 GB Linux machine: up to 189,021 facts
  and 24,095 filings in one database, which is the supported size ([details](docs/releases/v1.0.0.md))
- Not tested in any version so far: recovery after the program is killed while it is saving. Back up your database

## License

MIT
