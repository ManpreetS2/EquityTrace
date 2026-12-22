"""DuckDB connection helpers and schema initialization."""

from __future__ import annotations

import logging
import shutil
import signal
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from types import FrameType

import duckdb

from equitytrace.models import compute_fact_id

# DuckDB currently requires the ``pytz`` package at runtime when reading
# TIMESTAMPTZ columns into Python, even though application code uses zoneinfo.
logger = logging.getLogger(__name__)

# One SEC filing can name several issuers (for example an ownership report filed under both the
# holder and the company), so the accession number alone does not identify a row.
_FILINGS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS filings (
    accession_number VARCHAR NOT NULL,
    cik VARCHAR NOT NULL,
    form VARCHAR NOT NULL,
    filing_date DATE NOT NULL,
    report_date DATE,
    acceptance_datetime TIMESTAMPTZ,
    available_at TIMESTAMPTZ NOT NULL,
    primary_document VARCHAR,
    file_number VARCHAR,
    film_number VARCHAR,
    is_xbrl BOOLEAN NOT NULL DEFAULT FALSE,
    is_inline_xbrl BOOLEAN NOT NULL DEFAULT FALSE,
    source_url VARCHAR,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (cik, accession_number),
    FOREIGN KEY (cik) REFERENCES issuers(cik)
);
"""

SCHEMA_SQL = (
    """
