"""One SEC filing can belong to several issuers; each issuer keeps its own row."""

from __future__ import annotations

import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest

from equitytrace import database as database_module
from equitytrace.database import Database, initialize_database
from equitytrace.demo.prepare import DemoPaths
from equitytrace.demo.service import DemoService
from equitytrace.models import Filing, Issuer, Security
from equitytrace.repositories.filings import FilingsRepository
from equitytrace.repositories.ingestion import save_company_snapshot

STAMP = datetime(2024, 2, 14, 21, 0, tzinfo=UTC)
SHARED = "0000000001-24-000001"
COMPANIES = {"AAA": "0000000001", "BBB": "0000000002"}
OLD_TABLE = """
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


def _filing(cik: str, accession: str = SHARED, form: str = "SC 13G/A") -> Filing:
    return Filing(
        accession_number=accession,
        cik=cik,
        form=form,
        filing_date=date(2024, 2, 14),
        report_date=None,
        acceptance_datetime=STAMP,
        available_at=STAMP,
        source_url=f"https://example.invalid/{cik}",
    )


def _save(conn: duckdb.DuckDBPyConnection, ticker: str, filings: list[Filing]) -> None:
    cik = COMPANIES[ticker]
    save_company_snapshot(
        conn,
        issuer=Issuer(cik=cik, legal_name=f"{ticker} Co"),
        securities=[Security(ticker=ticker, cik=cik, is_primary=True)],
        filings=filings,
        facts=[],
    )


def _rows(conn: duckdb.DuckDBPyConnection) -> list[tuple[object, ...]]:
    return conn.execute("SELECT * FROM filings ORDER BY cik, accession_number").fetchall()


def _key(conn: duckdb.DuckDBPyConnection) -> list[str]:
    row = conn.execute(
        "SELECT constraint_column_names FROM duckdb_constraints() "
        "WHERE schema_name = 'main' AND table_name = 'filings' AND constraint_type = 'PRIMARY KEY'"
    ).fetchone()
    assert row is not None
    return list(row[0])


def _old_database(path: Path) -> list[tuple[object, ...]]:
    """A populated database whose filings table still has the accession-only key."""
    db = initialize_database(path)
    with db.session() as conn:
        _save(conn, "AAA", [])
        _save(conn, "BBB", [])
        conn.execute("DROP TABLE filings")
        conn.execute(OLD_TABLE)
        conn.execute("DELETE FROM schema_migrations WHERE version = '1.0.0-b'")
        for cik, accession in (("0000000001", SHARED), ("0000000002", "0000000002-24-000009")):
            conn.execute(
                "INSERT INTO filings (accession_number, cik, form, filing_date, available_at) "
                "VALUES (?, ?, '10-K', DATE '2024-02-14', ?)",
                [accession, cik, STAMP],
            )
        assert _key(conn) == ["accession_number"]
        return _rows(conn)


@pytest.mark.parametrize("order", [("AAA", "BBB"), ("BBB", "AAA")])
def test_shared_filing_is_kept_for_both_issuers_in_either_order(
    tmp_path: Path, order: tuple[str, str]
) -> None:
    db = initialize_database(tmp_path / "shared.duckdb")
    with db.session() as conn:
        for ticker in (*order, order[0]):  # the repeat replaces only its own rows
            _save(conn, ticker, [_filing(COMPANIES[ticker])])
        assert [(row[1], row[0]) for row in _rows(conn)] == [
            ("0000000001", SHARED),
            ("0000000002", SHARED),
        ]
        for ticker, cik in COMPANIES.items():
            assert [f.cik for f in FilingsRepository(conn).list_for_ticker(ticker)] == [cik]


def test_mixed_issuer_upsert_updates_only_the_matching_issuer(tmp_path: Path) -> None:
    db = initialize_database(tmp_path / "mixed.duckdb")
    with db.session() as conn:
        for ticker in COMPANIES:
            _save(conn, ticker, [])
        both = [_filing(cik) for cik in COMPANIES.values()]
        FilingsRepository(conn).upsert_many(both)
        FilingsRepository(conn).upsert_many([both[0].model_copy(update={"form": "10-K"}), both[1]])
        assert [(row[1], row[2]) for row in _rows(conn)] == [
            ("0000000001", "10-K"),
            ("0000000002", "SC 13G/A"),
        ]


def test_same_issuer_and_accession_twice_is_still_rejected(tmp_path: Path) -> None:
    db = initialize_database(tmp_path / "duplicate.duckdb")
    with db.session() as conn, pytest.raises(duckdb.ConstraintException):
        _save(conn, "AAA", [_filing("0000000001"), _filing("0000000001")])


def test_demo_lookup_returns_the_filing_of_the_requested_company(tmp_path: Path) -> None:
    paths = DemoPaths(tmp_path)
    with initialize_database(paths.database).session() as conn:
        for ticker, cik in COMPANIES.items():
            _save(conn, ticker, [_filing(cik, form=f"form-{ticker}")])
    service = DemoService(tmp_path)
    a, b = ("AAA", SHARED), ("BBB", SHARED)
    assert [f.form for f in service.source_filings((b, ("AAA", "0000000001-24-000999")))] == [
        "form-BBB"
    ]
    assert [f.form for f in service.source_filings((a,))] == ["form-AAA"]
    assert [f.form for f in service.source_filings((b, a, b))] == ["form-AAA", "form-BBB"]
    assert service.source_filings(()) == []


def test_upgrade_keeps_every_row_and_then_accepts_a_shared_filing(tmp_path: Path) -> None:
    path = tmp_path / "old.duckdb"
    before = _old_database(path)
    for _ in range(2):  # repeatable
        Database(path).initialize()
    with Database(path).session() as conn:
        assert _rows(conn) == before
        assert _key(conn) == ["cik", "accession_number"]
        indexes = {
            r[0]
            for r in conn.execute(
                "SELECT index_name FROM duckdb_indexes() WHERE table_name = 'filings'"
            ).fetchall()
        }
        assert set(database_module._FILINGS_INDEXES) == indexes
        assert conn.execute(
            "SELECT count(*) FROM schema_migrations WHERE version = '1.0.0-b'"
        ).fetchone() == (1,)
        FilingsRepository(conn).upsert_many([_filing("0000000002")])
        assert (SHARED, "0000000002") in {(r[0], r[1]) for r in _rows(conn)}


def test_failed_upgrade_leaves_the_original_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "old.duckdb"
    before = _old_database(path)
    monkeypatch.setattr(database_module, "_FILINGS_INDEXES", {"idx_filings_cik": "no_such_column"})
    with pytest.raises(duckdb.Error):
        Database(path).initialize()
    conn = duckdb.connect(str(path))
    try:
        assert _rows(conn) == before and _key(conn) == ["accession_number"]
    finally:
        conn.close()


def test_crash_right_after_the_upgrade_leaves_a_database_that_opens(tmp_path: Path) -> None:
    path = tmp_path / "old.duckdb"
    before = _old_database(path)
    script = """
