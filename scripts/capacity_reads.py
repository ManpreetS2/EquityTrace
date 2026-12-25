"""Database-side reads used to verify an operation. Worker-safe: no oracle, corpus or evidence.

RULING (measurement scope). The frozen design places "full oracles and reconciliation" inside
the measured worker. This harness reads that as: everything that touches the database runs in the
WORKER process (reopen, the index-first profiled lookup, the full state-digest queries, the
selective per-issuer views, point-in-time counts, and `reconcile_run`), because those are the
database-side costs of the operation under test and moving them out would measure less than was
frozen. What stays in the CONTROLLER is the pure-Python side: building the pinned inputs and
deriving the expected state from them with the independent oracle, then comparing the worker's
digests against it. Controller memory is reported next to the worker's and counted in the
guest-level assessment.

Every function returns JSON-compatible data (datetimes as ISO strings), so the in-process and
worker executors share one code path and the controller sees identical shapes either way.

TABLES and ORDER_BY repeat the oracle's definitions on purpose (the oracle must stay independent
and this module must not import it); a test asserts they are equal.
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
from sec_recovery_checks import digest_query, index_nodes, profiled_query

from equitytrace.repositories import ingestion

ORDER_BY = {
    "issuers": "cik",
    "securities": "ticker, cik",
    "filings": "accession_number, cik",
    "financial_facts": "fact_id",
    "ingestion_runs": "run_id",
}
TABLES = tuple(ORDER_BY)
PUBLICATION_TABLES = ("issuers", "securities", "filings", "financial_facts")
INDEX_FIRST_SQL = "SELECT * FROM financial_facts WHERE cik = ? ORDER BY fact_id"
# DuckDB only plans an index scan for at most 2,048 matching rows (or 0.1% of the table) by
# default, and every frozen issuer except XOM has more facts than that. The profiled first read
# raises the limit on this verification connection only, so the check observes whether the CIK
# index is usable at all; production code and its connections are never tuned.
INDEX_FIRST_SCAN_MAX_COUNT = 1_000_000


class TracedConnection:
    """Delegates to a DuckDB connection and records each statement, so order is checkable."""

    def __init__(self, conn: duckdb.DuckDBPyConnection, trace: list[str]) -> None:
        self._conn = conn
        self._trace = trace

    def execute(self, sql: str, params: object = None):
        self._trace.append(sql)
        return self._conn.execute(sql) if params is None else self._conn.execute(sql, params)

    def __getattr__(self, name: str):
        return getattr(self._conn, name)


def first_data_read(trace: list[str]) -> str | None:
    """The first statement that is not session configuration (SET/PRAGMA)."""
    for sql in trace:
        if not sql.lstrip().upper().startswith(("SET ", "PRAGMA ")):
            return sql
    return None


def read_connection(path: Path, trace: list[str] | None = None):
    conn = duckdb.connect(str(path), read_only=True)
    conn.execute("SET TimeZone='UTC'")
    return conn if trace is None else TracedConnection(conn, trace)


def table_digests(conn, tables: tuple[str, ...] = TABLES) -> dict[str, dict]:
    return {
        table: digest_query(conn, f"SELECT * FROM {table} ORDER BY {ORDER_BY[table]}")
        for table in tables
    }


def digests(database: Path, tables: tuple[str, ...] = TABLES) -> dict[str, dict]:
    conn = read_connection(database)
    try:
        return table_digests(conn, tables)
    finally:
        conn.close()


def read_state(database: Path, request: dict) -> dict:
    """The verification read sequence. The first data read is the profiled index-first lookup."""
    trace: list[str] = []
    conn = read_connection(database, trace)
    result: dict = {"trace": trace}
    try:
        target = request.get("target_cik")
        if target is not None:
            profile = Path(request["profile"])
            profile.parent.mkdir(parents=True, exist_ok=True)
            conn.execute("PRAGMA enable_profiling='json'")
            if request["diagnostic_index"]:
                conn.execute(f"SET index_scan_max_count={INDEX_FIRST_SCAN_MAX_COUNT}")
            result["first_read"] = profiled_query(conn, INDEX_FIRST_SQL, [target], profile)
            nodes = index_nodes(json.loads(profile.read_text()))
            result["index_plan"] = (
                "index_scan"
                if any(n["extra_info"].get("Table", "").endswith("financial_facts") for n in nodes)
                else "absent"
            )
            conn.execute("PRAGMA disable_profiling")
            conn.execute("SET index_scan_max_count=0")
            conn.execute("SET index_scan_percentage=0")
        result["created"] = [
            [run_id, created.isoformat()]
            for run_id, created in conn.execute(
                "SELECT run_id, created_at FROM ingestion_runs WHERE run_id NOT LIKE 'historical-%'"
            ).fetchall()
        ]
        result["tables"] = table_digests(conn)
        result["selective"] = {
            cik: {
                table: digest_query(
                    conn, f"SELECT * FROM {table} WHERE cik = ? ORDER BY {ORDER_BY[table]}", [cik]
                )
                for table in PUBLICATION_TABLES
            }
            for cik in request["publication_ciks"]
        }
        if target is not None:
            result["pit"] = {
                name: conn.execute(
                    "SELECT count(*) FROM financial_facts WHERE cik = ? AND available_at <= ?",
                    [target, boundary],
                ).fetchone()[0]
                for name, boundary in _boundaries(request["pit_boundaries"]).items()
            }
    finally:
        conn.close()
    return result


def _boundaries(raw: dict[str, str]):
    from datetime import datetime

    return {name: datetime.fromisoformat(value) for name, value in raw.items()}


def reconcile_checked(database: Path, identity: str) -> dict:
    """Digest every table, reconcile with production, digest again; the controller compares."""
    from equitytrace.database import Database

    before = digests(database)
    status = ingestion.IngestionRepository(Database(database)).reconcile_run(identity)
    after = digests(database)
    return {"status": status, "before": before, "after": after}
