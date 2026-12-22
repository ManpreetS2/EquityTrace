"""Independent expected-state oracle for the SEC capacity adapter. Qualification only.

The expected state is derived from the pinned *input bytes* (submissions, archives and Company
Facts) plus the
frozen clocks and run IDs, with its own small normalizer. It imports nothing from
`equitytrace.sec.normalization`
and never reads the database under test to decide what is expected. Rows are held per issuer
and streamed through
a k-way merge into digests in primary-key order, so no second whole-database copy is built.

Scope is deliberately narrow and fails closed: timestamp/date shapes this oracle was not
written for raise
`OracleUnsupported` rather than being guessed, and two source rows that share a fact ID but
differ raise
`OracleAmbiguity` rather than letting an arbitrary order hide the difference.
"""

from __future__ import annotations

import hashlib
import heapq
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from sec_recovery_checks import canonical

EASTERN = ZoneInfo("America/New_York")
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

COLUMNS = {
    "issuers": [
        "cik",
        "legal_name",
        "entity_type",
        "sic",
        "sic_description",
        "fiscal_year_end",
        "state_of_incorporation",
        "created_at",
        "updated_at",
    ],
    "securities": ["ticker", "cik", "title", "exchange", "is_primary", "created_at", "updated_at"],
    "filings": [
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
        "created_at",
        "updated_at",
    ],
    "financial_facts": [
        "fact_id",
        "cik",
        "taxonomy",
        "concept",
        "label",
        "description",
        "unit",
        "value",
        "start_date",
        "end_date",
        "filing_date",
        "acceptance_datetime",
        "available_at",
        "accession_number",
        "form",
        "fiscal_year",
        "fiscal_period",
        "frame",
        "source_url",
        "created_at",
        "updated_at",
    ],
    "ingestion_runs": [
        "run_id",
        "ticker",
        "cik",
        "started_at",
        "finished_at",
        "status",
        "issuer_count",
        "security_count",
        "filing_count",
        "fact_count",
        "error_message",
        "created_at",
    ],
}
ORDER_BY = {
    "issuers": "cik",
    "securities": "ticker, cik",
    "filings": "accession_number, cik",
    "financial_facts": "fact_id",
    "ingestion_runs": "run_id",
}
TABLES = tuple(COLUMNS)


class OracleUnsupported(ValueError):
    """An input shape this oracle was not written for; never guessed."""


class OracleAmbiguity(ValueError):
    """The source does not determine a unique expected row."""


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _date(value: object) -> date | None:
    text = _text(value)
    if text is None:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _acceptance(value: object) -> datetime | None:
    """ISO with Z/offset -> UTC, empty -> None, date-only -> None. Anything else is refused."""
    text = _text(value)
    if text is None:
        return None
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        return None
    if text.endswith(("Z", "z")) or text[10:].count("+") or text[10:].count("-"):
        try:
            parsed = datetime.fromisoformat(text[:-1] + "+00:00" if text[-1] in "Zz" else text)
        except ValueError as error:
            raise OracleUnsupported(f"Unparseable acceptance timestamp: {text!r}") from error
        if parsed.tzinfo is None:
            raise OracleUnsupported(f"Acceptance timestamp lost its zone: {text!r}")
        return parsed.astimezone(UTC)
    raise OracleUnsupported(f"Acceptance timestamp form not covered by this oracle: {text!r}")


def _available(acceptance: datetime | None, filing_date: date | None) -> datetime:
    if acceptance is not None:
        return acceptance
    if filing_date is None:
        raise OracleUnsupported("Neither acceptance time nor filing date is available")
    return datetime.combine(filing_date, time(23, 59, 59), tzinfo=EASTERN).astimezone(UTC)


