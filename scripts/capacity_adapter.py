"""Case runner for the SEC capacity adapter. Qualification only; terminates nothing and retries
nothing.

One case = fresh database, 5,000 synthetic failed audit rows, real setup publications, then the
target operations. The
PRODUCTION `IngestionRepository.ingest_ticker` runs unchanged over the production `SecClient`;
only the HTTP transport,
the wall clock, the run-ID source and (for the planned rollback) one batch boundary are
replaced by this wrapper.
Every operation is verified against the independent oracle in `capacity_oracle`, never against
the database it wrote.

Measurement scope: this runner is single-process, so its RSS includes the oracle. That is
acceptable for the offline
controls it is used for here. The frozen resource gate for an authorized capacity run (worker
RSS separate from the
controller/oracle) requires a worker/controller split that is NOT implemented in this change;
see the review notes.
"""

from __future__ import annotations

import bisect
import json
import time
import types
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import duckdb
from capacity_oracle import (
    COLUMNS,
    ORDER_BY,
    TABLES,
    ExpectedState,
    cik10,
    merge_submissions,
)
from capacity_recipes import (
    HISTORY_MESSAGE,
    HISTORY_ROWS,
    HISTORY_TIME,
    ROLLBACK_MESSAGE,
    SYNTH_CIK,
    SYNTH_TICKER,
    operation_ids,
    persisted_time,
    run_id,
)
from capacity_transport import OfflineSecTransport, network_blocked
from qualify_sec_memory import process_memory
from sec_recovery_checks import digest_query, index_nodes, profiled_query, write_json

from equitytrace.config import Settings
from equitytrace.database import Database
from equitytrace.repositories import facts as facts_module
from equitytrace.repositories import filings as filings_module
from equitytrace.repositories import (
    ingestion,
)
from equitytrace.repositories import (
    issuers as issuers_module,
)
from equitytrace.repositories import (
    securities as securities_module,
)
from equitytrace.sec.client import SecClient

GATES = {"worker_peak_rss_bytes": 1024**3, "operation_seconds": 300.0, "case_seconds": 3600.0}
FACT_BATCH = 2000
TARGET_ORDINAL = 100


class QualificationFailure(RuntimeError):
    """An observation contradicts the independent oracle or a frozen invariant. Preserve
    everything and stop."""


@dataclass(frozen=True)
class IssuerSource:
    """Pinned bytes for one issuer. Each callable maps an operation id to bytes; none touches the
    network."""

    ticker: str
    cik: str
    primary: Callable[[str], bytes]
    archives: Callable[[str], dict[str, bytes]]
    facts: Callable[[str], bytes]
    ticker_entry: dict


@dataclass(frozen=True)
class CaseSpec:
    case_id: str
    target: IssuerSource
    background: tuple[IssuerSource, ...]
    repeats: int = 0
    history_rows: int = HISTORY_ROWS


def frozen_datetime(clock: types.SimpleNamespace) -> type:
    """A datetime whose now() is the operation's frozen persistence time but which still passes
    isinstance checks."""

    class Meta(type):
        def __instancecheck__(cls, instance: object) -> bool:
            return isinstance(instance, datetime)

    class FrozenDatetime(datetime, metaclass=Meta):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return clock.at if tz is None else clock.at.astimezone(tz)

    return FrozenDatetime


def archive_order(primary: dict) -> list[str]:
    """Same discovery rule as production: nested `filings.files` then top-level `files`,
    de-duplicated in order."""
    names: list[str] = []
    candidates = []
    if isinstance(primary.get("filings"), dict) and isinstance(
        primary["filings"].get("files"), list
    ):
        candidates += primary["filings"]["files"]
    if isinstance(primary.get("files"), list):
        candidates += primary["files"]
    for item in candidates:
        name = item.get("name") if isinstance(item, dict) else None
        if isinstance(name, str) and name.strip() and name.strip() not in names:
            names.append(name.strip())
    return names


