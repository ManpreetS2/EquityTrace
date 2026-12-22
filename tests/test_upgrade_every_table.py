"""Upgrading a populated pre-shared-filing database keeps every row in every table.

The old shape is the fb1521be one: `filings` keyed by accession number alone, no `1.0.0-b`
migration. All rows are made up. The kill test ends the upgrading process before and after each
`execute` call (the schema script is one call).
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

from equitytrace.database import initialize_database

ROWS = 4
ROOT = Path(__file__).resolve().parents[1]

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


def _value(table: str, column: str, kind: str, row: int) -> object:
    if kind == "VARCHAR":
        if column.endswith("_json"):
            return json.dumps({"row": row, "text": "Zürich 漢"})
        return f"{table}.{column}.{row}" + (" ' ; -- \n" if row == 3 else "")
    if kind == "DATE":
        return dt.date(2024, 2, 27) + dt.timedelta(days=row)
    if kind.startswith("TIMESTAMP"):
        return dt.datetime(2024, 3, 10, 6, 59, 59, 123456, tzinfo=dt.UTC) + dt.timedelta(days=row)
    if kind == "DOUBLE":
        return [0.0, -1.5, 1.7e308, 12345678901.234567][row]
    if kind in ("BIGINT", "INTEGER"):
        return [0, -1, 2**31 - 10, 7][row]
    if kind == "BOOLEAN":
        return row % 2 == 0
    if kind.startswith("DECIMAL"):
        return [Decimal("0"), Decimal("-1.5"), Decimal("123456789012.123456"), Decimal("7")][row]
    raise AssertionError(f"no made-up value for {kind} {table}.{column}: extend this test")


def _tables(conn: duckdb.DuckDBPyConnection) -> list[str]:
    rows = conn.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main' ORDER BY 1"
    ).fetchall()
    return [str(r[0]) for r in rows]


def _fill_every_table(conn: duckdb.DuckDBPyConnection) -> None:
    constraints = conn.execute(
        "SELECT table_name, constraint_type, constraint_column_names, referenced_table, "
        "referenced_column_names FROM duckdb_constraints() WHERE schema_name = 'main'"
    ).fetchall()
    foreign = [c for c in constraints if c[1] == "FOREIGN KEY"]
    pending = [t for t in _tables(conn) if t != "schema_migrations"]
    done: dict[str, list[dict[str, object]]] = {}
    while pending:
        table = next(
            t for t in pending if all(f[3] in done for f in foreign if f[0] == t and f[3] != t)
        )
        pending.remove(table)
        keyed = {
            name
            for c in constraints
            if c[0] == table and c[1] in ("PRIMARY KEY", "UNIQUE")
            for name in c[2]
        }
        columns = conn.execute(
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
            "WHERE table_name = ? ORDER BY ordinal_position",
            [table],
        ).fetchall()
        rows = []
        for index in range(ROWS):
            row = {
                name: None
                if index == 1 and nullable == "YES" and name not in keyed
                else _value(table, name, str(kind).split(" ")[0], index)
                for name, kind, nullable in columns
            }
            for f in foreign:
                if f[0] == table:
                    for child, parent in zip(f[2], f[4], strict=True):
                        row[child] = done[f[3]][index][parent]
            rows.append(row)
            conn.execute(
                f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                list(row.values()),
            )
        done[table] = rows


# `filings` and its indexes exactly as fb1521be created them.
OLD_FILINGS = [
    """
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
    """,
    "CREATE INDEX idx_filings_cik ON filings(cik)",
    "CREATE INDEX idx_filings_form ON filings(form)",
    "CREATE INDEX idx_filings_available_at ON filings(available_at)",
]
OLD_KEY = ["accession_number"]
NEW_KEY = ["cik", "accession_number"]


def _old_database(path: Path) -> None:
    db = initialize_database(path)
    with db.session() as conn:
        conn.execute("DROP TABLE filings")
        for statement in OLD_FILINGS:
            conn.execute(statement)
        conn.execute("DELETE FROM schema_migrations WHERE version = '1.0.0-b'")
        _fill_every_table(conn)


def _filings_key(path: Path, scratch: Path) -> list[str]:
    conn = duckdb.connect(str(_copy(path, scratch)))
    try:
        row = conn.execute(
            "SELECT constraint_column_names FROM duckdb_constraints() "
            "WHERE table_name = 'filings' AND constraint_type = 'PRIMARY KEY'"
        ).fetchone()
        assert row is not None
        return list(row[0])
    finally:
        conn.close()


def _assert_upgraded(path: Path, scratch: Path) -> None:
    assert _filings_key(path, scratch) == NEW_KEY
    conn = duckdb.connect(str(_copy(path, scratch)))
    try:
        indexes = conn.execute(
            "SELECT index_name FROM duckdb_indexes() WHERE table_name = 'filings'"
        ).fetchall()
        assert {str(r[0]) for r in indexes} == {
            "idx_filings_accession",
            "idx_filings_cik",
            "idx_filings_form",
            "idx_filings_available_at",
        }
        assert conn.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version = '1.0.0-b'"
        ).fetchone() == (1,)
    finally:
        conn.close()


def _rows(path: Path, scratch: Path) -> dict[str, list[str]]:
    """Every row of every table, read from a copy so the original files are untouched."""
    copy = _copy(path, scratch)
    conn = duckdb.connect(str(copy))
    try:
        conn.execute("SET TimeZone = 'UTC'")
        return {
            table: sorted(repr(r) for r in conn.execute(f"SELECT * FROM {table}").fetchall())
            for table in _tables(conn)
        }
    finally:
        conn.close()


def _copy(path: Path, directory: Path) -> Path:
    shutil.rmtree(directory, ignore_errors=True)
    directory.mkdir()
    for part in path.parent.glob(path.name + "*"):
        shutil.copy(part, directory / part.name)
    return directory / path.name


def _assert_nothing_lost(before: dict[str, list[str]], after: dict[str, list[str]]) -> None:
    assert set(after) == set(before)
    for table, rows in before.items():
        if table == "schema_migrations":
            assert set(rows) <= set(after[table])
        else:
            assert after[table] == rows, table


def test_upgrade_keeps_every_row_in_every_table(tmp_path: Path) -> None:
    path = tmp_path / "old.duckdb"
    _old_database(path)
    before = _rows(path, tmp_path / "read")
    assert all(before.values())
    assert _filings_key(path, tmp_path / "read") == OLD_KEY

    initialize_database(path)
    _assert_upgraded(path, tmp_path / "read")
    after = _rows(path, tmp_path / "read")
    _assert_nothing_lost(before, after)
    initialize_database(path)
    assert _rows(path, tmp_path / "read") == after


@pytest.mark.skipif(sys.platform == "win32", reason="needs SIGKILL")
def test_upgrade_killed_at_any_execute_call_recovers(tmp_path: Path) -> None:
    base = tmp_path / "base" / "old.duckdb"
    base.parent.mkdir()
    _old_database(base)
    before = _rows(base, tmp_path / "read")

    def upgrade(path: Path, kill_at: int, when: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-c", KILL_SCRIPT, str(path), str(kill_at), when],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )

    complete = upgrade(_copy(base, tmp_path / "count"), 0, "before")
    assert complete.returncode == 0, complete.stderr
    statements = int(complete.stdout)
    assert statements > 10

    for kill_at in range(1, statements + 1):
        for when in ("before", "after"):
            path = _copy(base, tmp_path / "kill")
            killed = upgrade(path, kill_at, when)
            assert killed.returncode == -9, (kill_at, when, killed.stderr)
            _assert_nothing_lost(before, _rows(path, tmp_path / "read"))
            assert _filings_key(path, tmp_path / "read") in (OLD_KEY, NEW_KEY)
            initialize_database(path)
            _assert_nothing_lost(before, _rows(path, tmp_path / "read"))
            _assert_upgraded(path, tmp_path / "read")
