"""The E4 owner package must describe exactly what `capacity_execute` enforces."""

from __future__ import annotations

import importlib
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "docs/verification/v1-e4-authorization-package.md"


@pytest.fixture
def execute(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("capacity_execute")


def template() -> dict:
    block = re.search(r"```json\n(.*?)```", PACKAGE.read_text(), re.S)
    assert block is not None
    return json.loads(block.group(1))


def test_template_matches_enforced_contract(execute):
    doc = template()
    assert set(doc) == {
        "schema",
        "statement",
        "harness_head",
        "production_sha",
        "src_tree",
        "evidence",
        "output_directory",
        "guest",
        "case_ids",
        "authorized_by",
        "authorized_at",
        "expires_at",
    }
    assert doc["schema"] == execute.SCHEMA
    assert doc["statement"] == execute.AUTHORIZATION_STATEMENT
    assert doc["production_sha"] == execute.PRODUCTION_SHA
    assert doc["src_tree"] == execute.PINNED_TREES["src/equitytrace"]
    assert doc["evidence"] == {
        "package_id": execute.PACKAGE_ID,
        "snapshot_final_manifest_sha256": execute.SNAPSHOT_FINAL_MANIFEST_SHA256,
        "design_pin": execute.DESIGN_PIN,
    }
    assert doc["case_ids"] == execute.FROZEN_CASE_IDS
    assert doc["guest"]["memory_total_min_bytes"] == execute.GUEST_MEMORY_MIN
    assert doc["guest"]["memory_total_max_bytes"] == execute.GUEST_MEMORY_MAX


def test_unfilled_template_is_refused(execute, tmp_path):
    """Placeholders left in the template can never pass validation."""
    from datetime import UTC, datetime

    problems = execute.validate_authorization(
        template(), head="a" * 40, output=tmp_path / "out", now=datetime.now(UTC)
    )
    joined = "; ".join(problems)
    assert "harness_head" in joined
    assert "authorized_by" in joined
    assert "timezone-aware" in joined
