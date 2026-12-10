"""The production-code side of one capacity operation: ingest and reconcile, nothing else.

This module is what the WORKER process runs, so it must never import the independent oracle,
the corpus or the evidence code (the split tests enforce it). It contains no expectations: it
runs `IngestionRepository.ingest_ticker` and `reconcile_run` unchanged over the production
`SecClient` on an offline transport and reports what happened. Everything that decides whether
that was correct lives in the controller.

The wrapper-only replacements (frozen clocks, frozen run id, one planned fact-batch rollback)
are identical to the ones the single-process runner has always used.
"""

from __future__ import annotations

import types
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from capacity_recipes import ROLLBACK_MESSAGE
from capacity_transport import OfflineSecTransport, network_blocked

from equitytrace.config import Settings
from equitytrace.database import Database
from equitytrace.repositories import facts as facts_module
from equitytrace.repositories import filings as filings_module
from equitytrace.repositories import (
    ingestion,
)
from equitytrace.repositories import (
    issuers as issuers_module,
)
from equitytrace.repositories import (
    securities as securities_module,
)
from equitytrace.sec.client import SecClient


def frozen_datetime(clock: types.SimpleNamespace) -> type:
    """A datetime whose now() is the operation's frozen persistence time but which still passes
    isinstance checks."""

    class Meta(type):
        def __instancecheck__(cls, instance: object) -> bool:
            return isinstance(instance, datetime)

    class FrozenDatetime(datetime, metaclass=Meta):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return clock.at if tz is None else clock.at.astimezone(tz)

    return FrozenDatetime


@dataclass(frozen=True)
class IngestInputs:
    """Every byte string the offline transport will serve for one operation."""

    ticker: str
    cik: str
    ticker_map: bytes
    primary: bytes
    facts: bytes
    archives: dict[str, bytes]


def run_ingest(
    database_path: Path,
    scratch: Path,
    inputs: IngestInputs,
    identity: str,
    at: datetime,
    rollback_batch: int | None,
) -> dict:
    """Run one production ingest. Returns {"status": "success"} or
    {"status": "ingestion_error", "message": ...}; any other exception propagates."""
    clock = types.SimpleNamespace(at=at)
    transport = OfflineSecTransport()
    transport.register_ticker_map(inputs.ticker_map)
    transport.register_issuer(inputs.cik, inputs.primary, inputs.facts, inputs.archives)
    settings = Settings(
        _env_file=None,
        sec_email="capacity-qualification@example.invalid",
        enable_cache=False,
        cache_dir=scratch / "no-cache",
        max_requests_per_second=9.9,
    )
    count = 0
    original = facts_module._insert_fact_columns

    def inject(conn, columns):
        nonlocal count
        original(conn, columns)
        count += 1
        if rollback_batch is not None and count == rollback_batch:
            raise RuntimeError(ROLLBACK_MESSAGE)

    fake_datetime = frozen_datetime(clock)
    fake_uuid = types.SimpleNamespace(uuid4=lambda: types.SimpleNamespace(hex=identity))
    with ExitStack() as stack, network_blocked():
        for module in (
            ingestion,
            issuers_module,
            securities_module,
            filings_module,
            facts_module,
        ):
            stack.enter_context(patch.object(module, "datetime", fake_datetime))
        stack.enter_context(patch("equitytrace.models.datetime", fake_datetime))
        stack.enter_context(patch.object(ingestion, "uuid", fake_uuid))
        stack.enter_context(patch.object(facts_module, "_insert_fact_columns", inject))
        client = SecClient(settings, transport=transport)
        try:
            repository = ingestion.IngestionRepository(Database(database_path))
            repository.ingest_ticker(client, inputs.ticker)
        except ingestion.IngestionError as error:
            return {"status": "ingestion_error", "message": str(error)}
        finally:
            client.close()
    return {"status": "success"}


def run_reconcile(database_path: Path, identity: str) -> str:
    return ingestion.IngestionRepository(Database(database_path)).reconcile_run(identity)
