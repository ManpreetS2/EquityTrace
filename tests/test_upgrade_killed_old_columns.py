"""Killing the upgrade of a database without the newer columns must leave it openable (#106).

The old shape is v0.3.0's: no `factor_values.market_input_json`, no
`market_instruments.market_metadata_confirmed`, `filings` keyed by accession number alone.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

from equitytrace.database import initialize_database

ROOT = Path(__file__).resolve().parents[1]
ADDED = {
    "factor_values": "market_input_json",
    "market_instruments": "market_metadata_confirmed",
}

OLD_FILINGS = """
CREATE TABLE filings (
    accession_number VARCHAR PRIMARY KEY, cik VARCHAR NOT NULL, form VARCHAR NOT NULL,
    filing_date DATE NOT NULL, report_date DATE, acceptance_datetime TIMESTAMPTZ,
    available_at TIMESTAMPTZ NOT NULL, primary_document VARCHAR, file_number VARCHAR,
    film_number VARCHAR, is_xbrl BOOLEAN NOT NULL DEFAULT FALSE,
    is_inline_xbrl BOOLEAN NOT NULL DEFAULT FALSE, source_url VARCHAR,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (cik) REFERENCES issuers(cik)
)
"""

KILL_SCRIPT = """
import os, signal, sys
from pathlib import Path
from equitytrace.database import Database

kill_at, after, count = int(sys.argv[2]), sys.argv[3] == "after", 0

class Proxy:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, *args):
        global count
        count += 1
        if count == kill_at and not after:
            os.kill(os.getpid(), signal.SIGKILL)
        result = self.conn.execute(*args)
        if count == kill_at and after:
            os.kill(os.getpid(), signal.SIGKILL)
        return result

    def __getattr__(self, name):
        return getattr(self.conn, name)

