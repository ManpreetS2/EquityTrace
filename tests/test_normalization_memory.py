"""Company Facts normalization must not multiply concept text per observation.

The SEC states a concept's label and description once for all of its observations.
These tests check object identity and what is handed to Polars, not process RSS.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import polars as pl
import pytest

from equitytrace.sec import normalization
from equitytrace.sec.normalization import normalize_company_facts

LABEL = "Long reported label " * 20
DESCRIPTION = "Long reported accounting description. " * 100


def _observation(end: str, value: float, *, filed: str = "2025-02-01") -> dict[str, Any]:
    return {
        "val": value,
        "end": end,
        "filed": filed,
        "accn": "0000999999-25-000001",
        "form": "10-K",
        "fy": 2024,
        "fp": "FY",
    }


def _payload(concepts: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    return {
        "cik": 999999,
        "facts": {
            "us-gaap": {
                name: {"label": LABEL, "description": DESCRIPTION, "units": {"USD": observations}}
                for name, observations in concepts.items()
            }
        },
    }


def test_observations_share_their_concept_text() -> None:
    facts = normalize_company_facts(
        _payload({"Assets": [_observation(f"20{y}-12-31", y) for y in range(10, 25)]})
    )

    assert len(facts) == 15
    assert facts[0].label == LABEL.strip()
    assert facts[0].description == DESCRIPTION.strip()
    assert len({id(fact.label) for fact in facts}) == 1
    assert len({id(fact.description) for fact in facts}) == 1


def test_concept_text_is_not_copied_into_polars(monkeypatch: pytest.MonkeyPatch) -> None:
    handed_over: list[str] = []
    real_frame = pl.DataFrame

    def recording_frame(data: Any = None, *args: Any, **kwargs: Any) -> pl.DataFrame:
        handed_over.append(repr(data))
        return real_frame(data, *args, **kwargs)

    monkeypatch.setattr(normalization.pl, "DataFrame", recording_frame)

    facts = normalize_company_facts(_payload({"Assets": [_observation("2024-12-31", 1)]}))

    assert len(facts) == 1
    assert not any("accounting description" in data for data in handed_over)
    assert not any("reported label" in data for data in handed_over)


def test_dedup_keeps_the_whole_earliest_row_and_orders_output() -> None:
    # fact_id excludes the filing date, so these two collide and the earlier one wins.
    facts = normalize_company_facts(
        _payload(
            {
                "Revenues": [_observation("2024-12-31", 5)],
                "Assets": [
                    _observation("2023-12-31", 1),
                    _observation("2024-12-31", 2, filed="2025-03-01"),
                    _observation("2024-12-31", 2, filed="2025-02-01"),
                    _observation("2024-12-31", 3, filed="2025-04-01"),
                ],
            }
        )
    )

    assert [(f.concept, f.end_date, f.value, f.filing_date) for f in facts] == [
        ("Assets", date(2024, 12, 31), 3.0, date(2025, 4, 1)),
        ("Assets", date(2024, 12, 31), 2.0, date(2025, 2, 1)),
        ("Assets", date(2023, 12, 31), 1.0, date(2025, 2, 1)),
        ("Revenues", date(2024, 12, 31), 5.0, date(2025, 2, 1)),
    ]