def _flag(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y"}
    return False


def _numeric(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    try:
        return float(text) if text else None
    except ValueError:
        return None


def _integer(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def cik10(value: object) -> str:
    digits = "".join(ch for ch in str(value) if ch.isdigit())
    if not digits:
        raise OracleUnsupported(f"Invalid CIK {value!r}")
    return digits.zfill(10)


def value_text(value: float) -> str:
    """Pinned normalization rule: ten significant digits if exact, else the shortest exact form."""
    short = f"{value:.10g}"
    return short if float(short) == value else repr(value)


def fact_id(parts: Iterable[str]) -> str:
    """Pinned normalization-rules.json: sha256 of the pipe-joined parts, first 32 hex characters."""
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:32]


def merge_submissions(primary: dict, archives: list[dict]) -> dict:
    """Primary `recent` arrays followed by each referenced archive in the order given."""
    combined = {
        k: list(v) if isinstance(v, list) else [] for k, v in primary["filings"]["recent"].items()
    }
    for archive in archives:
        for key, values in archive.items():
            if isinstance(values, list):
                combined.setdefault(key, []).extend(values)
    return {**primary, "filings": {**primary.get("filings", {}), "recent": combined}}


def derive_issuer(submissions: dict, cik: str) -> tuple:
    return (
        cik,
        _text(submissions.get("name")) or f"CIK {cik}",
        _text(submissions.get("entityType")),
        _text(submissions.get("sic")),
        _text(submissions.get("sicDescription")),
        _text(submissions.get("fiscalYearEnd")),
        _text(submissions.get("stateOfIncorporation"))
        or _text(submissions.get("stateOfIncorporationDescription")),
    )


def derive_securities(
    submissions: dict, cik: str, resolved_ticker: str, resolved_exchange: str | None
) -> list[tuple]:
    """(ticker, cik, title, exchange, is_primary); reported order, first occurrence wins."""
    title = _text(submissions.get("name"))
    tickers = submissions.get("tickers") or []
    exchanges = submissions.get("exchanges") or []
    resolved = resolved_ticker.strip().upper()
    rows: list[list] = []
    seen: set[str] = set()
    for index, value in enumerate(tickers):
        ticker = str(value or "").strip().upper()
        if not ticker or ticker in seen:
            continue
        seen.add(ticker)
        exchange = _text(exchanges[index]) if index < len(exchanges) else None
        rows.append([ticker, cik, title, exchange, ticker == resolved])
    if resolved not in seen:
        rows.insert(0, [resolved, cik, title, resolved_exchange, True])
    else:
        for row in rows:
            row[3] = row[3] or (resolved_exchange if row[0] == resolved else None)
    return [tuple(r) for r in rows]


def derive_filings(submissions: dict, cik: str) -> list[tuple]:
    """Rows without persistence timestamps, sorted by accession number."""
    recent = submissions["filings"]["recent"]
    accessions = recent.get("accessionNumber") or []

    def column(name: str) -> list:
        values = recent.get(name)
        values = list(values) if isinstance(values, list) else []
        return values[: len(accessions)] + [None] * (len(accessions) - len(values))

    forms, fdates, rdates = column("form"), column("filingDate"), column("reportDate")
    accepted, docs = column("acceptanceDateTime"), column("primaryDocument")
    fnums, films = column("fileNumber"), column("filmNumber")
    xbrl, inline = column("isXBRL"), column("isInlineXBRL")
    rows: dict[str, tuple] = {}
    for i, raw in enumerate(accessions):
        accession = str(raw or "").strip()
        filing_date = _date(fdates[i])
        if not accession or accession in rows or filing_date is None:
            continue
        acceptance = _acceptance(None if accepted[i] is None else str(accepted[i]))
        rows[accession] = (
            accession,
            cik,
            _text(forms[i]) or "UNKNOWN",
            filing_date,
            _date(rdates[i]),
            acceptance,
            _available(acceptance, filing_date),
            _text(docs[i]),
            _text(fnums[i]),
            _text(films[i]),
            _flag(xbrl[i]),
            _flag(inline[i]),
            SUBMISSIONS_URL.format(cik=cik),
        )
    return [rows[k] for k in sorted(rows)]


def derive_facts(company_facts: dict, cik: str, filings: list[tuple]) -> list[tuple]:
    """Fact rows without persistence timestamps, sorted by fact_id; duplicates must agree."""
    by_accession = {f[0]: f for f in filings}
    url = FACTS_URL.format(cik=cik)
    found: dict[str, tuple] = {}
    for taxonomy, concepts in (company_facts.get("facts") or {}).items():
        for concept, payload in concepts.items():
            label, description = _text(payload.get("label")), _text(payload.get("description"))
            for unit, observations in (payload.get("units") or {}).items():
                for obs in observations:
                    value = _numeric(obs.get("val"))
                    if value is None:
                        continue
                    start, end, filed = (
                        _date(obs.get("start")),
                        _date(obs.get("end")),
                        _date(obs.get("filed")),
                    )
                    accession, form = _text(obs.get("accn")), _text(obs.get("form"))
                    acceptance, filing_date = None, filed
                    if accession and accession in by_accession:
                        filing = by_accession[accession]
                        acceptance, filing_date = filing[5], filing[3] or filed
                        form = form or filing[2]
                    year, period, frame = (
                        _integer(obs.get("fy")),
                        _text(obs.get("fp")),
                        _text(obs.get("frame")),
                    )
                    identity = fact_id(
                        [
                            cik,
                            taxonomy,
                            concept,
                            unit,
                            start.isoformat() if start else "",
                            end.isoformat() if end else "",
                            accession or "",
                            form or "",
                            str(year or ""),
                            period or "",
                            frame or "",
                            value_text(value),
                        ]
                    )
                    row = (
                        identity,
                        cik,
                        taxonomy,
                        concept,
                        label,
                        description,
                        unit,
                        value,
                        start,
                        end,
                        filing_date,
                        acceptance,
                        _available(acceptance, filing_date),
                        accession,
                        form,
                        year,
                        period,
                        frame,
                        url,
                    )
                    previous = found.get(identity)
                    if previous is None or row[12] < previous[12]:
                        found[identity] = row
                    elif row[12] == previous[12] and row != previous:
                        raise OracleAmbiguity(
                            f"Fact ID {identity} has two different rows at one availability time"
                        )
    return [found[k] for k in sorted(found)]


@dataclass
class Publication:
    """One issuer's expected rows; persistence timestamps are attached when digests are streamed."""

    filings: list[tuple]
    facts: list[tuple]
    created: datetime
    updated: datetime


@dataclass
class ExpectedState:
    """Expected five-table state, advanced only by independently derived inputs and clocks."""

    issuers: dict[str, tuple] = field(default_factory=dict)
    securities: dict[tuple[str, str], tuple] = field(default_factory=dict)
    publications: dict[str, Publication] = field(default_factory=dict)
    runs: dict[str, tuple] = field(default_factory=dict)

    def start_run(self, run_id: str, ticker: str, cik: str, at: datetime) -> None:
        self.runs[run_id] = [run_id, ticker, cik, at, None, "running", 0, 0, 0, 0, None, None]

    def add_history(self, count: int, *, ticker: str, cik: str, at: datetime, message: str) -> None:
        """Synthetic failed audit rows inserted with explicit, frozen timestamps (never
        DB-clocked)."""
        for i in range(count):
            run_id = f"historical-{i:06d}"
            self.runs[run_id] = [run_id, ticker, cik, at, at, "failed", 0, 0, 0, 0, message, at]

    def fail_run(self, run_id: str, at: datetime, message: str) -> None:
        run = self.runs[run_id]
        run[4], run[5], run[10] = at, "failed", message

    def publish(
        self, run_id: str, *, submissions: dict, company_facts: dict, ticker: str,
        exchange: str | None, at: datetime,
    ) -> dict:  # fmt: skip
        cik = cik10(submissions["cik"])
        if cik10(company_facts["cik"]) != cik:
            raise OracleUnsupported("Submissions and Company Facts name different CIKs")
        filings = derive_filings(submissions, cik)
        facts = derive_facts(company_facts, cik, filings)
        issuer = derive_issuer(submissions, cik)
        old = self.issuers.get(cik)
        self.issuers[cik] = (*issuer, old[7] if old else at, at)
        for sec in derive_securities(submissions, cik, ticker, exchange):
            old_sec = self.securities.get((sec[0], sec[1]))
            self.securities[(sec[0], sec[1])] = (*sec, old_sec[5] if old_sec else at, at)
        self.publications[cik] = Publication(filings, facts, at, at)
        run = self.runs[run_id]
        run[4], run[5] = at, "success"
        run[6:10] = [1, sum(1 for s in self.securities if s[1] == cik), len(filings), len(facts)]
        return {"filings": len(filings), "facts": len(facts)}

    def _rows(self, table: str) -> Iterator[tuple]:
        if table == "issuers":
            yield from (self.issuers[k] for k in sorted(self.issuers))
        elif table == "securities":
            yield from (self.securities[k] for k in sorted(self.securities))
        elif table == "ingestion_runs":
            yield from (tuple(self.runs[k]) for k in sorted(self.runs))
        else:
            attribute = "filings" if table == "filings" else "facts"

            def stream(publication: Publication) -> Iterator[tuple]:
                for row in getattr(publication, attribute):
                    yield (*row, publication.created, publication.updated)

            # Issuers can share an accession number: order those rows by CIK, as the database does.
            yield from heapq.merge(
                *(stream(p) for p in self.publications.values()), key=lambda row: (row[0], row[1])
            )

    def digest_issuer(self, table: str, cik: str) -> dict:
        """Digest of one issuer's rows, in the same primary-key order as `SELECT ... WHERE cik = ?
        ORDER BY ...`."""
        if table == "issuers":
            rows: Iterable[tuple] = [self.issuers[cik]] if cik in self.issuers else []
        elif table == "securities":
            rows = [self.securities[k] for k in sorted(self.securities) if k[1] == cik]
        else:
            publication = self.publications.get(cik)
            attribute = "filings" if table == "filings" else "facts"
            rows = (
                (
                    (*row, publication.created, publication.updated)
                    for row in getattr(publication, attribute)
                )
                if publication
                else []
            )
        return digest_rows(COLUMNS[table], rows)

    def digest(self, table: str, *, run_created: dict[str, Any] | None = None) -> dict:
        """Digest in the same shape as `digest_query`. `ingestion_runs.created_at` is DB-clocked
        and set by caller."""
        rows = self._rows(table)
        if table == "ingestion_runs":
            created = run_created or {}
            rows = (
                row if row[-1] is not None else (*row[:-1], created.get(row[0])) for row in rows
            )
        return digest_rows(COLUMNS[table], rows)


def digest_rows(columns: list[str], rows: Iterable[tuple]) -> dict:
    """Same bytes as sec_recovery_checks.digest_query, so DB and oracle digests compare."""
    digest = hashlib.sha256(json.dumps(list(columns)).encode())
    count = 0
    for row in rows:
        digest.update((json.dumps([canonical(v) for v in row], sort_keys=True) + "\n").encode())
        count += 1
    return {"columns": list(columns), "rows": count, "sha256": digest.hexdigest()}