connect = Database.connect
Database.connect = lambda self, **kwargs: Proxy(connect(self, **kwargs))
Database(Path(sys.argv[1])).initialize()
print(count)
"""


def _columns(conn: duckdb.DuckDBPyConnection, table: str) -> set[str]:
    rows = conn.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ?", [table]
    ).fetchall()
    return {str(r[0]) for r in rows}


def _old_database(path: Path) -> None:
    db = initialize_database(path)
    with db.session() as conn:
        for table, column in ADDED.items():
            indexes = conn.execute(
                "SELECT index_name, sql FROM duckdb_indexes() WHERE table_name = ?", [table]
            ).fetchall()
            for name, _ in indexes:
                conn.execute(f"DROP INDEX {name}")
            conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
            for _, sql in indexes:
                conn.execute(str(sql))
        conn.execute("DROP TABLE filings")
        conn.execute(OLD_FILINGS)
        conn.execute("DELETE FROM schema_migrations WHERE version = '1.0.0-b'")
        conn.execute(
            "INSERT INTO issuers (cik, legal_name, created_at, updated_at) "
            "VALUES ('0000000042', 'Made Up Co', now(), now())"
        )
        conn.execute(
            "INSERT INTO filings (accession_number, cik, form, filing_date, available_at) "
            "VALUES ('0000000042-24-000001', '0000000042', '10-K', '2024-02-01', now())"
        )


@pytest.mark.skipif(sys.platform == "win32", reason="needs SIGKILL")
def test_killed_upgrade_still_opens(tmp_path: Path) -> None:
    base = tmp_path / "old.duckdb"
    _old_database(base)

    def upgrade(
        name: str, kill_at: int, when: str
    ) -> tuple[Path, subprocess.CompletedProcess[str]]:
        path = tmp_path / name
        path.write_bytes(base.read_bytes())
        done = subprocess.run(
            [sys.executable, "-c", KILL_SCRIPT, str(path), str(kill_at), when],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        return path, done

    _, complete = upgrade("count.duckdb", 0, "before")
    assert complete.returncode == 0, complete.stderr
    statements = int(complete.stdout)
    assert statements > 10

    for kill_at in range(1, statements + 1):
        for when in ("before", "after"):
            path, killed = upgrade(f"kill-{kill_at}-{when}.duckdb", kill_at, when)
            assert killed.returncode == -9, (kill_at, when, killed.stderr)
            initialize_database(path)
            conn = duckdb.connect(str(path))
            try:
                for table, column in ADDED.items():
                    assert column in _columns(conn, table), (kill_at, when)
                assert conn.execute("SELECT legal_name FROM issuers").fetchall() == [
                    ("Made Up Co",)
                ], (kill_at, when)
                assert conn.execute("SELECT accession_number FROM filings").fetchall() == [
                    ("0000000042-24-000001",)
                ], (kill_at, when)
            finally:
                conn.close()


@pytest.mark.skipif(sys.platform == "win32", reason="needs SIGKILL")
def test_recovery_keeps_copies_of_the_files_it_touches(tmp_path: Path) -> None:
    path = tmp_path / "old.duckdb"
    _old_database(path)
    # Statement numbers move with the schema code, so find the first kill that breaks a plain open.
    for kill_at in range(1, 100):
        trial = tmp_path / f"trial-{kill_at}.duckdb"
        trial.write_bytes(path.read_bytes())
        subprocess.run(
            [sys.executable, "-c", KILL_SCRIPT, str(trial), str(kill_at), "after"],
            cwd=ROOT,
            capture_output=True,
            timeout=120,
        )
        saved = {part: part.read_bytes() for part in (trial, Path(f"{trial}.wal")) if part.exists()}
        probe = tmp_path / f"probe-{kill_at}.duckdb"
        for part, content in saved.items():
            Path(str(part).replace(trial.name, probe.name)).write_bytes(content)
        try:
            duckdb.connect(str(probe)).close()
        except duckdb.Error:
            break
    else:
        pytest.skip("DuckDB now replays every interrupted upgrade by itself")

    link = tmp_path / "linked.duckdb"
    link.symlink_to(trial)
    earlier = Path(f"{trial}.1.before-recovery")
    earlier.write_bytes(b"an earlier attempt's copy")
    side = Path(f"{trial}.wal.recovery")
    side.write_bytes(b"a second log beside the first")
    saved[side] = side.read_bytes()

    initialize_database(link)

    assert earlier.read_bytes() == b"an earlier attempt's copy"
    for part, content in saved.items():
        name = re.compile(re.escape(part.name) + r"\.\d+\.before-recovery")
        copies = [c for c in tmp_path.iterdir() if name.fullmatch(c.name) and c != earlier]
        assert [c.read_bytes() for c in copies] == [content]
    assert not list(tmp_path.glob("*.partial"))


def test_other_open_errors_are_not_swallowed(tmp_path: Path) -> None:
    path = tmp_path / "notes.duckdb"
    path.write_text("not a database")
    Path(f"{path}.wal").write_text("junk")
    with pytest.raises(duckdb.Error):
        initialize_database(path)
    assert path.read_text() == "not a database"
    assert not list(tmp_path.glob("*.before-recovery"))


def test_log_left_behind_by_a_deleted_database_does_not_block_a_new_one(tmp_path: Path) -> None:
    path = tmp_path / "gone.duckdb"
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import duckdb, os, sys; c = duckdb.connect(sys.argv[1]); "
            "c.execute('CREATE TABLE t (i INTEGER)'); os._exit(0)",
            str(path),
        ],
        check=True,
        timeout=120,
    )
    assert Path(f"{path}.wal").exists()
    path.unlink()

    initialize_database(path)

    assert path.exists()
    assert not list(tmp_path.glob("*.before-recovery"))


def test_a_log_that_a_normal_open_replays_is_not_recovered(tmp_path: Path) -> None:
    path = tmp_path / "healthy.duckdb"
    initialize_database(path)
    # DuckDB cannot replay this log read-only, although an ordinary open can.
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import duckdb, os, sys; c = duckdb.connect(sys.argv[1]); "
            "c.execute('CREATE TABLE z (i INTEGER PRIMARY KEY, s INTEGER DEFAULT 7)'); "
            "c.execute('INSERT INTO z (i) VALUES (1)'); "
            "c.execute('CREATE INDEX zi ON z (s)'); os._exit(0)",
            str(path),
        ],
        check=True,
        timeout=120,
    )

    initialize_database(path)

    assert [item.name for item in tmp_path.iterdir()] == [path.name]
    conn = duckdb.connect(str(path))
    try:
        assert conn.execute("SELECT i FROM z").fetchall() == [(1,)]
    finally:
        conn.close()
