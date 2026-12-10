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

Process model. The accepted single-process mode (`InProcessExecutor`) runs the production
operations inside the controller process, so its RSS includes the oracle; it is only for the
offline controls. An authorized capacity run uses `capacity_split.WorkerExecutor`: production
ingest and reconcile run in a separate WORKER process (`capacity_worker.py`), while this
controller builds the pinned inputs, derives the independent expected state, verifies the
database read-only between worker commands and applies the gates. Worker peak RSS is the worker
process's own memory with nothing genuine excluded; controller memory is reported next to it and
included in the guest-level assessment.
"""

from __future__ import annotations

import bisect
import json
import os
import time
import types
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
from capacity_ingest import IngestInputs, frozen_datetime, run_ingest, run_reconcile  # noqa: F401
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
from qualify_sec_memory import process_memory
from sec_recovery_checks import digest_query, index_nodes, profiled_query, write_json

from equitytrace.database import Database
from equitytrace.repositories import ingestion  # noqa: F401  (tests patch production through it)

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


def valid_bytes(value: object) -> bool:
    """A usable memory reading: a positive integer, never bool/None/zero/negative/float."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


class InProcessExecutor:
    """Production operations inside the controller process. RSS therefore includes the oracle:
    acceptable for offline controls, never for an authorized run (`independent_measurement` is
    False and `capacity_execute` refuses this executor)."""

    scope = "single_process_includes_oracle"
    independent_measurement = False

    def __init__(
        self, directory: Path, memory: Callable[[], tuple[int, int]] = process_memory
    ) -> None:
        self.directory = directory
        self.memory = memory

    @property
    def database_path(self) -> Path:
        return self.directory / "case.duckdb"

    def ingest(
        self,
        inputs: IngestInputs,
        identity: str,
        at: datetime,
        rollback_batch: int | None,
    ) -> dict:
        return run_ingest(self.database_path, self.directory, inputs, identity, at, rollback_batch)

    def reconcile(self, identity: str) -> str:
        return run_reconcile(self.database_path, identity)

    def measure(self) -> dict:
        rss, peak = self.memory()
        return {
            "worker_pid": os.getpid(),
            "worker_rss_bytes": rss,
            "worker_peak_rss_bytes": peak,
            "controller_pid": os.getpid(),
            "controller_rss_bytes": rss,
            "controller_peak_rss_bytes": peak,
        }

    def finish(self) -> dict:
        return {"scope": self.scope, "worker_os_peak_rss_bytes": None, "os_peak_expected": False}


