# Roadmap

The approved planning entry point is [PROJECT.md](../PROJECT.md). See [readiness](releases/v1.0-readiness.md) for what was and was not checked.

Status (2026-12-25): v1.0.0 is feature complete. The owner decided to release it without a
completed capacity test (E4) or crash test (E5), and accepts both as known limitations. E4 was
attempted on 2026-12-21 on an older commit and failed at its first case; the cause was fixed. A
second start on 2026-12-25 was stopped by the owner before any case finished. E5 was never run.
Whether v1.0.0 is published yet is shown on
[GitHub Releases](https://github.com/ManpreetS2/EquityTrace/releases).

### v0.1

* SEC ingestion
* Point-in-time storage
* CLI
* DuckDB

### v0.2

* Canonical financial statements
* XBRL concept mapping registry
* Annual / quarterly normalization + YTD derivation
* Restatement / amendment-aware snapshots
* Revenue growth
* Operating-margin change
* Free cash flow (+ FCF yield when market cap supplied)
* Debt change
* ROA
* Accrual quality
* Basic quality score
* Cross-sectional ranking
* CLI: `statements`, `factor`, `factors`, `rank`

### v0.3a / v0.3.0 — Market data foundation (completed)

* Provider-neutral daily OHLCV ingestion
* Twelve Data `/time_series` implementation
* Raw (`adjust=none`) and provider-adjusted (`adjust=all`) storage
* Market instruments + provider symbol mappings
* Point-in-time shares outstanding from SEC facts
* Historically safe market-cap calculations
* SPY / ETF benchmark price support
* CLI: `market ingest`, `market prices`, `market cap`, `market cap-series`

### v0.3b / v0.3.1 — Valuation, momentum, and risk (completed)

* Native FCF yield using stored PIT market cap
* P/E, price-to-sales, price-to-book
* 12-1 momentum; 1y volatility, beta, and max drawdown
* PIT-safe market metric ranking (beta has no default direction)
* Adversarial correctness hardening for valuation and market-window metrics
* CLI: `market analytics`, `market rank-metric`
* Formulas: `docs/metrics.md`

### v0.3c / v0.3.2 — Portfolio construction and backtesting (completed)

Native weight-return research backtester released as **v0.3.2**. Includes the
narrow skfolio minimum-variance adapter.

* Latest-FY factor selection per security/ticker and exact top-N
* Equal weight, inverse-volatility, and skfolio-backed minimum-variance baselines
* Reference-calendar decision vs target-effective timing
* Explicit schedules fail closed; monthly/quarterly use last in-window sessions
* Same-issuer multi-security universes are unavailable (no share-class guess)
* Weight drift, gross turnover, symmetric bps costs
* Equity curve, compact metrics, leakage audit, DuckDB persistence
* Native backtests currently require `adjustment_mode=all`
* CLI: `portfolio backtest`

Not in v0.3c: HRP, Black-Litterman, CVaR, risk budgeting, max-turnover
optimization, or skfolio transaction-cost modeling (EquityTrace costs stay native).

### v1.0 / v1.0.0

* Milestone 1: typed ResearchStrategy JSON + `research validate|run|show` (completed)
* Milestone 2: standalone HTML research report + deterministic JSON export
  (`research report|export`) (completed)
* Milestone 3: productization, offline synthetic demo, docs, version `1.0.0` (completed)
* Not completed, accepted by the owner: capacity test on a 4 GB machine (E4) and
  process-kill crash test (E5)
* Interface freeze: CLI, typed strategy JSON, persisted results and offline HTML/JSON remain authoritative. The existing optional local Streamlit synthetic demo uses the same services; no hosted product or new UI scope is implied.
* Release notes: `docs/releases/v1.0.0.md`

### After v1.0

Bug fixes that are drafted but not in v1.0.0 are listed as known issues in the
[release notes](releases/v1.0.0.md). E4 and E5 can still be run later; each needs a new
owner authorization.