CREATE TABLE IF NOT EXISTS issuers (
    cik VARCHAR PRIMARY KEY,
    legal_name VARCHAR NOT NULL,
    entity_type VARCHAR,
    sic VARCHAR,
    sic_description VARCHAR,
    fiscal_year_end VARCHAR,
    state_of_incorporation VARCHAR,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS securities (
    ticker VARCHAR NOT NULL,
    cik VARCHAR NOT NULL,
    title VARCHAR,
    exchange VARCHAR,
    is_primary BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (ticker, cik),
    FOREIGN KEY (cik) REFERENCES issuers(cik)
);

"""
    + _FILINGS_TABLE_SQL
    + """
CREATE TABLE IF NOT EXISTS financial_facts (
    fact_id VARCHAR PRIMARY KEY,
    cik VARCHAR NOT NULL,
    taxonomy VARCHAR NOT NULL,
    concept VARCHAR NOT NULL,
    label VARCHAR,
    description VARCHAR,
    unit VARCHAR NOT NULL,
    value DOUBLE NOT NULL,
    start_date DATE,
    end_date DATE,
    filing_date DATE,
    acceptance_datetime TIMESTAMPTZ,
    available_at TIMESTAMPTZ NOT NULL,
    accession_number VARCHAR,
    form VARCHAR,
    fiscal_year INTEGER,
    fiscal_period VARCHAR,
    frame VARCHAR,
    source_url VARCHAR,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (cik) REFERENCES issuers(cik)
);

CREATE TABLE IF NOT EXISTS ingestion_runs (
    run_id VARCHAR PRIMARY KEY,
    ticker VARCHAR NOT NULL,
    cik VARCHAR NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ,
    status VARCHAR NOT NULL,
    issuer_count INTEGER NOT NULL DEFAULT 0,
    security_count INTEGER NOT NULL DEFAULT 0,
    filing_count INTEGER NOT NULL DEFAULT 0,
    fact_count INTEGER NOT NULL DEFAULT 0,
    error_message VARCHAR,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_securities_cik ON securities(cik);
CREATE INDEX IF NOT EXISTS idx_securities_ticker ON securities(ticker);
CREATE INDEX IF NOT EXISTS idx_filings_accession ON filings(accession_number);
CREATE INDEX IF NOT EXISTS idx_filings_cik ON filings(cik);
CREATE INDEX IF NOT EXISTS idx_filings_form ON filings(form);
CREATE INDEX IF NOT EXISTS idx_filings_available_at ON filings(available_at);
CREATE INDEX IF NOT EXISTS idx_facts_cik ON financial_facts(cik);
CREATE INDEX IF NOT EXISTS idx_facts_concept ON financial_facts(concept);
CREATE INDEX IF NOT EXISTS idx_facts_available_at ON financial_facts(available_at);
CREATE INDEX IF NOT EXISTS idx_facts_accession ON financial_facts(accession_number);
CREATE INDEX IF NOT EXISTS idx_ingestion_runs_finished ON ingestion_runs(finished_at);

-- v0.2 additive tables (idempotent; safe for existing v0.1 databases)
CREATE TABLE IF NOT EXISTS schema_migrations (
    version VARCHAR PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    notes VARCHAR
);

CREATE TABLE IF NOT EXISTS factor_runs (
    run_id VARCHAR PRIMARY KEY,
    ticker VARCHAR NOT NULL,
    cik VARCHAR NOT NULL,
    factor_name VARCHAR NOT NULL,
    fiscal_year INTEGER NOT NULL,
    fiscal_period VARCHAR NOT NULL,
    as_of TIMESTAMPTZ NOT NULL,
    status VARCHAR NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS factor_values (
    ticker VARCHAR NOT NULL,
    cik VARCHAR NOT NULL,
    factor_name VARCHAR NOT NULL,
    fiscal_year INTEGER NOT NULL,
    fiscal_period VARCHAR NOT NULL,
    as_of TIMESTAMPTZ NOT NULL,
    value DOUBLE,
    valid BOOLEAN NOT NULL,
    inputs_json VARCHAR,
    source_filings_json VARCHAR,
    warnings_json VARCHAR,
    market_input_json VARCHAR,
    unavailable_reason VARCHAR,
    ranking_direction VARCHAR NOT NULL,
    run_id VARCHAR,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (ticker, factor_name, fiscal_year, fiscal_period, as_of)
);

CREATE INDEX IF NOT EXISTS idx_factor_values_factor ON factor_values(factor_name);
CREATE INDEX IF NOT EXISTS idx_factor_values_as_of ON factor_values(as_of);
CREATE INDEX IF NOT EXISTS idx_factor_runs_ticker ON factor_runs(ticker);

-- v0.3a additive tables (idempotent; safe for existing v0.1/v0.2 databases)
--
-- Note: canonical_symbol is UNIQUE in v0.3a. This assumes one active display
-- ticker per instrument and does not model historical ticker reuse across
-- issuers. instrument_id remains the stable primary key; a future migration
-- may relax the symbol uniqueness once ticker-history workflows exist.
CREATE TABLE IF NOT EXISTS market_instruments (
    instrument_id VARCHAR PRIMARY KEY,
    canonical_symbol VARCHAR NOT NULL UNIQUE,
    asset_type VARCHAR NOT NULL,
    security_ticker VARCHAR,
    issuer_cik VARCHAR,
    exchange VARCHAR,
    mic_code VARCHAR,
    currency VARCHAR NOT NULL DEFAULT 'USD',
    exchange_timezone VARCHAR NOT NULL DEFAULT 'America/New_York',
    -- False until a trusted provider response confirms currency/timezone.
    -- Creation defaults (USD / America/New_York) are placeholders until then.
    market_metadata_confirmed BOOLEAN NOT NULL DEFAULT FALSE,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL
);

-- mapping_id is the primary key so the same provider_symbol can be reused
-- historically by different instruments after a prior mapping expires.
CREATE TABLE IF NOT EXISTS market_symbol_mappings (
    mapping_id VARCHAR PRIMARY KEY,
    instrument_id VARCHAR NOT NULL,
    provider VARCHAR NOT NULL,
    provider_symbol VARCHAR NOT NULL,
    valid_from DATE,
    valid_to DATE,
    is_primary BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL
    -- Intentionally no FOREIGN KEY to market_instruments: DuckDB rejects parent-row
    -- UPDATEs while FK children exist, which blocks safe instrument enrichment.
);

CREATE TABLE IF NOT EXISTS daily_price_bars (
    instrument_id VARCHAR NOT NULL,
    provider VARCHAR NOT NULL,
    trading_date DATE NOT NULL,
    adjustment_mode VARCHAR NOT NULL,
    open DECIMAL(18, 6) NOT NULL,
    high DECIMAL(18, 6) NOT NULL,
    low DECIMAL(18, 6) NOT NULL,
    close DECIMAL(18, 6) NOT NULL,
    volume BIGINT NOT NULL,
    currency VARCHAR NOT NULL DEFAULT 'USD',
    exchange_timezone VARCHAR NOT NULL DEFAULT 'America/New_York',
    available_at TIMESTAMPTZ NOT NULL,
    fetched_at TIMESTAMPTZ NOT NULL,
    source_metadata_json VARCHAR,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (instrument_id, provider, trading_date, adjustment_mode)
    -- No FK: see market_symbol_mappings note (DuckDB parent UPDATE limitation).
);

CREATE TABLE IF NOT EXISTS market_data_runs (
    run_id VARCHAR PRIMARY KEY,
    provider VARCHAR NOT NULL,
    instrument_id VARCHAR NOT NULL,
    requested_start_date DATE NOT NULL,
    requested_end_date DATE NOT NULL,
    adjustment_modes_json VARCHAR NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ,
    status VARCHAR NOT NULL,
    raw_row_count INTEGER NOT NULL DEFAULT 0,
    inserted_row_count INTEGER NOT NULL DEFAULT 0,
    updated_row_count INTEGER NOT NULL DEFAULT 0,
    unchanged_row_count INTEGER NOT NULL DEFAULT 0,
    rejected_row_count INTEGER NOT NULL DEFAULT 0,
    error_summary VARCHAR,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    -- No FK: see market_symbol_mappings note (DuckDB parent UPDATE limitation).
);

CREATE INDEX IF NOT EXISTS idx_market_instruments_symbol ON market_instruments(canonical_symbol);
CREATE INDEX IF NOT EXISTS idx_market_instruments_cik ON market_instruments(issuer_cik);
CREATE INDEX IF NOT EXISTS idx_market_mappings_instrument ON market_symbol_mappings(instrument_id);
CREATE INDEX IF NOT EXISTS idx_market_mappings_provider_symbol
    ON market_symbol_mappings(provider, provider_symbol);
CREATE INDEX IF NOT EXISTS idx_daily_bars_date ON daily_price_bars(trading_date);
CREATE INDEX IF NOT EXISTS idx_daily_bars_available_at ON daily_price_bars(available_at);
CREATE INDEX IF NOT EXISTS idx_market_data_runs_instrument ON market_data_runs(instrument_id);

-- v1.0.0-a additive tables: verified stock-split events + coverage (issue #22).
-- Empty event lists do not imply no splits; only a verified coverage row certifies
-- the absence of events inside its [coverage_start, coverage_end] interval.
CREATE TABLE IF NOT EXISTS stock_split_events (
    event_id VARCHAR PRIMARY KEY,
    instrument_id VARCHAR NOT NULL,
    provider VARCHAR NOT NULL,
    provider_symbol VARCHAR NOT NULL,
    effective_date DATE NOT NULL,
    from_factor VARCHAR NOT NULL,
    to_factor VARCHAR NOT NULL,
    share_multiplier VARCHAR NOT NULL,
    source_ratio VARCHAR,
    description VARCHAR,
    available_at TIMESTAMPTZ NOT NULL,
    retrieved_at TIMESTAMPTZ NOT NULL,
    source_metadata_json VARCHAR,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL
    -- No FK: see market_symbol_mappings note (DuckDB parent UPDATE limitation).
);

CREATE TABLE IF NOT EXISTS stock_split_coverage (
    coverage_id VARCHAR PRIMARY KEY,
    instrument_id VARCHAR NOT NULL,
    provider VARCHAR NOT NULL,
    provider_symbol VARCHAR NOT NULL,
    coverage_start DATE NOT NULL,
    coverage_end DATE NOT NULL,
    status VARCHAR NOT NULL,
    completeness_basis VARCHAR NOT NULL,
    limitations_json VARCHAR,
    retrieved_at TIMESTAMPTZ NOT NULL,
    source_metadata_json VARCHAR,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL
    -- No FK: see market_symbol_mappings note (DuckDB parent UPDATE limitation).
);

CREATE INDEX IF NOT EXISTS idx_stock_split_events_instrument
    ON stock_split_events(instrument_id, effective_date);
CREATE INDEX IF NOT EXISTS idx_stock_split_events_available
    ON stock_split_events(available_at);
CREATE INDEX IF NOT EXISTS idx_stock_split_coverage_instrument
    ON stock_split_coverage(instrument_id, coverage_start, coverage_end);

-- v0.3c additive tables (idempotent; safe for existing v0.3.1 databases)
CREATE TABLE IF NOT EXISTS portfolio_runs (
    run_id VARCHAR PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ,
    status VARCHAR NOT NULL,
    failure_reason VARCHAR,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    schedule VARCHAR NOT NULL,
    calendar_symbol VARCHAR NOT NULL,
    benchmark_symbol VARCHAR,
    factor_name VARCHAR NOT NULL,
    top_n INTEGER NOT NULL,
    baseline VARCHAR NOT NULL,
    cost_bps DOUBLE NOT NULL,
    initial_nav DOUBLE NOT NULL,
    provider VARCHAR NOT NULL,
    adjustment_mode VARCHAR NOT NULL,
    warnings_json VARCHAR,
    audit_json VARCHAR,
    package_version VARCHAR NOT NULL,
    request_json VARCHAR,
    final_nav DOUBLE,
    metrics_json VARCHAR
);

CREATE TABLE IF NOT EXISTS portfolio_rebalances (
    run_id VARCHAR NOT NULL,
    decision_at TIMESTAMPTZ NOT NULL,
    target_effective_at TIMESTAMPTZ NOT NULL,
    status VARCHAR NOT NULL,
    reason VARCHAR,
    pre_cost_nav DOUBLE NOT NULL,
    post_cost_nav DOUBLE NOT NULL,
    gross_turnover DOUBLE NOT NULL,
    cost_amount DOUBLE NOT NULL,
    PRIMARY KEY (run_id, decision_at),
    UNIQUE (run_id, target_effective_at)
);

CREATE TABLE IF NOT EXISTS portfolio_weight_transitions (
    run_id VARCHAR NOT NULL,
    decision_at TIMESTAMPTZ NOT NULL,
    target_effective_at TIMESTAMPTZ NOT NULL,
    symbol VARCHAR NOT NULL,
    instrument_id VARCHAR NOT NULL,
    current_weight_before DOUBLE NOT NULL,
    target_weight_after DOUBLE NOT NULL,
    delta_weight DOUBLE NOT NULL,
    gross_notional DOUBLE NOT NULL,
    allocated_cost DOUBLE NOT NULL,
    signal_value DOUBLE,
    signal_rank INTEGER,
    signal_period VARCHAR,
    signal_provenance_json VARCHAR,
    PRIMARY KEY (run_id, decision_at, symbol)
);

CREATE TABLE IF NOT EXISTS portfolio_equity (
    run_id VARCHAR NOT NULL,
    valuation_at TIMESTAMPTZ NOT NULL,
    nav DOUBLE NOT NULL,
    cash_weight DOUBLE NOT NULL,
    drawdown DOUBLE NOT NULL,
    benchmark_nav DOUBLE,
    PRIMARY KEY (run_id, valuation_at)
);

CREATE INDEX IF NOT EXISTS idx_portfolio_rebalances_run ON portfolio_rebalances(run_id);
CREATE INDEX IF NOT EXISTS idx_portfolio_transitions_run ON portfolio_weight_transitions(run_id);
CREATE INDEX IF NOT EXISTS idx_portfolio_equity_run ON portfolio_equity(run_id);
"""
)


class NotADatabaseError(duckdb.IOException):
    """The database path names an existing file that is not a DuckDB database."""


def _require_file_backed(conn: duckdb.DuckDBPyConnection, path: Path) -> None:
    """Reject a path DuckDB opened as something other than a database file.

    It opens some files (``.json``, ``.csv``) as views of an in-memory database, so writes
    would appear to succeed and be lost. Ask DuckDB rather than reading the file: on POSIX,
    closing any other handle on a database drops this process's lock on it.
    """
    row = conn.execute(
        "SELECT path FROM duckdb_databases() WHERE database_name = current_database()"
    ).fetchone()
    if row is None or row[0] is None:
        conn.close()
        raise NotADatabaseError(f"{path} is not a valid DuckDB database file.")


# One writable open at a time, so no thread sees a database before it has been made safe.
_OPEN_LOCK = threading.Lock()


def _secure_replayed_log(conn: duckdb.DuckDBPyConnection) -> None:
    """CHECKPOINT a newly loaded database before anything else can lose replayed index entries.

    DuckDB 1.5 replays a left-over ``.wal`` when it loads a database, and the next checkpoint
    (the one on close included) drops the replayed index entries unless the indexes were read
    first; a CHECKPOINT issued first keeps them.
    """
    try:
        # connect() turns this setting off for the whole loaded database, so the default means
        # that no earlier connect() has secured it. Later connections must not CHECKPOINT:
        # another one may have a write transaction open.
        row = conn.execute("SELECT current_setting('preserve_insertion_order')").fetchone()
        if row is not None and row[0]:
            conn.execute("CHECKPOINT")
    except BaseException:
        # Closing would checkpoint again and lose the entries: leave the log for the next open.
        # After a fatal error DuckDB refuses the PRAGMA, and also writes nothing on close.
        with suppress(duckdb.Error):
            conn.execute("PRAGMA disable_checkpoint_on_shutdown")
        conn.close()
        raise


@contextmanager
def _deferred_sigint() -> Iterator[None]:
    """Hold Ctrl-C back until the open has been made safe (only the main thread receives it)."""
    handler = signal.getsignal(signal.SIGINT)
    if threading.current_thread() is not threading.main_thread() or not callable(handler):
        yield
        return
    pending: list[tuple[int, FrameType | None]] = []
    signal.signal(signal.SIGINT, lambda *args: pending.append(args))
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, handler)
        if pending:
            handler(*pending[0])


class Database:
    """Thin wrapper around a DuckDB database file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def connect(self, *, read_only: bool = False) -> duckdb.DuckDBPyConnection:
        """Open a new DuckDB connection. Caller owns and must close it."""
        if read_only:
            # Read-only replays the log in memory and never writes the database.
            conn = self._open(read_only=True)
            _require_file_backed(conn, self.path)
            return conn
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _OPEN_LOCK, _deferred_sigint():
            conn = self._open(read_only=False)
            # Before any other query: a failure past this point must not lose replayed entries.
            _secure_replayed_log(conn)
            _require_file_backed(conn, self.path)
            # Reduce DuckDB peak memory during large Company Facts upserts.
            conn.execute("SET preserve_insertion_order=false")
            conn.execute("SET threads=2")
        return conn

    def _open(self, *, read_only: bool) -> duckdb.DuckDBPyConnection:
        try:
            return duckdb.connect(str(self.path), read_only=read_only)
        except duckdb.IOException as exc:
            if "not a valid DuckDB database file" not in str(exc):
                raise
            raise NotADatabaseError(f"{self.path} is not a valid DuckDB database file.") from exc
        except duckdb.CatalogException as exc:
            if "in-memory database in read-only mode" not in str(exc):
                raise
            raise NotADatabaseError(f"{self.path} is not a valid DuckDB database file.") from exc

    @contextmanager
    def session(self, *, read_only: bool = False) -> Iterator[duckdb.DuckDBPyConnection]:
        """Context-managed DuckDB connection."""
        conn = self.connect(read_only=read_only)
        try:
            yield conn
        finally:
            conn.close()

    def initialize(self) -> None:
        """Create tables and indexes idempotently."""
        with _OPEN_LOCK:
            _recover_unreplayable_log(self.path)
        with self.session() as conn:
            conn.execute(SCHEMA_SQL)
            _ensure_market_symbol_mapping_schema(conn)
            _ensure_market_child_tables_without_fk(conn)
            _ensure_market_instrument_metadata_confirmed(conn)
            _ensure_factor_values_market_input(conn)
            _ensure_filings_issuer_key(conn)
            conn.execute(
                """
                INSERT INTO schema_migrations (version, notes)
                VALUES (?, ?)
                ON CONFLICT (version) DO NOTHING
                """,
                ["0.2.0", "Canonical statements and fundamental factors"],
            )
            conn.execute(
                """
                INSERT INTO schema_migrations (version, notes)
                VALUES (?, ?)
                ON CONFLICT (version) DO NOTHING
                """,
                [
                    "0.3.0-a",
                    "Market-data foundation: prices, instruments, market cap",
                ],
            )
            # Preserve legacy label if an earlier uncommitted draft used it.
            conn.execute(
                """
                INSERT INTO schema_migrations (version, notes)
                VALUES (?, ?)
                ON CONFLICT (version) DO NOTHING
                """,
                [
                    "0.3.0a",
                    "Legacy alias for 0.3.0-a market-data foundation",
                ],
            )
            conn.execute(
                """
                INSERT INTO schema_migrations (version, notes)
                VALUES (?, ?)
                ON CONFLICT (version) DO NOTHING
                """,
                [
                    "0.3.0-a1",
                    "Drop market child FKs to allow instrument enrichment under DuckDB",
                ],
            )
            conn.execute(
                """
                INSERT INTO schema_migrations (version, notes)
                VALUES (?, ?)
                ON CONFLICT (version) DO NOTHING
                """,
                [
                    "0.3.0-a2",
                    "Confirm instrument market metadata separately from creation defaults",
                ],
            )
            conn.execute(
                """
                INSERT INTO schema_migrations (version, notes)
                VALUES (?, ?)
                ON CONFLICT (version) DO NOTHING
                """,
                [
                    "0.3.0-b",
                    "Nullable market_input_json on factor_values for valuation provenance",
                ],
            )
            conn.execute(
                """
                INSERT INTO schema_migrations (version, notes)
                VALUES (?, ?)
                ON CONFLICT (version) DO NOTHING
                """,
                [
                    "0.3.0-c",
                    "Native portfolio backtest runs, rebalances, transitions, equity",
                ],
            )
            conn.execute(
                """
                INSERT INTO schema_migrations (version, notes)
                VALUES (?, ?)
                ON CONFLICT (version) DO NOTHING
                """,
                [
                    "1.0.0-a",
                    "Verified stock-split events and coverage for split-safe market cap",
                ],
            )
            conn.execute(
                """
                INSERT INTO schema_migrations (version, notes)
                VALUES (?, ?)
                ON CONFLICT (version) DO NOTHING
                """,
                [
                    "1.0.0-b",
                    "Key filings by issuer and accession number so shared filings are kept",
                ],
            )
            _ensure_exact_fact_ids(conn)
        logger.info("Initialized DuckDB schema at %s", self.path)


_FACT_ID_COLUMNS = (
    "cik",
    "taxonomy",
    "concept",
    "unit",
    "start_date",
    "end_date",
    "accession_number",
    "form",
    "fiscal_year",
    "fiscal_period",
    "frame",
    "value",
)


def _ensure_exact_fact_ids(conn: duckdb.DuckDBPyConnection) -> None:
    """Once per database, re-key facts whose ID was built from a rounded value.

    Only values that ten significant digits cannot hold exactly are affected. A
    fact that was already dropped as a duplicate comes back only on re-ingest.
    """
    version = "1.1.0-a"
    if conn.execute("SELECT 1 FROM schema_migrations WHERE version = ?", [version]).fetchone():
        return
    conn.execute("BEGIN TRANSACTION")
    try:
        cursor = conn.execute(f"SELECT fact_id, {', '.join(_FACT_ID_COLUMNS)} FROM financial_facts")
        renamed: list[list[str]] = []
        while rows := cursor.fetchmany(10_000):
            for old_id, *values in rows:
                fact = dict(zip(_FACT_ID_COLUMNS, values, strict=True))
                if float(f"{fact['value']:.10g}") != fact["value"]:
                    renamed.append([compute_fact_id(fact), old_id])
        if renamed:
            conn.executemany("UPDATE financial_facts SET fact_id = ? WHERE fact_id = ?", renamed)
            logger.info("Re-keyed %d facts whose IDs used a rounded value", len(renamed))
        conn.execute(
            "INSERT INTO schema_migrations (version, notes) VALUES (?, ?)",
            [version, "Fact IDs use the exact value"],
        )
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _recover_unreplayable_log(path: Path) -> None:
    """Reopen a database left by an upgrade that was stopped partway (#106).

    DuckDB 1.5 cannot replay some schema changes from its write-ahead log when it opens the
    file directly, so every command fails. Attaching the file to an in-memory database replays
    the same log. The database and its logs are copied aside first.
    """
    path = path.resolve()  # DuckDB keeps the log beside a link's target.
    log = Path(f"{path}.wal")
    if not log.exists():
        return
    try:
        # Read-only, so a failed replay leaves both files exactly as they were.
        duckdb.connect(str(path), read_only=True).close()
        return
    except duckdb.ConnectionException:
        return  # This process already has it open, so its log has been replayed.
    except duckdb.Error as exc:
        if "replaying WAL file" not in str(exc):
            return  # Not this problem; the ordinary open that follows behaves as it always has.
    # A read-only open also fails on some logs that a normal open replays without trouble.
    logs = (log, Path(f"{log}.checkpoint"), Path(f"{log}.recovery"))
    if _opens_from_a_copy(path, logs):
        return
    # A new name for every attempt: a rerun must not overwrite the copies of an earlier one.
    stamp = time.time_ns()
    # DuckDB can leave further logs beside the main one, and replaying it may consume them.
    for part in (path, *logs):
        if part.exists():
            _copy_whole(part, Path(f"{part}.{stamp}.before-recovery"))
    logger.warning(
        "Recovering %s after an interrupted upgrade; copies kept as *.%s.before-recovery",
        path,
        stamp,
    )
    with _deferred_sigint():
        conn = duckdb.connect()
        try:
            quoted = str(path).replace("'", "''")
            conn.execute(f"ATTACH '{quoted}' AS recovering")
            # As in _secure_replayed_log: CHECKPOINT first, or replayed index entries are lost.
            conn.execute("CHECKPOINT recovering")
        except BaseException:
            with suppress(duckdb.Error):
                conn.execute("PRAGMA disable_checkpoint_on_shutdown")
            raise
        finally:
            conn.close()


def _opens_from_a_copy(path: Path, logs: tuple[Path, ...]) -> bool:
    """True unless a normal open cannot replay the log either. Tried on a throwaway copy."""
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=f".{path.name}.check-") as scratch:
        for part in (path, *logs):
            if part.exists():
                shutil.copy2(part, Path(scratch) / part.name)
        try:
            duckdb.connect(str(Path(scratch) / path.name)).close()
        except duckdb.Error as exc:
            return "replaying WAL file" not in str(exc)
    return True


def _copy_whole(source: Path, target: Path) -> None:
    """Copy so that `target` is either complete or absent, even if the disk fills up."""
    partial = Path(f"{target}.partial")
    try:
        shutil.copy2(source, partial)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)


_FILINGS_COLUMNS = (
    "accession_number, cik, form, filing_date, report_date, acceptance_datetime, available_at, "
    "primary_document, file_number, film_number, is_xbrl, is_inline_xbrl, source_url, "
    "created_at, updated_at"
)
_FILINGS_INDEXES = {
    "idx_filings_accession": "accession_number",
    "idx_filings_cik": "cik",
    "idx_filings_form": "form",
    "idx_filings_available_at": "available_at",
}


def _ensure_filings_issuer_key(conn: duckdb.DuckDBPyConnection) -> None:
    """Rebuild filings tables keyed by accession number alone; all rows are kept.

    The rebuild is one transaction: any failure leaves the original table in place.
    """
    row = conn.execute(
        """
        SELECT constraint_column_names FROM duckdb_constraints()
        WHERE database_name = current_database() AND schema_name = 'main'
          AND table_name = 'filings' AND constraint_type = 'PRIMARY KEY'
        """
    ).fetchone()
    if row is not None and list(row[0]) == ["cik", "accession_number"]:
        return
    # DuckDB 1.5 cannot replay this DROP TABLE from its write-ahead log, so a crash after COMMIT
    # would leave a file that no longer opens. A zero threshold makes COMMIT write the database
    # file itself instead of leaving the change in the log. That only works while no other
    # connection in this process has an open transaction, so upgrade before opening any.
    conn.execute("SET checkpoint_threshold = '0KB'")
    conn.execute("BEGIN TRANSACTION")
    try:
        conn.execute(f"CREATE TEMP TABLE filings_rekey AS SELECT {_FILINGS_COLUMNS} FROM filings")
        conn.execute("DROP TABLE filings")
        conn.execute(_FILINGS_TABLE_SQL)
        conn.execute(
            f"INSERT INTO filings ({_FILINGS_COLUMNS}) SELECT {_FILINGS_COLUMNS} FROM filings_rekey"
        )
        for index, column in _FILINGS_INDEXES.items():
            conn.execute(f"CREATE INDEX {index} ON filings({column})")
        conn.execute("DROP TABLE filings_rekey")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute("RESET checkpoint_threshold")


def _ensure_factor_values_market_input(conn: duckdb.DuckDBPyConnection) -> None:
    """Add market_input_json when upgrading pre-v0.3b factor_values tables."""
    tables = {str(r[0]) for r in conn.execute("SHOW TABLES").fetchall()}
    if "factor_values" not in tables:
        return
    cols = _table_columns(conn, "factor_values")
    if "market_input_json" in cols:
        return
    conn.execute("ALTER TABLE factor_values ADD COLUMN market_input_json VARCHAR")


def _ensure_market_instrument_metadata_confirmed(conn: duckdb.DuckDBPyConnection) -> None:
    """Add market_metadata_confirmed when upgrading pre-0.3.0-a2 schemas."""
    tables = {str(r[0]) for r in conn.execute("SHOW TABLES").fetchall()}
    if "market_instruments" not in tables:
        return
    cols = _table_columns(conn, "market_instruments")
    if "market_metadata_confirmed" in cols:
        return
    conn.execute(
        """
        ALTER TABLE market_instruments
        ADD COLUMN market_metadata_confirmed BOOLEAN DEFAULT FALSE
        """
    )
    conn.execute(
        """
        UPDATE market_instruments
        SET market_metadata_confirmed = FALSE
        WHERE market_metadata_confirmed IS NULL
        """
    )


def _table_columns(conn: duckdb.DuckDBPyConnection, table: str) -> set[str]:
    rows = conn.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_name = ?
        """,
        [table],
    ).fetchall()
    return {str(r[0]).lower() for r in rows}


def _ensure_market_symbol_mapping_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Upgrade pre-mapping_id market_symbol_mappings without destroying data."""
    tables = {str(r[0]) for r in conn.execute("SHOW TABLES").fetchall()}
    if "market_symbol_mappings" not in tables:
        return
    cols = _table_columns(conn, "market_symbol_mappings")
    if "mapping_id" in cols:
        return
    conn.execute(
        """
        CREATE TABLE market_symbol_mappings_v03a (
            mapping_id VARCHAR PRIMARY KEY,
            instrument_id VARCHAR NOT NULL,
            provider VARCHAR NOT NULL,
            provider_symbol VARCHAR NOT NULL,
            valid_from DATE,
            valid_to DATE,
            is_primary BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMPTZ NOT NULL
        )
        """
    )
    conn.execute(
        """
        INSERT INTO market_symbol_mappings_v03a (
            mapping_id, instrument_id, provider, provider_symbol,
            valid_from, valid_to, is_primary, created_at, updated_at
        )
        SELECT
            md5(provider || ':' || provider_symbol || ':' || instrument_id),
            instrument_id, provider, provider_symbol,
            valid_from, valid_to, is_primary, created_at, updated_at
        FROM market_symbol_mappings
        """
    )
    conn.execute("DROP TABLE market_symbol_mappings")
    conn.execute("ALTER TABLE market_symbol_mappings_v03a RENAME TO market_symbol_mappings")
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_market_mappings_instrument
        ON market_symbol_mappings(instrument_id)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_market_mappings_provider_symbol
        ON market_symbol_mappings(provider, provider_symbol)
        """
    )


def _table_has_fk_to_instruments(conn: duckdb.DuckDBPyConnection, table: str) -> bool:
    rows = conn.execute(
        """
        SELECT constraint_name
        FROM information_schema.table_constraints
        WHERE table_name = ?
          AND constraint_type = 'FOREIGN KEY'
        """,
        [table],
    ).fetchall()
    return any("instrument_id" in str(r[0]).lower() for r in rows)


def _rebuild_table_without_fk(
    conn: duckdb.DuckDBPyConnection,
    *,
    table: str,
    create_sql: str,
) -> None:
    tmp = f"{table}_nofk"
    conn.execute(create_sql)
    conn.execute(f"INSERT INTO {tmp} SELECT * FROM {table}")
    conn.execute(f"DROP TABLE {table}")
    conn.execute(f"ALTER TABLE {tmp} RENAME TO {table}")


def _ensure_market_child_tables_without_fk(conn: duckdb.DuckDBPyConnection) -> None:
    """Rebuild market child tables without FKs so instrument enrichment can UPDATE.

    DuckDB rejects UPDATEs to parent rows that are referenced by foreign keys.
    Referential integrity for these tables is enforced in application code.
    """
    tables = {str(r[0]) for r in conn.execute("SHOW TABLES").fetchall()}
    if "market_symbol_mappings" in tables and _table_has_fk_to_instruments(
        conn, "market_symbol_mappings"
    ):
        _rebuild_table_without_fk(
            conn,
            table="market_symbol_mappings",
            create_sql="""
            CREATE TABLE market_symbol_mappings_nofk (
                mapping_id VARCHAR PRIMARY KEY,
                instrument_id VARCHAR NOT NULL,
                provider VARCHAR NOT NULL,
                provider_symbol VARCHAR NOT NULL,
                valid_from DATE,
                valid_to DATE,
                is_primary BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMPTZ NOT NULL
            )
            """,
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_market_mappings_instrument
            ON market_symbol_mappings(instrument_id)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_market_mappings_provider_symbol
            ON market_symbol_mappings(provider, provider_symbol)
            """
        )
    if "daily_price_bars" in tables and _table_has_fk_to_instruments(conn, "daily_price_bars"):
        _rebuild_table_without_fk(
            conn,
            table="daily_price_bars",
            create_sql="""
            CREATE TABLE daily_price_bars_nofk (
                instrument_id VARCHAR NOT NULL,
                provider VARCHAR NOT NULL,
                trading_date DATE NOT NULL,
                adjustment_mode VARCHAR NOT NULL,
                open DECIMAL(18, 6) NOT NULL,
                high DECIMAL(18, 6) NOT NULL,
                low DECIMAL(18, 6) NOT NULL,
                close DECIMAL(18, 6) NOT NULL,
                volume BIGINT NOT NULL,
                currency VARCHAR NOT NULL DEFAULT 'USD',
                exchange_timezone VARCHAR NOT NULL DEFAULT 'America/New_York',
                available_at TIMESTAMPTZ NOT NULL,
                fetched_at TIMESTAMPTZ NOT NULL,
                source_metadata_json VARCHAR,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMPTZ NOT NULL,
                PRIMARY KEY (instrument_id, provider, trading_date, adjustment_mode)
            )
            """,
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_daily_bars_date ON daily_price_bars(trading_date)"
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_daily_bars_available_at
            ON daily_price_bars(available_at)
            """
        )
    if "market_data_runs" in tables and _table_has_fk_to_instruments(conn, "market_data_runs"):
        _rebuild_table_without_fk(
            conn,
            table="market_data_runs",
            create_sql="""
            CREATE TABLE market_data_runs_nofk (
                run_id VARCHAR PRIMARY KEY,
                provider VARCHAR NOT NULL,
                instrument_id VARCHAR NOT NULL,
                requested_start_date DATE NOT NULL,
                requested_end_date DATE NOT NULL,
                adjustment_modes_json VARCHAR NOT NULL,
                started_at TIMESTAMPTZ NOT NULL,
                completed_at TIMESTAMPTZ,
                status VARCHAR NOT NULL,
                raw_row_count INTEGER NOT NULL DEFAULT 0,
                inserted_row_count INTEGER NOT NULL DEFAULT 0,
                updated_row_count INTEGER NOT NULL DEFAULT 0,
                unchanged_row_count INTEGER NOT NULL DEFAULT 0,
                rejected_row_count INTEGER NOT NULL DEFAULT 0,
                error_summary VARCHAR,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """,
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_market_data_runs_instrument
            ON market_data_runs(instrument_id)
            """
        )


def initialize_database(path: Path) -> Database:
    """Create a Database instance and ensure the schema exists."""
    db = Database(path)
    db.initialize()
    return db