@dataclass
class CaseRunner:
    spec: CaseSpec
    directory: Path
    diagnostic_index: bool = False
    gates: dict = field(default_factory=lambda: dict(GATES))
    memory: Callable[[], tuple[int, int]] = process_memory
    executor: object | None = None

    def __post_init__(self) -> None:
        self.db = Database(self.directory / "case.duckdb")
        if self.executor is None:
            self.executor = InProcessExecutor(self.directory, self.memory)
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
    def _inputs(self, source: IssuerSource, operation: str) -> IngestInputs:
        """The pinned bytes for one operation; built here, served by whichever process ingests."""
        return IngestInputs(
            ticker=source.ticker,
            cik=source.cik,
            ticker_map=ticker_map(self.sources),
            primary=source.primary(operation),
            facts=source.facts(operation),
            archives=source.archives(operation),
        )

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
        inputs = self._inputs(source, operation)
        started = datetime.now(UTC)
        outcome = "success"
        result = self.executor.ingest(inputs, identity, at, batches or None)
        if result["status"] == "ingestion_error":
            if not rollback or ROLLBACK_MESSAGE not in result["message"]:
                raise QualificationFailure(f"Ingestion failed: {result['message']}")
            outcome = "planned_rollback"
        elif result["status"] != "success":
            raise QualificationFailure(f"Unexpected ingest status: {result['status']!r}")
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
        status = self.executor.reconcile(identity)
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
        try:
            final = self.executor.finish()
        except Exception as error:  # a worker that cannot be closed or measured fails closed
            final = {"error": f"{type(error).__name__}: {error}"}
            failure = failure or f"worker finish failed: {final['error']}"
        return self._finish(started, failure, final)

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
        measured = self.executor.measure()
        report.update(measured)
        report["rss_bytes"] = measured.get("worker_rss_bytes")
        report["peak_rss_bytes"] = measured.get("worker_peak_rss_bytes")
        report["measurement_scope"] = self.executor.scope
        self.records.append(report)
        write_json(self.directory / f"operation-{len(self.records):02d}-{operation}.json", report)

    def _finish(self, started: float, failure: str | None, final: dict | None = None) -> dict:
        final = final or {}
        problems = self._measurement_problems(final)
        worker_peaks = [
            r["worker_peak_rss_bytes"]
            for r in self.records
            if valid_bytes(r.get("worker_peak_rss_bytes"))
        ]
        controller_peaks = [
            r["controller_peak_rss_bytes"]
            for r in self.records
            if valid_bytes(r.get("controller_peak_rss_bytes"))
        ]
        if valid_bytes(final.get("worker_os_peak_rss_bytes")):
            worker_peaks.append(final["worker_os_peak_rss_bytes"])
        peak = max(worker_peaks, default=0)
        controller_peak = max(controller_peaks, default=0)
        slowest = max((r["seconds"] for r in self.records), default=0.0)
        elapsed = time.perf_counter() - started
        breaches = []
        if peak > self.gates["worker_peak_rss_bytes"]:
            breaches.append("worker_peak_rss_bytes")
        if slowest > self.gates["operation_seconds"]:
            breaches.append("operation_seconds")
        if elapsed > self.gates["case_seconds"]:
            breaches.append("case_seconds")
        if problems:
            breaches.append("measurement_missing_or_invalid")
        absent = [r["label"] for r in self.records if r.get("index_plan") == "absent"]
        expected_operations = len(operation_ids(self.spec.case_id, self.spec.repeats))
        if failure or breaches:
            status = "failed"
        elif len(self.records) != expected_operations or absent:
            status = "inconclusive"
        else:
            status = "passed"
        same_process = self.executor.scope == InProcessExecutor.scope
        result = {
            "case_id": self.spec.case_id,
            "status": status,
            "failure": failure,
            "gate_breaches": breaches,
            "measurement_problems": problems,
            "index_plan_absent_for": absent,
            "operations_completed": len(self.records),
            "operations_expected": expected_operations,
            "peak_rss_bytes": peak,
            "worker_peak_rss_bytes": peak,
            "controller_peak_rss_bytes": controller_peak,
            "guest_level_rss_upper_bound_bytes": peak if same_process else peak + controller_peak,
            "measurement_scope": self.executor.scope,
            "measurement_final": final,
            "slowest_operation_seconds": slowest,
            "case_seconds": elapsed,
            "gates": self.gates,
            "process_termination_executed": False,
            "retries": 0,
        }
        write_json(self.directory / "result.json", result)
        return result

    def _measurement_problems(self, final: dict) -> list[str]:
        """Missing, zero or inconsistent readings are failures, never silently skipped."""
        problems = []
        for record in self.records:
            for key in ("worker_peak_rss_bytes", "worker_rss_bytes", "controller_peak_rss_bytes"):
                if not valid_bytes(record.get(key)):
                    problems.append(f"{record['label']}: {key} missing or invalid")
            if self.executor.scope != InProcessExecutor.scope and (
                record.get("worker_pid") == record.get("controller_pid")
            ):
                problems.append(f"{record['label']}: worker and controller share a process id")
        if "error" in final:
            problems.append(final["error"])
        elif final.get("os_peak_expected") and not valid_bytes(
            final.get("worker_os_peak_rss_bytes")
        ):
            problems.append("worker OS-reported peak RSS missing")
        return problems
