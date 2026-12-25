"""Frozen capacity-matrix recipes (+1 changed, +2 failed candidate, SYNTH.Q, text
concentration). Qualification only.

Counter-based and deterministic: no randomness, no clock, no network. Authentic inputs are
never rewritten in place;
a variant is a new payload. Recipes are the pinned deterministic-seeds.json specification,
parameterised only so small
offline controls can use the same code with tiny counts. Synthetic output is labelled synthetic
everywhere.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from datetime import UTC, datetime, timedelta

SYNTH_CIK = "0000999999"
SYNTH_NAME = "Synthetic qualification corporation; not SEC evidence"
SYNTH_TICKER = "SYNTH.Q"
SYNTH_CLASS_A = "SYNTH.Q.A"
VARIANT_DELTA = {
    "initial": 0.0,
    "identical": 0.0,
    "changed_value": 1.0,
    "rollback": 2.0,
    "retry": 1.0,
}
OPERATIONS = ("initial", "identical", "changed_value", "rollback", "retry")
HISTORY_ROWS = 5000
HISTORY_MESSAGE = "synthetic historical qualification seed"
ROLLBACK_MESSAGE = "planned capacity-qualification rollback after fact batch"
EPOCH = datetime(2026, 10, 29, 1, 0, 0, tzinfo=UTC)
HISTORY_TIME = datetime(2026, 10, 29, 0, 0, 0, tzinfo=UTC)


class RecipeError(ValueError):
    """A recipe cannot be applied without losing coverage or changing nothing."""


def delta_for(operation: str) -> float:
    if operation.startswith("identical-repeat-"):
        return VARIANT_DELTA["changed_value"]
    try:
        return VARIANT_DELTA[operation]
    except KeyError:
        raise RecipeError(f"Unknown operation: {operation}") from None


def case_seed(case_id: str) -> int:
    return int(hashlib.sha256(f"equitytrace-capacity-v1:{case_id}".encode()).hexdigest()[:16], 16)


def run_id(case_id: str, operation_id: str) -> str:
    return hashlib.sha256(f"{case_id}:{operation_id}".encode()).hexdigest()[:32]


def persisted_time(ordinal: int) -> datetime:
    return EPOCH + timedelta(seconds=ordinal)


def operation_ids(case_id: str, repeats: int = 0) -> list[str]:
    return [*OPERATIONS, *(f"identical-repeat-{n:02d}" for n in range(1, repeats + 1))]


def canonical_bytes(value: object) -> bytes:
    """Pinned fixture encoding: UTF-8, sorted keys, compact separators, no ASCII escaping, no NaN,
    final LF."""
    text = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return (text + "\n").encode("utf-8")


def shift_company_facts(company_facts: dict, delta: float) -> dict:
    """Every raw observation `val` becomes float(val)+delta; all other fields are preserved.

    Rejects a nonfinite result and any observation whose shifted value is not representably
    different.
    """
    if delta == 0.0:
        return company_facts
    shifted = copy.deepcopy(company_facts)
    for concepts in shifted["facts"].values():
        for payload in concepts.values():
            for observations in payload["units"].values():
                for obs in observations:
                    before = float(obs["val"])
                    after = before + delta
                    if not math.isfinite(after) or after == before:
                        raise RecipeError(f"Value {before!r} has no representable +{delta} change")
                    obs["val"] = after
    return shifted


def synthetic_issuer(
    operation: str,
    *,
    facts: int,
    filings: int,
    concepts: int,
    groups: int,
    label_pool: list[tuple[str | None, str | None]],
    concentrated: dict[str, str] | None = None,
) -> tuple[dict, dict]:
    """SYNTH.Q submissions (single document, no archive references) and Company Facts for
    `operation`.

    `label_pool` is the UTF-8 lexical list of authentic (label, description) pairs; concept j
    takes item
    j % len(pool). `concentrated` replaces every label/description/primaryDocument with the
    given exact strings.
    """
    if not (facts and filings and concepts and groups >= concepts and label_pool):
        raise RecipeError(
            "Synthetic issuer needs positive counts, groups >= concepts and a label pool"
        )
    delta = delta_for(operation)
    extra = groups - concepts  # concepts 0..extra-1 also carry a "shares" unit
    if extra > concepts:
        raise RecipeError("Unit-group count exceeds two units per concept")
    sequence = [
        (j, unit)
        for j in range(concepts)
        for unit in (("USD", "shares") if j < extra else ("USD",))
    ]
    accessions = [f"{SYNTH_CIK}-26-{i + 1:06d}" for i in range(filings)]
    documents = [
        (concentrated["primaryDocument"] if concentrated else f"synthetic-{i + 1:06d}.htm")
        for i in range(filings)
    ]
    recent = {
        "accessionNumber": accessions,
        "form": ["10-K"] * filings,
        "filingDate": ["2026-01-02"] * filings,
        "reportDate": ["2025-12-31"] * filings,
        "acceptanceDateTime": ["2026-01-02T21:00:00Z"] * filings,
        "primaryDocument": documents,
    }
    retained_class = operation in ("initial", "identical")
    submissions = {
        "cik": SYNTH_CIK,
        "name": SYNTH_NAME,
        "tickers": [SYNTH_TICKER, SYNTH_CLASS_A] if retained_class else [SYNTH_TICKER],
        "exchanges": ["Nasdaq", "Nasdaq"] if retained_class else ["Nasdaq"],
        "filings": {"recent": recent},
    }
    payloads: dict[str, dict] = {}
    for j in range(concepts):
        label, description = label_pool[j % len(label_pool)]
        if concentrated:
            label, description = concentrated["label"], concentrated["description"]
        payloads[f"SyntheticConcept{j:04d}"] = {
            "label": label,
            "description": description,
            "units": {},
        }
    for i in range(facts):
        j, unit = sequence[i % groups]
        year = 2000 + i % 25
        payloads[f"SyntheticConcept{j:04d}"]["units"].setdefault(unit, []).append(
            {
                "val": 100000.125 + i + delta,
                "start": f"{year}-01-01",
                "end": f"{year}-12-31",
                "filed": "2026-01-02",
                "accn": accessions[i % filings],
                "form": "10-K",
                "fy": year,
                "fp": "FY",
                "frame": f"SYNTHETIC-{i:06d}",
            }
        )
    company_facts = {
        "cik": int(SYNTH_CIK),
        "entityName": SYNTH_NAME,
        "facts": {"us-gaap": payloads},
    }
    return submissions, company_facts


def mini_authentic_issuer(
    cik: str, ticker: str, *, facts: int, filings: int, archived: int = 0, name: str | None = None
) -> tuple[dict, list[tuple[str, dict]], dict]:
    """A tiny SEC-shaped stand-in used ONLY by offline controls; not evidence and labelled as such.

    Returns (primary submissions, [(archive filename, archive document)], Company Facts). When
    `archived` > 0 the last
    `archived` filings live in one archive file so archive fetching and merging are exercised.
    """
    accessions = [f"{cik}-26-{i + 1:06d}" for i in range(filings)]

    def arrays(rows: list[int]) -> dict:
        return {
            "accessionNumber": [accessions[i] for i in rows],
            "form": ["10-K" if i % 2 else "10-Q" for i in rows],
            "filingDate": ["2026-01-02" if i % 3 else "2026-02-03" for i in rows],
            "reportDate": ["2025-12-31"] * len(rows),
            "acceptanceDateTime": [
                ("2026-01-02T21:00:00Z" if i % 3 else "2026-02-03T14:30:15.000Z") if i % 5 else ""
                for i in rows
            ],
            "primaryDocument": [f"mini-{i}.htm" for i in rows],
            "isXBRL": [1] * len(rows),
        }

    split = filings - archived
    archive_name = f"CIK{cik}-submissions-001.json"
    primary = {
        "cik": cik,
        "name": name or f"Mini {ticker} (synthetic stand-in)",
        "entityType": "operating",
        "sic": "7372",
        "sicDescription": "Services",
        "fiscalYearEnd": "1231",
        "stateOfIncorporation": "DE",
        "tickers": [ticker],
        "exchanges": ["Nasdaq"],
        "filings": {
            "recent": arrays(list(range(split))),
            "files": [{"name": archive_name}] if archived else [],
        },
    }
    archives = [(archive_name, arrays(list(range(split, filings))))] if archived else []
    observations = []
    for i in range(facts):
        year = 2000 + i % 25
        observations.append(
            {
                "val": 1000.5 + i,
                "start": f"{year}-01-01",
                "end": f"{year}-12-31",
                "filed": "2026-01-02",
                "accn": accessions[i % filings],
                "form": "10-K",
                "fy": year,
                "fp": "FY",
                "frame": f"MINI-{i:06d}",
            }
        )
    company_facts = {
        "cik": int(cik),
        "entityName": primary["name"],
        "facts": {
            "us-gaap": {
                "MiniRevenue": {
                    "label": "Mini revenue",
                    "description": "Offline stand-in",
                    "units": {"USD": observations},
                }
            }
        },
    }
    return primary, archives, company_facts
