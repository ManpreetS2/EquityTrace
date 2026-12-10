"""Which PRODUCTION code the capacity adapter may qualify (separate from evidence identity).

The adapter runs `IngestionRepository.ingest_ticker` from the checkout it is launched in.
A result is only meaningful for the production code that was reviewed and accepted, so the
run records and checks the Git tree ids of `src/equitytrace` plus the dependency files
against the accepted E2 repair (PR #42). Harness-only commits on top do not change them.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

PRODUCTION_SHA = "240d3c0f8b4d04b9f1d667e73b16b15b445820ac"
PINNED_TREES = {
    "src/equitytrace": "6d43cdbd5bd21d872a84a1bc7a3de5bf5a41f876",
    "uv.lock": "436ef02aeccf86a68375085bf03aae5fad4bf86b",
    "pyproject.toml": "41beabe668ca6aee10870429e0f8d78cf2275cfd",
}


class CodePinMismatch(RuntimeError):
    """The production code under test is not the accepted repair."""


def _git(repository: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", "-C", str(repository), *args],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip()


def production_identity(repository: Path) -> dict:
    """Observed identities of the production tree, and whether each equals the accepted pin."""
    observed = {path: _git(repository, "rev-parse", f"HEAD:{path}") for path in PINNED_TREES}
    status = _git(repository, "status", "--porcelain", "--untracked-files=no", "--", *PINNED_TREES)
    return {
        "pinned_production_sha": PRODUCTION_SHA,
        "head": _git(repository, "rev-parse", "HEAD"),
        "pinned_object_ids": PINNED_TREES,
        "observed_object_ids": observed,
        "production_files_modified": None if status is None else bool(status),
        "pin_matches": observed == PINNED_TREES and status == "",
    }


def require_pin(repository: Path) -> dict:
    """Fail closed. Unknown (git unavailable) counts as a mismatch."""
    identity = production_identity(repository)
    if not identity["pin_matches"]:
        raise CodePinMismatch(
            "Production code is not the accepted E2 repair "
            f"{PRODUCTION_SHA[:7]}: {identity['observed_object_ids']}"
        )
    return identity
