# Roadmap

The approved planning entry point is [PROJECT.md](../PROJECT.md). Candidate implementation, review, integration, CI, qualification and release are distinct statuses; see [readiness](releases/v1.0-readiness.md).

Current candidate status (2026-10-30): the optional local synthetic research demo and
hardening are implemented on stacked draft branches. v1.0 publication remains blocked by
SEC capacity qualification, crash qualification and final integration approval. See
[release readiness](releases/v1.0-readiness.md) for evidence and exact boundaries.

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

### v1.0 (release candidate `1.0.0`; GitHub Release not published yet)

Latest **published** release remains **v0.3.2** until the annotated `v1.0.0` tag
and GitHub Release are explicitly approved after review.

* Milestone 1: typed ResearchStrategy JSON + `research validate|run|show` (**implemented in candidate**)
* Milestone 2: standalone HTML research report + deterministic JSON export
  (`research report|export`) (**implemented in candidate**)
* Milestone 3: productization, offline synthetic demo, docs, version `1.0.0`
  (**this release candidate**)
* Interface freeze: CLI, typed strategy JSON, persisted results and offline HTML/JSON remain authoritative. The existing optional local Streamlit synthetic demo uses the same services; no hosted product or new UI scope is implied.
* Release notes: `docs/releases/v1.0.0.md`
