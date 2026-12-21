"""Exact persistence equivalence, fail-closed bounded column insertion, and bounded transaction
memory for filing batches."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta, timezone

import duckdb
import pytest

from equitytrace.models import Filing, Issuer
from equitytrace.repositories import filings as module
from equitytrace.repositories.filings import FilingsRepository, _insert_filing_columns
from equitytrace.repositories.issuers import IssuersRepository

FIELDS = [
    "accession_number",
    "cik",
    "form",
    "filing_date",
    "report_date",
    "acceptance_datetime",
    "available_at",
    "primary_document",
    "file_number",
    "film_number",
    "is_xbrl",
    "is_inline_xbrl",
    "source_url",
]
NOW = datetime(2026, 1, 2, 3, 4, 5, 678901, tzinfo=UTC)


def evidence() -> list[Filing]:
    offset = timezone(timedelta(hours=5, minutes=30))
    return [
        Filing(
            accession_number="0000000001-26-000001",
            cik="1",
            form="10-K/A",
            filing_date=date(2026, 1, 2),
            report_date=date(2024, 2, 29),
            acceptance_datetime=datetime(2026, 1, 2, 10, 30, 0, 123456, tzinfo=offset),
            available_at=datetime(2026, 1, 2, 11, 0, 0, 654321, tzinfo=offset),
            primary_document="xslF345X03/wf-form4a_03b1'quoted'.xml",
            file_number="001-37845",
            film_number="26123456",
            is_xbrl=True,
            is_inline_xbrl=True,
            source_url="https://www.sec.gov/Archives/edgar/data/1/exact.htm?x=1&y=2",
        ),
        Filing(
            accession_number="0000000001-26-000002",
            cik="1",
            form="8-K",
            filing_date=date(2026, 2, 3),
            available_at=NOW,
        ),
    ]


def stored_bytes(conn) -> bytes:
    def exact(value):
        if isinstance(value, datetime):
            return value.astimezone(UTC).isoformat()
        if isinstance(value, date):
            return value.isoformat()
        return value

    rows = conn.execute("SELECT * FROM filings ORDER BY accession_number").fetchall()
    return json.dumps([[exact(v) for v in row] for row in rows], ensure_ascii=False).encode()


def test_all_15_fields_match_previous_row_writer(db, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr(module, "datetime", Clock)
    filings = evidence()
    with db.session() as conn:
        IssuersRepository(conn).upsert(Issuer(cik="1", legal_name="Exact"))
        # Independent row-wise VALUES oracle, matching the prior persisted column order.
        rows = [[getattr(f, field) for field in FIELDS] + [NOW, NOW] for f in filings]
        conn.executemany("INSERT INTO filings VALUES (" + ",".join(["?"] * 15) + ")", rows)
        expected = stored_bytes(conn)
        conn.execute("BEGIN")
        FilingsRepository(conn).upsert_many(filings)
        conn.execute("COMMIT")
        assert stored_bytes(conn) == expected
        for sql_type, actual in zip(
            [t for _, t in module._FILING_COLUMN_TYPES],
            conn.execute("DESCRIBE filings").fetchall(),
            strict=True,
        ):
            assert (
                "TIMESTAMP WITH TIME ZONE" if sql_type == "TIMESTAMPTZ" else sql_type
            ) == actual[1]
        FilingsRepository(conn).upsert_many([])
        _insert_filing_columns(conn, [[] for _ in range(15)])
        assert stored_bytes(conn) == expected


def test_replacing_an_issuer_removes_filings_absent_from_the_new_snapshot(db):
    first, second = evidence()
    with db.session() as conn:
        IssuersRepository(conn).upsert(Issuer(cik="1", legal_name="Exact"))
        FilingsRepository(conn).upsert_many([first, second])
        FilingsRepository(conn).upsert_many([second])
        assert conn.execute("SELECT accession_number FROM filings").fetchall() == [
            (second.accession_number,)
        ]


def test_multi_issuer_batches_still_upsert_by_accession(db):
    first, _ = evidence()
    other = Filing(**{**first.model_dump(), "cik": "2", "accession_number": "0000000002-26-000001"})
    changed = Filing(**{**first.model_dump(), "form": "10-K"})
    with db.session() as conn:
        IssuersRepository(conn).upsert(Issuer(cik="1", legal_name="One"))
        IssuersRepository(conn).upsert(Issuer(cik="2", legal_name="Two"))
        FilingsRepository(conn).upsert_many([first, other])
        FilingsRepository(conn).upsert_many([changed, other])
        assert conn.execute("SELECT form FROM filings ORDER BY accession_number").fetchall() == [
            ("10-K",),
            ("10-K/A",),
        ]


@pytest.mark.parametrize("kind", ["missing", "extra", "ragged", "oversized", "nonarray"])
def test_invalid_array_shape_never_executes_sql(kind):
    class NoSQL:
        def execute(self, *args):
            pytest.fail("Invalid arrays reached SQL")

    columns = [[] for _ in range(15)]
    if kind == "missing":
        columns.pop()
    elif kind == "extra":
        columns.append([])
    elif kind == "ragged":
        columns[3].append(date(2026, 1, 2))
    elif kind == "oversized":
        columns = [[None] * 501 for _ in range(15)]
    else:
        columns[3] = None
    with pytest.raises(ValueError, match="column arrays"):
        _insert_filing_columns(NoSQL(), columns)


@pytest.mark.parametrize("kind", ["duplicate", "invalid_date", "invalid_boolean"])
def test_failed_set_insert_preserves_published_contents_on_rollback(db, kind):
    with db.session() as conn:
        IssuersRepository(conn).upsert(Issuer(cik="1", legal_name="Exact"))
        FilingsRepository(conn).upsert_many(evidence())
        before = stored_bytes(conn)
        conn.execute("BEGIN")
        with pytest.raises(duckdb.Error):
            if kind == "duplicate":
                FilingsRepository(conn).upsert_many([evidence()[0]] * 2)
            else:
                row = [getattr(evidence()[0], f) for f in FIELDS] + [NOW, NOW]
                row[3 if kind == "invalid_date" else 10] = "not-a-value"
                _insert_filing_columns(conn, [[v] for v in row])
        conn.execute("ROLLBACK")
        assert stored_bytes(conn) == before


def test_large_issuer_replacement_keeps_transaction_memory_small(db):
    """E4 rehearsal regression: 4,536 filings (the largest frozen issuer) written row-wise inside
    one transaction held ~1.5 GiB of DuckDB-tracked memory until COMMIT (about 830 MiB resident).
    Column batches hold a few MiB."""
    filings = [
        Filing(
            accession_number=f"0000000001-26-{i:06d}",
            cik="1",
            form="10-Q",
            filing_date=date(2026, 1, 2),
            available_at=NOW,
            primary_document=f"synthetic-{i:06d}.htm",
        )
        for i in range(4536)
    ]
    with db.session() as conn:
        IssuersRepository(conn).upsert(Issuer(cik="1", legal_name="Large"))
        conn.execute("BEGIN")
        FilingsRepository(conn).upsert_many(filings)
        held = conn.execute(
            "SELECT sum(memory_usage_bytes) FROM duckdb_memory() WHERE tag = 'IN_MEMORY_TABLE'"
        ).fetchone()[0]
        conn.execute("COMMIT")
        assert conn.execute("SELECT count(*) FROM filings").fetchone()[0] == 4536
    assert held < 64 * 1024 * 1024, f"transaction held {held / 2**20:.1f} MiB"