def expected_inputs(source: IssuerSource, operation: str) -> tuple[dict, dict, dict]:
    """Parse the very bytes the transport serves, on a separate path from the production client."""
    primary = json.loads(source.primary(operation))
    archives = source.archives(operation)
    merged = merge_submissions(
        primary, [json.loads(archives[name]) for name in archive_order(primary)]
    )
    return merged, json.loads(source.facts(operation)), primary


def ticker_map(sources: list[IssuerSource]) -> bytes:
    entries = {str(i): source.ticker_entry for i, source in enumerate(sources)}
    return json.dumps(entries).encode("utf-8")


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


def db_digests(conn: duckdb.DuckDBPyConnection) -> dict[str, dict]:
    result = {}
    for table in TABLES:
        digest = digest_query(conn, f"SELECT * FROM {table} ORDER BY {ORDER_BY[table]}")
        if digest["columns"] != COLUMNS[table]:
            raise QualificationFailure(
                f"{table} columns differ from the oracle's: {digest['columns']}"
            )
        result[table] = digest
    return result


@dataclass
class CaseRunner:
    spec: CaseSpec
    directory: Path
    diagnostic_index: bool = False
    gates: dict = field(default_factory=lambda: dict(GATES))
    memory: Callable[[], tuple[int, int]] = process_memory

    def __post_init__(self) -> None:
        self.db = Database(self.directory / "case.duckdb")
        self.expected = ExpectedState()
        self.observed_created: dict[str, datetime] = {}
        self.records: list[dict] = []
        self.clock = types.SimpleNamespace(at=persisted_time(0))
        self.sources = [*self.spec.background, self.spec.target]

    # ----- setup -----
    def _history(self) -> None:
        with self.db.session() as conn:
            conn.execute(
                """INSERT INTO ingestion_runs (run_id, ticker, cik, started_at, finished_at, status,
                       error_message, created_at)
                   SELECT 'historical-' || lpad(CAST(range AS VARCHAR), 6, '0'), ?, ?, ?, ?,
                   'failed', ?, ?
                   FROM range(?)""",
                [SYNTH_TICKER, SYNTH_CIK, HISTORY_TIME, HISTORY_TIME, HISTORY_MESSAGE, HISTORY_TIME,
                 self.spec.history_rows],
            )  # fmt: skip
        self.expected.add_history(
            self.spec.history_rows,
            ticker=SYNTH_TICKER,
            cik=SYNTH_CIK,
            at=HISTORY_TIME,
            message=HISTORY_MESSAGE,
        )

    # ----- one operation -----
    def _ingest(
        self,
        source: IssuerSource,
        operation: str,
        identity: str,
        at: datetime,
        rollback_batch: int | None,
    ):
        self.clock.at = at
        transport = OfflineSecTransport()
        transport.register_ticker_map(ticker_map(self.sources))
        transport.register_issuer(
            source.cik,
            source.primary(operation),
            source.facts(operation),
            source.archives(operation),
        )
        settings = Settings(
            _env_file=None,
            sec_email="capacity-qualification@example.invalid",
            enable_cache=False,
            cache_dir=self.directory / "no-cache",
            max_requests_per_second=9.9,
        )
        count = 0
        original = facts_module._insert_fact_columns

        def inject(conn, columns):
            nonlocal count
            original(conn, columns)
            count += 1
            if rollback_batch is not None and count == rollback_batch:
                raise RuntimeError(ROLLBACK_MESSAGE)

        fake_datetime = frozen_datetime(self.clock)
        fake_uuid = types.SimpleNamespace(uuid4=lambda: types.SimpleNamespace(hex=identity))
        with ExitStack() as stack, network_blocked():
            for module in (
                ingestion,
                issuers_module,
                securities_module,
                filings_module,
                facts_module,
            ):
                stack.enter_context(patch.object(module, "datetime", fake_datetime))
            stack.enter_context(patch("equitytrace.models.datetime", fake_datetime))
            stack.enter_context(patch.object(ingestion, "uuid", fake_uuid))
            stack.enter_context(patch.object(facts_module, "_insert_fact_columns", inject))
            client = SecClient(settings, transport=transport)
            try:
                repository = ingestion.IngestionRepository(self.db)
                return repository.ingest_ticker(client, source.ticker)
            finally:
                client.close()

    def _publish(
        self, source: IssuerSource, operation: str, identity: str, at: datetime, *, rollback: bool
    ) -> dict:
        merged, company_facts, _primary = expected_inputs(source, operation)
        resolved = source.ticker.strip().upper()
        exchange = source.ticker_entry.get("exchange")
        exchange = None if exchange is None or not str(exchange).strip() else str(exchange).strip()
        self.expected.start_run(identity, resolved, cik10(source.cik), at)
        batches = 0
        if rollback:
            facts_total = sum(
                len(obs)
                for c in company_facts["facts"].values()
                for p in c.values()
                for obs in p["units"].values()
            )
            batches = 1 if facts_total <= FACT_BATCH else 2
        started = datetime.now(UTC)
        outcome = "success"
        try:
            self._ingest(source, operation, identity, at, batches or None)
        except ingestion.IngestionError as error:
            if not rollback or ROLLBACK_MESSAGE not in str(error):
                raise
            outcome = "planned_rollback"
        finished = datetime.now(UTC)
        if rollback:
            if outcome != "planned_rollback":
                raise QualificationFailure("Planned rollback did not occur")
            self.expected.fail_run(identity, at, ROLLBACK_MESSAGE)
        else:
            if outcome != "success":
                raise QualificationFailure("Unexpected failure")
            self.expected.publish(
                identity,
                submissions=merged,
                company_facts=company_facts,
                ticker=resolved,
                exchange=exchange,
                at=at,
            )
        return {
            "outcome": outcome,
            "wall_started": started,
            "wall_finished": finished,
            "rollback_batch": batches or None,
        }

    # ----- verification -----
    def _check_created(self, conn, window: tuple[datetime, datetime]) -> dict[str, datetime]:
        """ingestion_runs.created_at is DB-clocked: first sighting must fall in the operation's
        wall window."""
        low, high = window[0] - timedelta(seconds=2), window[1] + timedelta(seconds=2)
        rows = conn.execute(
            "SELECT run_id, created_at FROM ingestion_runs WHERE run_id NOT LIKE 'historical-%'"
        ).fetchall()
        for identity, created in rows:
            if identity in self.observed_created:
                if self.observed_created[identity] != created:
                    raise QualificationFailure(f"created_at of earlier run {identity} changed")
            elif not low <= created <= high:
                raise QualificationFailure(
                    f"created_at of run {identity} outside its operation window"
                )
            else:
                self.observed_created[identity] = created
        return dict(self.observed_created)

    def verify(
        self,
        label: str,
        window: tuple[datetime, datetime],
        *,
        target_cik: str | None,
        profiles: Path,
    ) -> dict:
        """Fresh read-only reopen; selective index-first view, full scans, oracle agreement, PIT,
        isolation."""
        profiles.mkdir(parents=True, exist_ok=True)
        report: dict = {"label": label}
        trace: list[str] = []
        self.last_trace = trace
        conn = read_connection(self.db.path, trace)
        try:
            if target_cik is not None:
                conn.execute("PRAGMA enable_profiling='json'")
                if self.diagnostic_index:
                    conn.execute("SET index_scan_max_count=1000000")
                first = profiled_query(
                    conn,
                    "SELECT * FROM financial_facts WHERE cik = ? ORDER BY fact_id",
                    [target_cik],
                    profiles / f"{label}-first-read.json",
                )  # fmt: skip
                nodes = index_nodes(json.loads((profiles / f"{label}-first-read.json").read_text()))
                report["index_plan"] = (
                    "index_scan"
                    if any(
                        n["extra_info"].get("Table", "").endswith("financial_facts") for n in nodes
                    )
                    else "absent"
                )
                report["diagnostic_index_threshold"] = self.diagnostic_index
                if first != self.expected.digest_issuer("financial_facts", target_cik):
                    raise QualificationFailure(
                        "Selective indexed read disagrees with the independent oracle"
                    )
                conn.execute("PRAGMA disable_profiling")
                conn.execute("SET index_scan_max_count=0")
                conn.execute("SET index_scan_percentage=0")
            if target_cik is not None:
                first_read = first_data_read(trace) or ""
                report["first_data_read"] = first_read
                if "FROM financial_facts WHERE cik = ?" not in first_read:
                    raise QualificationFailure("A data read preceded the index-first lookup")
            # Only after the profiled index-first lookup: nothing else reads data before it.
            created = self._check_created(conn, window)
            actual = db_digests(conn)
            expected = {t: self.expected.digest(t, run_created=created) for t in TABLES}
            for table in TABLES:
                if actual[table] != expected[table]:
                    raise QualificationFailure(
                        f"{table}: complete state differs from the independent oracle"
                    )
            report["tables"] = {
                t: {"rows": actual[t]["rows"], "sha256": actual[t]["sha256"]} for t in TABLES
            }
            for cik in self.expected.publications:
                for table in ("issuers", "securities", "filings", "financial_facts"):
                    selective = digest_query(
                        conn,
                        f"SELECT * FROM {table} WHERE cik = ? ORDER BY {ORDER_BY[table]}",
                        [cik],
                    )
                    if selective != self.expected.digest_issuer(table, cik):
                        raise QualificationFailure(
                            f"{table} for {cik}: selective view differs from the oracle"
                        )
            if target_cik is not None:
                report["pit"] = self._pit(conn, target_cik)
        finally:
            conn.close()
        return report

    def _pit(self, conn, cik: str) -> dict:
        publication = self.expected.publications[cik]
        times = sorted(row[12] for row in publication.facts)
        first, last = times[0], times[-1]
        probes = {
            "before_first": first - timedelta(microseconds=1),
            "at_first": first,
            "at_last": last,
        }
        result = {}
        for name, boundary in probes.items():
            actual = conn.execute(
                "SELECT count(*) FROM financial_facts WHERE cik = ? AND available_at <= ?",
                [cik, boundary],
            ).fetchone()[0]
            expected = bisect.bisect_right(times, boundary)
            if actual != expected:
                raise QualificationFailure(f"PIT {name}: database {actual} != oracle {expected}")
            result[name] = actual
        return result

    def _state(self) -> dict[str, dict]:
        conn = read_connection(self.db.path)
        try:
            return db_digests(conn)
        finally:
            conn.close()

    def _reconcile(self, identity: str, expected_status: str) -> dict[str, dict]:
        """Reconcile must return the expected status AND leave every table exactly as it was.

        The state is digested before and after (all five tables, all columns, including persistence
        timestamps); equal status with changed data is a failure.
        """
        before = self._state()
        status = ingestion.IngestionRepository(self.db).reconcile_run(identity)
        if status != expected_status:
            raise QualificationFailure(
                f"reconcile_run({identity}) returned {status}, expected {expected_status}"
            )
        after = self._state()
        if after != before:
            changed = [t for t in TABLES if after[t] != before[t]]
            raise QualificationFailure(f"reconcile_run({identity}) changed stored state: {changed}")
        return after

    # ----- the case -----
    def run(self) -> dict:
        self.directory.mkdir(parents=True, exist_ok=False)
        started = time.perf_counter()
        self.db.initialize()
        self._history()
        failure: str | None = None
        try:
            for ordinal, source in enumerate(self.spec.background):
                identity = run_id(self.spec.case_id, f"setup-{source.ticker}")
                self._publish(source, "initial", identity, persisted_time(ordinal), rollback=False)
            if self.spec.background:
                now = datetime.now(UTC)
                self.verify(
                    "setup",
                    (now - timedelta(hours=1), now),
                    target_cik=None,
                    profiles=self.directory / "profiles",
                )
            for offset, operation in enumerate(operation_ids(self.spec.case_id, self.spec.repeats)):
                self._operation(operation, TARGET_ORDINAL + offset)
        except Exception as error:
            failure = f"{type(error).__name__}: {error}"
        return self._finish(started, failure)

    def _operation(self, operation: str, ordinal: int) -> None:
        began = time.perf_counter()
        identity = run_id(self.spec.case_id, operation)
        rollback = operation == "rollback"
        before = None
        if rollback:
            conn = read_connection(self.db.path)
            try:
                before = {
                    t: digest_query(conn, f"SELECT * FROM {t} ORDER BY {ORDER_BY[t]}")
                    for t in TABLES[:4]
                }
            finally:
                conn.close()
        published = self._publish(
            self.spec.target, operation, identity, persisted_time(ordinal), rollback=rollback
        )
        window = (published["wall_started"], published["wall_finished"])
        report = self.verify(
            operation,
            window,
            target_cik=cik10(self.spec.target.cik),
            profiles=self.directory / "profiles",
        )
        if rollback:
            conn = read_connection(self.db.path)
            try:
                after = {
                    t: digest_query(conn, f"SELECT * FROM {t} ORDER BY {ORDER_BY[t]}")
                    for t in TABLES[:4]
                }
            finally:
                conn.close()
            if after != before:
                raise QualificationFailure(
                    "Rollback changed a publication table, including persistence timestamps"
                )
            report["rollback_publication_tables_unchanged"] = True
        after = self._reconcile(identity, "failed" if rollback else "success")
        report["reconciled_without_change"] = {
            t: {"rows": after[t]["rows"], "sha256": after[t]["sha256"]} for t in TABLES
        }
        if report["reconciled_without_change"] != report["tables"]:
            raise QualificationFailure("State after reconciliation differs from the verified state")
        report["operation"] = operation
        report["ordinal"] = ordinal
        report["run_id"] = identity
        report["rollback_batch"] = published["rollback_batch"]
        report["seconds"] = time.perf_counter() - began
        report["rss_bytes"], report["peak_rss_bytes"] = self.memory()
        self.records.append(report)
        write_json(self.directory / f"operation-{len(self.records):02d}-{operation}.json", report)

    def _finish(self, started: float, failure: str | None) -> dict:
        peak = max((r["peak_rss_bytes"] for r in self.records), default=0)
        slowest = max((r["seconds"] for r in self.records), default=0.0)
        elapsed = time.perf_counter() - started
        breaches = []
        if peak > self.gates["worker_peak_rss_bytes"]:
            breaches.append("worker_peak_rss_bytes")
        if slowest > self.gates["operation_seconds"]:
            breaches.append("operation_seconds")
        if elapsed > self.gates["case_seconds"]:
            breaches.append("case_seconds")
        absent = [r["label"] for r in self.records if r.get("index_plan") == "absent"]
        expected_operations = len(operation_ids(self.spec.case_id, self.spec.repeats))
        if failure or breaches:
            status = "failed"
        elif len(self.records) != expected_operations or absent:
            status = "inconclusive"
        else:
            status = "passed"
        result = {
            "case_id": self.spec.case_id,
            "status": status,
            "failure": failure,
            "gate_breaches": breaches,
            "index_plan_absent_for": absent,
            "operations_completed": len(self.records),
            "operations_expected": expected_operations,
            "peak_rss_bytes": peak,
            "slowest_operation_seconds": slowest,
            "case_seconds": elapsed,
            "gates": self.gates,
            "process_termination_executed": False,
            "retries": 0,
        }
        write_json(self.directory / "result.json", result)
        return result
