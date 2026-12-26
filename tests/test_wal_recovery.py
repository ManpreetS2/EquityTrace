"""Issue #114: opening a database with a left-over ``.wal`` must not lose index entries.

No process is terminated. ``PRAGMA disable_checkpoint_on_shutdown`` closes a database the way a
crash leaves it: committed changes only in the write-ahead log.
"""

from __future__ import annotations

import importlib
import json
import signal
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb
import pytest

from equitytrace.database import Database

_REAL_CONNECT = duckdb.connect


@pytest.fixture
def harness(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("qualify_sec_recovery")


@contextmanager
def _left_in_log(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    def connect(*args, **kwargs):
        conn = _REAL_CONNECT(*args, **kwargs)
        conn.execute("PRAGMA disable_checkpoint_on_shutdown")
        return conn

    with monkeypatch.context() as patch:
        patch.setattr(duckdb, "connect", connect)
        yield


def _wal(path: Path) -> Path:
    return path.with_name(path.name + ".wal")


def _wrong_indexes(path: Path) -> list[str]:
    """Names of indexes whose lookups disagree with a scan."""
    wrong = []
    with _REAL_CONNECT(str(path)) as conn:
        conn.execute("SET index_scan_max_count=1000000")
        indexes = conn.execute(
            "SELECT index_name, table_name, sql FROM duckdb_indexes() ORDER BY index_name"
        ).fetchall()
        for index, table, sql in indexes:
            column = sql.rsplit("(", 1)[1].split(")")[0].split(",")[0]  # first of a composite
            values = conn.execute(f"SELECT DISTINCT {column}::VARCHAR FROM {table}").fetchall()
            for (value,) in values:
                if value is None:
                    continue
                looked_up = conn.execute(
                    f"SELECT count(*) FROM {table} WHERE {column} = ?", [value]
                ).fetchone()
                scanned = conn.execute(
                    f"SELECT count(*) FROM {table} WHERE {column}::VARCHAR || '' = ?", [value]
                ).fetchone()
                if looked_up != scanned:
                    wrong.append(index)
                    break
    return wrong


def _database_with_log(harness, monkeypatch, tmp_path: Path) -> Database:
    """A published company, then a re-load of it that only reached the log."""
    db = Database(tmp_path / "recovery.duckdb")
    db.initialize()
    harness.publish(db, 17, 1)
    with _left_in_log(monkeypatch):
        harness.publish(db, 17, 2)
    assert _wal(db.path).exists()
    return db


def _assert_healthy_and_reloadable(harness, db: Database) -> None:
    assert _wrong_indexes(db.path) == []
    harness.publish(db, 17, 3)  # Deletes and replaces the recovered rows.
    assert _wrong_indexes(db.path) == []


@pytest.mark.parametrize("sequence", ["direct_index_first", "recovery_close_index_first"])
def test_harness_open_orders_recover(harness, tmp_path, monkeypatch, sequence):
    directory = tmp_path / "case"
    harness.prepare_case(directory, "after_ack", sequence, count=17)
    (directory / "continue").write_text("normal completion")
    with _left_in_log(monkeypatch):
        harness.worker(directory)
    path = directory / "synthetic.duckdb"
    assert _wal(path).exists()
    if sequence == "recovery_close_index_first":
        assert harness.main(["--minimal-open", "--output", str(directory)]) == 0
    harness.verify_case(directory, normal_exit=True)
    harness.retry_case(directory)
    assert json.loads((directory / "retries.json").read_text())["status"] == "passed"
    assert _wrong_indexes(path) == []


def test_initialize_first_keeps_index_entries(harness, tmp_path, monkeypatch):
    db = _database_with_log(harness, monkeypatch, tmp_path)
    db.initialize()
    _assert_healthy_and_reloadable(harness, db)


def test_read_only_open_leaves_the_log_for_the_next_writer(harness, tmp_path, monkeypatch):
    db = _database_with_log(harness, monkeypatch, tmp_path)
    log = _wal(db.path).read_bytes()
    with db.session(read_only=True) as conn:
        conn.execute("SELECT count(*) FROM filings").fetchone()
    assert _wal(db.path).read_bytes() == log
    db.initialize()
    _assert_healthy_and_reloadable(harness, db)


class _FailingCheckpoint:
    def __init__(self, conn):
        self._conn = conn

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def execute(self, sql, *args):
        if sql == "CHECKPOINT":
            raise duckdb.IOException("injected checkpoint failure")
        return self._conn.execute(sql, *args)


def test_failed_checkpoint_stops_the_open_and_keeps_the_log(harness, tmp_path, monkeypatch):
    db = _database_with_log(harness, monkeypatch, tmp_path)
    log = _wal(db.path).read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(duckdb, "connect", lambda *a, **k: _FailingCheckpoint(_REAL_CONNECT(*a, **k)))
        with pytest.raises(duckdb.IOException, match="injected"):
            db.connect()
    assert _wal(db.path).read_bytes() == log
    db.initialize()
    _assert_healthy_and_reloadable(harness, db)


@pytest.mark.parametrize(
    "pending",
    [
        "UPDATE issuers SET legal_name = 'pending'",
        "DELETE FROM securities WHERE ticker = 'SYNTH'",
        "CREATE TABLE pending (x INTEGER)",
    ],
)
def test_open_transaction_in_the_same_process_is_not_disturbed(tmp_path, harness, pending):
    db = Database(tmp_path / "busy.duckdb")
    db.initialize()
    with db.session() as writer:
        harness.publish(db, 17, 1)  # Leaves a log while ``writer`` keeps the database loaded.
        assert _wal(db.path).exists()
        writer.execute("BEGIN")
        writer.execute(pending)
        with db.session() as second:
            assert second.execute("SELECT count(*) FROM issuers").fetchone() == (1,)
        writer.execute("COMMIT")
    assert _wrong_indexes(db.path) == []


def test_database_locked_by_another_process_is_refused_and_unharmed(harness, tmp_path, monkeypatch):
    db = _database_with_log(harness, monkeypatch, tmp_path)
    holder = (
        "import duckdb, sys; c = duckdb.connect(sys.argv[1], read_only=True); "
        "print(1, flush=True); sys.stdin.read()"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", holder, str(db.path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        assert process.stdout is not None
        assert process.stdout.readline()
        with pytest.raises(duckdb.IOException):
            db.connect()
    finally:
        process.communicate(timeout=60)
    db.initialize()
    _assert_healthy_and_reloadable(harness, db)


def test_schema_upgrade_with_a_left_over_log(harness, tmp_path, monkeypatch):
    old = importlib.import_module("test_filings_shared_key")
    path = tmp_path / "old.duckdb"
    old._old_database(path)
    with _left_in_log(monkeypatch), duckdb.connect(str(path)) as conn:
        conn.execute("CREATE TABLE notes (name VARCHAR)")
        conn.execute("CREATE INDEX idx_notes_name ON notes(name)")
        conn.execute("INSERT INTO notes VALUES ('in the log')")
    assert _wal(path).exists()
    Database(path).initialize()
    assert _wrong_indexes(path) == []


def test_ctrl_c_while_the_log_is_replayed(harness, tmp_path, monkeypatch):
    db = _database_with_log(harness, monkeypatch, tmp_path)

    def connect(*args, **kwargs):
        conn = _REAL_CONNECT(*args, **kwargs)
        signal.raise_signal(signal.SIGINT)
        return conn

    with monkeypatch.context() as patch:
        patch.setattr(duckdb, "connect", connect)
        with pytest.raises(KeyboardInterrupt):
            db.connect()
    _assert_healthy_and_reloadable(harness, db)


def _needs_recovery(path, *args, **kwargs):
    """``duckdb.connect`` as it behaves on a log that only attaching can replay."""
    # The read-only probe and the open of the throwaway copy both fail.
    if kwargs.get("read_only") or "check-" in path:
        raise duckdb.IOException("Failure while replaying WAL file (injected)")
    return _REAL_CONNECT(path, *args, **kwargs)


class _RecoveryConnection:
    """The in-memory connection that recovery attaches the database to."""

    def __init__(self, conn, at_checkpoint):
        self._conn = conn
        self._at_checkpoint = at_checkpoint

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def execute(self, sql, *args):
        if sql == "CHECKPOINT recovering":
            self._at_checkpoint()
        return self._conn.execute(sql, *args)


def _recovery_connect(at_checkpoint):
    def connect(*args, **kwargs):
        if args:
            return _needs_recovery(*args, **kwargs)
        return _RecoveryConnection(_REAL_CONNECT(), at_checkpoint)

    return connect


def test_recovery_of_an_interrupted_upgrade_keeps_index_entries(harness, tmp_path, monkeypatch):
    db = _database_with_log(harness, monkeypatch, tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(duckdb, "connect", _recovery_connect(lambda: None))
        db.initialize()
    assert list(tmp_path.glob("*.before-recovery"))
    _assert_healthy_and_reloadable(harness, db)


def test_failed_recovery_checkpoint_keeps_the_log(harness, tmp_path, monkeypatch):
    db = _database_with_log(harness, monkeypatch, tmp_path)
    log = _wal(db.path).read_bytes()

    def fail() -> None:
        raise duckdb.IOException("injected checkpoint failure")

    with monkeypatch.context() as patch:
        patch.setattr(duckdb, "connect", _recovery_connect(fail))
        with pytest.raises(duckdb.IOException, match="injected checkpoint"):
            db.initialize()
    assert _wal(db.path).read_bytes() == log
    db.initialize()
    _assert_healthy_and_reloadable(harness, db)


def test_ctrl_c_during_recovery_waits_for_the_checkpoint(harness, tmp_path, monkeypatch):
    db = _database_with_log(harness, monkeypatch, tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(
            duckdb, "connect", _recovery_connect(lambda: signal.raise_signal(signal.SIGINT))
        )
        with pytest.raises(KeyboardInterrupt):
            db.initialize()
    assert not _wal(db.path).exists()
    _assert_healthy_and_reloadable(harness, db)