import os, sys
from pathlib import Path
from equitytrace.database import Database

class DiesOnClose:
    def __init__(self, conn): self._conn = conn
    def __getattr__(self, name): return getattr(self._conn, name)
    def close(self): os._exit(9)

class Crashing(Database):
    def connect(self, *, read_only=False): return DiesOnClose(super().connect(read_only=read_only))

Crashing(Path(sys.argv[1])).initialize()
"""
    done = subprocess.run([sys.executable, "-c", script, str(path)], timeout=60, check=False)
    assert done.returncode == 9
    with Database(path).session() as conn:
        assert _rows(conn) == before
        assert _key(conn) == ["cik", "accession_number"]


def test_upgrade_ignores_a_filings_table_in_another_schema(tmp_path: Path) -> None:
    path = tmp_path / "old.duckdb"
    _old_database(path)
    with Database(path).session() as conn:
        conn.execute("CREATE SCHEMA aaa")
        conn.execute(
            "CREATE TABLE aaa.filings (cik VARCHAR, accession_number VARCHAR, "
            "PRIMARY KEY (cik, accession_number))"
        )
    Database(path).initialize()
    with Database(path).session() as conn:
        assert _key(conn) == ["cik", "accession_number"]


def test_new_and_upgraded_tables_have_the_same_columns(tmp_path: Path) -> None:
    _old_database(tmp_path / "old.duckdb")
    shapes = []
    for name in ("old.duckdb", "new.duckdb"):
        with initialize_database(tmp_path / name).session() as conn:
            shapes.append(conn.execute("PRAGMA table_info('filings')").fetchall())
    assert shapes[0] == shapes[1]
