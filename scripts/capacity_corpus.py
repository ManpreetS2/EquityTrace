"""Builds `IssuerSource`/`CaseSpec` objects: tiny offline stand-ins for controls, and the
pinned private corpus.

The private corpus is read lazily, one issuer's bytes at a time, from the verified snapshot
directory outside Git.
Nothing here writes corpus bytes anywhere. Stand-ins are labelled synthetic and are never evidence.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from capacity_adapter import CaseSpec, IssuerSource, expected_inputs
from capacity_oracle import ExpectedState, cik10
from capacity_recipes import (
    HISTORY_TIME,
    SYNTH_CIK,
    SYNTH_NAME,
    SYNTH_TICKER,
    canonical_bytes,
    delta_for,
    mini_authentic_issuer,
    persisted_time,
    run_id,
    shift_company_facts,
    synthetic_issuer,
)


class Latest:
    """Keep only the most recent expensive build alive; avoids retaining every corpus variant at
    once."""

    def __init__(self, build: Callable[[str], object]) -> None:
        self._build = build
        self._key: str | None = None
        self._value: object = None

    def __call__(self, key: str) -> object:
        if key != self._key:
            self._value, self._key = self._build(key), key
        return self._value


def authentic_source(
    ticker: str,
    cik: str,
    primary: Callable[[], bytes],
    archives: Callable[[], dict[str, bytes]],
    facts: Callable[[], dict],
    entry: dict,
) -> IssuerSource:
    """Authentic submissions/archives are served unchanged; only Company Facts `val` moves for a
    changed variant."""
    shifted = Latest(
        lambda operation: canonical_bytes(shift_company_facts(facts(), delta_for(operation)))
    )

    def facts_bytes(operation: str) -> bytes:
        if delta_for(operation) == 0.0:
            return original_facts()
        return shifted(operation)  # type: ignore[return-value]

    def original_facts() -> bytes:
        return canonical_bytes(facts())

    return IssuerSource(
        ticker=ticker,
        cik=cik,
        primary=lambda _operation: primary(),
        archives=lambda _operation: archives(),
        facts=facts_bytes,
        ticker_entry=entry,
    )


def synthetic_source(
    *,
    facts: int,
    filings: int,
    concepts: int,
    groups: int,
    label_pool: list,
    concentrated: dict | None = None,
) -> IssuerSource:
    built = Latest(
        lambda operation: synthetic_issuer(
            operation,
            facts=facts,
            filings=filings,
            concepts=concepts,
            groups=groups,
            label_pool=label_pool,
            concentrated=concentrated,
        )
    )
    return IssuerSource(
        ticker=SYNTH_TICKER,
        cik=SYNTH_CIK,
        primary=lambda operation: canonical_bytes(built(operation)[0]),  # type: ignore[index]
        archives=lambda _operation: {},
        facts=lambda operation: canonical_bytes(built(operation)[1]),  # type: ignore[index]
        ticker_entry={"cik_str": int(SYNTH_CIK), "ticker": SYNTH_TICKER, "title": SYNTH_NAME},
    )


def mini_authentic_source(
    ticker: str, cik: str, *, facts: int, filings: int, archived: int
) -> IssuerSource:
    primary, archives, company_facts = mini_authentic_issuer(
        cik, ticker, facts=facts, filings=filings, archived=archived
    )
    return authentic_source(
        ticker,
        cik,
        lambda: canonical_bytes(primary),
        lambda: {name: canonical_bytes(doc) for name, doc in archives},
        lambda: company_facts,
        {"cik_str": int(cik), "ticker": ticker, "title": primary["name"]},
    )


def mini_cases(history_rows: int = 200) -> list[CaseSpec]:
    """Three small cases that share the real code path: an authentic-shaped target with an
    archive and a
    multi-batch rollback, a SYNTH.Q joint case with identical repeats and class-retention, and
    text concentration."""
    background = tuple(
        sorted(
            (
                mini_authentic_source("MINIA", "0000111111", facts=300, filings=20, archived=5),
                mini_authentic_source("MINIB", "0000222222", facts=250, filings=12, archived=0),
            ),
            key=lambda s: s.ticker,
        )
    )
    pool = [
        ("Mini concept label", "Mini concept description"),
        (None, None),
        ("Second label", "Second description"),
    ]
    synth = dict(facts=2100, filings=40, concepts=12, groups=14, label_pool=pool)
    concentrated = {
        "label": "L" * 195,
        "description": "D" * 1668,
        "primaryDocument": "xslF345X03/wf-form4a_166120817922787.xml",
    }
    return [
        CaseSpec(
            "mini-authentic",
            mini_authentic_source("MINIT", "0000333333", facts=2100, filings=30, archived=6),
            background,
            history_rows=history_rows,
        ),
        CaseSpec(
            "mini-joint",
            synthetic_source(**synth),
            background,
            repeats=2,
            history_rows=history_rows,
        ),
        CaseSpec(
            "mini-text",
            synthetic_source(**synth, concentrated=concentrated),
            background,
            history_rows=history_rows,
        ),
    ]


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# ----- the pinned private corpus (read lazily from the verified snapshot; never copied into
# Git) -----

TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"


class Corpus:
    """Read-only view of the verified private snapshot; bytes are read on demand, not retained."""

    def __init__(self, snapshot: Path, coverage: dict) -> None:
        self.snapshot = snapshot
        self.coverage = coverage
        responses = load_json(snapshot / "acquisition.json")["responses"]
        self._paths = {url: snapshot / item["decoded_path"] for url, item in responses.items()}

    def read(self, url: str) -> bytes:
        return self._paths[url].read_bytes()

    def display_tickers(self) -> list[str]:
        return sorted(self.coverage)

    def request_ticker(self, display: str) -> str:
        return str(self.coverage[display]["canonical_request_ticker"])

    def cik(self, display: str) -> str:
        return str(self.coverage[display]["cik"])

    def primary_url(self, cik: str) -> str:
        return f"https://data.sec.gov/submissions/CIK{cik}.json"

    def facts_url(self, cik: str) -> str:
        return f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

    def archive_names(self, cik: str) -> list[str]:
        primary = json.loads(self.read(self.primary_url(cik)))
        return [item["name"] for item in primary["filings"].get("files", [])]

    def ticker_entry(self, request_ticker: str) -> dict:
        for entry in json.loads(self.read(TICKER_MAP_URL)).values():
            if str(entry.get("ticker", "")).upper() == request_ticker.upper():
                return entry
        raise KeyError(request_ticker)

    def source(self, display: str) -> IssuerSource:
        cik = self.cik(display)
        shifted = Latest(
            lambda operation: canonical_bytes(
                shift_company_facts(
                    json.loads(self.read(self.facts_url(cik))), delta_for(operation)
                )
            )
        )

        def facts(operation: str) -> bytes:
            if delta_for(operation) == 0.0:
                return self.read(
                    self.facts_url(cik)
                )  # exact pinned bytes for initial and identical
            return shifted(operation)  # type: ignore[return-value]

        return IssuerSource(
            ticker=self.request_ticker(display),
            cik=cik,
            primary=lambda _operation: self.read(self.primary_url(cik)),
            archives=lambda _operation: {
                name: self.read(f"https://data.sec.gov/submissions/{name}")
                for name in self.archive_names(cik)
            },
            facts=facts,
            ticker_entry=self.ticker_entry(self.request_ticker(display)),
        )

    def label_pool(self) -> list[tuple[str | None, str | None]]:
        """UTF-8 lexical list of all authentic (ticker, taxonomy, concept) items -> (label,
        description); nulls kept."""
        items: dict[tuple[str, str, str], tuple[str | None, str | None]] = {}
        for display in self.display_tickers():
            payload = json.loads(self.read(self.facts_url(self.cik(display))))
            for taxonomy, concepts in payload["facts"].items():
                for concept, item in concepts.items():
                    items[(display, taxonomy, concept)] = (
                        item.get("label"),
                        item.get("description"),
                    )
        return [
            items[key]
            for key in sorted(items, key=lambda k: tuple(part.encode("utf-8") for part in k))
        ]


def build_cases(
    matrix: dict, seeds: dict, corpus: Corpus, history_rows: int = 5000
) -> list[CaseSpec]:
    """The nine frozen cases from capacity-matrix.json, wired to pinned bytes. Nothing is executed
    here."""
    authentic = {display: corpus.source(display) for display in corpus.display_tickers()}
    pool_holder: list[list] = []

    def pool() -> list:
        if not pool_holder:
            pool_holder.append(corpus.label_pool())
        return pool_holder[0]

    winners = seeds["text_concentration"]["string_winners"]
    concentrated = {
        "label": winners["label"]["value"],
        "description": winners["description"]["value"],
        "primaryDocument": winners["primaryDocument"]["value"],
    }
    cases = []
    for item in matrix["cases"]:
        if item["id"].startswith("corpus-"):
            display = item["target"]
            target = authentic[display]
            background = tuple(
                sorted((s for d, s in authentic.items() if d != display), key=lambda s: s.ticker)
            )
            cases.append(CaseSpec(item["id"], target, background, history_rows=history_rows))
        else:
            background = tuple(sorted(authentic.values(), key=lambda s: s.ticker))
            synthetic = dict(
                facts=item["target_facts"],
                filings=item["target_filings"],
                concepts=item["target_concepts"],
                groups=item["target_unit_groups"],
            )
            target = _lazy_pool_source(
                synthetic, pool, concentrated if item["id"] == "text-concentration" else None
            )
            repeats = sum(1 for op in item["operations"] if op.startswith("identical-repeat-"))
            cases.append(
                CaseSpec(item["id"], target, background, repeats=repeats, history_rows=history_rows)
            )
    return cases


def _lazy_pool_source(
    synthetic: dict, pool: Callable[[], list], concentrated: dict | None
) -> IssuerSource:
    built = Latest(
        lambda operation: synthetic_issuer(
            operation, **synthetic, label_pool=pool(), concentrated=concentrated
        )
    )
    return IssuerSource(
        ticker=SYNTH_TICKER,
        cik=SYNTH_CIK,
        primary=lambda operation: canonical_bytes(built(operation)[0]),  # type: ignore[index]
        archives=lambda _operation: {},
        facts=lambda operation: canonical_bytes(built(operation)[1]),  # type: ignore[index]
        ticker_entry={"cik_str": int(SYNTH_CIK), "ticker": SYNTH_TICKER, "title": SYNTH_NAME},
    )


def expected_totals(case: CaseSpec) -> dict:
    """Derive final live totals purely from inputs through the independent oracle (no database, no
    ingestion)."""
    state = ExpectedState()
    state.add_history(
        case.history_rows, ticker=SYNTH_TICKER, cik=SYNTH_CIK, at=HISTORY_TIME, message="h"
    )
    background = {}
    for ordinal, source in enumerate(case.background):
        merged, facts, _ = expected_inputs(source, "initial")
        identity = run_id(case.case_id, f"setup-{source.ticker}")
        state.start_run(identity, source.ticker.upper(), cik10(source.cik), persisted_time(ordinal))
        background[source.ticker] = state.publish(
            identity, submissions=merged, company_facts=facts, ticker=source.ticker.upper(),
            exchange=None, at=persisted_time(ordinal),
        )  # fmt: skip
    initial_facts = sum(len(p.facts) for p in state.publications.values())
    initial_filings = sum(len(p.filings) for p in state.publications.values())
    operations = [
        "initial",
        "identical",
        "changed_value",
        "retry",
        *(f"identical-repeat-{n:02d}" for n in range(1, case.repeats + 1)),
    ]
    target = {}
    for ordinal, operation in enumerate(operations):
        merged, facts, _ = expected_inputs(case.target, operation)
        identity = run_id(case.case_id, operation)
        state.start_run(
            identity,
            case.target.ticker.upper(),
            cik10(case.target.cik),
            persisted_time(100 + ordinal),
        )
        target[operation] = state.publish(
            identity, submissions=merged, company_facts=facts, ticker=case.target.ticker.upper(),
            exchange=None, at=persisted_time(100 + ordinal),
        )  # fmt: skip
    return {
        "initial_background_facts": initial_facts,
        "initial_background_filings": initial_filings,
        "target": target,
        "final_live_facts": sum(len(p.facts) for p in state.publications.values()),
        "final_live_filings": sum(len(p.filings) for p in state.publications.values()),
        "final_live_securities": len(state.securities),
    }
