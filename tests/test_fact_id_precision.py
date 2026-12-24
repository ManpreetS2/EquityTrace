"""Values that differ after the tenth digit must keep separate fact IDs (#100)."""

from __future__ import annotations

import hashlib
import importlib
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from equitytrace.database import initialize_database
from equitytrace.models import FinancialFact, Issuer, Security, compute_fact_id
from equitytrace.repositories.ingestion import save_company_snapshot
from equitytrace.sec.normalization import deduplicate_facts

STAMP = datetime(2024, 3, 15, 21, 0, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[1]


def _fact(value: float, concept: str = "Assets") -> FinancialFact:
    return FinancialFact(
        cik="0000000042",
        taxonomy="us-gaap",
        concept=concept,
        unit="USD",
        value=value,
        end_date=date(2023, 12, 31),
        filing_date=date(2024, 2, 1),
        acceptance_datetime=STAMP,
        available_at=STAMP,
        accession_number="0000000042-24-000001",
        form="10-K",
        fiscal_year=2023,
        fiscal_period="FY",
    )


def _old_id(fact: FinancialFact) -> str:
    """The v1.0 ID: the value rounded to ten significant digits."""
    parts = [
        fact.cik,
        fact.taxonomy,
        fact.concept,
        fact.unit,
        "",
        fact.end_date.isoformat() if fact.end_date else "",
        fact.accession_number or "",
        fact.form or "",
        str(fact.fiscal_year or ""),
        fact.fiscal_period or "",
        fact.frame or "",
        f"{fact.value:.10g}",
    ]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:32]


def test_nearly_identical_values_are_both_kept() -> None:
    first, second = _fact(12_345_678_901.0), _fact(12_345_678_902.0)
    assert compute_fact_id(first) != compute_fact_id(second)
    assert len(deduplicate_facts([first, second])) == 2


def test_model_and_mapping_forms_agree() -> None:
    fact = _fact(12_345_678_901.0)
    assert compute_fact_id(fact) == compute_fact_id(fact.model_dump())


def test_values_that_ten_digits_hold_exactly_keep_their_id() -> None:
    for value in (0.0, 123.0, -4.5, 0.1, 394_328_000_000.0, 1e21):
        assert compute_fact_id(_fact(value)) == _old_id(_fact(value))


def test_upgrade_rewrites_only_ids_that_lost_digits(tmp_path: Path) -> None:
    path = tmp_path / "old.duckdb"
    db = initialize_database(path)
    exact, rounded = _fact(123.0), _fact(12_345_678_901.0, "Liabilities")
    with db.session() as conn:
        save_company_snapshot(
            conn,
            issuer=Issuer(cik="0000000042", legal_name="Legacy Co"),
            securities=[Security(ticker="LEG", cik="0000000042", is_primary=True)],
            filings=[],
            facts=[f.model_copy(update={"fact_id": _old_id(f)}) for f in (exact, rounded)],
        )
        conn.execute("DELETE FROM schema_migrations WHERE version = '1.1.0-a'")

    def rows() -> list[tuple[object, ...]]:
        with db.session() as conn:
            return conn.execute("SELECT * FROM financial_facts ORDER BY concept").fetchall()

    before = rows()
    initialize_database(path)
    after = rows()
    assert [r[0] for r in after] == [compute_fact_id(exact), compute_fact_id(rounded)]
    assert after[0] == before[0]
    assert after[1][0] != before[1][0]
    assert after[1][1:] == before[1][1:]
    initialize_database(path)
    assert rows() == after
    with db.session() as conn:
        found = conn.execute(
            "SELECT value FROM financial_facts WHERE fact_id = ?", [compute_fact_id(rounded)]
        ).fetchall()
    assert found == [(12_345_678_901.0,)]


def test_oracle_uses_the_same_value_text() -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        oracle = importlib.import_module("capacity_oracle")
    finally:
        sys.path.remove(str(ROOT / "scripts"))
    for value in (123.0, 12_345_678_901.0):
        fact = _fact(value)
        parts = [fact.cik, fact.taxonomy, fact.concept, fact.unit, "", "2023-12-31"]
        parts += [fact.accession_number or "", "10-K", "2023", "FY", ""]
        assert oracle.fact_id([*parts, oracle.value_text(value)]) == compute_fact_id(fact)
