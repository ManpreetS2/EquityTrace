"""Which PRODUCTION code the capacity adapter may qualify (separate from evidence identity).

The adapter runs `IngestionRepository.ingest_ticker` from the checkout it is launched in.
A result is only meaningful for the production code that was reviewed and accepted, so the
run records and checks the Git tree ids of `src/equitytrace` plus the dependency files
against the accepted production code: the E2 repair (PR #42, `240d3c0f`) plus the batched
filings insert (`0d77ac3`), filings keyed by company and accession number (PR #98), small fixes
from `main` and the `duckdb<2` cap (PR #97), re-pinned with owner approval on 2026-12-21, then the
leftover-log index fix (#114) and worker peak memory (PR #118), re-pinned to `5d78355` with owner
approval on 2026-12-22 (EquityTrace #59), then the v1.0.1 fixes (PR #117), re-pinned to
`63368ae` with owner approval on 2026-12-26, then the v1.1.0 demo redesign (PR #127), re-pinned to
`b89316d` with owner approval on 2026-12-26, then the certifi security update, re-pinned to
`7b850a0` with owner approval on 2026-12-26. The accepted E4 result covers v1.0.0 (`5d78355`) only.
Harness-only commits on top do not change them.

Untracked files under the pinned paths (including ignored ones, except `__pycache__/*.pyc|.pyo`)
are importable production code that no tree id covers, so they fail the pin. Scope: this
checks the checkout's pinned paths only. It is no guarantee about externally installed
packages, `.pth` files, `PYTHONPATH` entries or anything else on the import path.
"""

from __future__ import annotations

import subprocess
from pathlib import Path, PurePosixPath

PRODUCTION_SHA = "7b850a07c762fe8591e03c55fcee7dae636c702f"
PINNED_TREES = {
    "src/equitytrace": "a9420345dd69cf17ee2903d2e751be0ebe089ce4",
    "uv.lock": "4708060931303ad685cb464ca87891310e11e6d9",
    "pyproject.toml": "9a618cb8137d1c1cfb89cc061eb397fc2f948432",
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


def _is_bytecode_cache(name: str) -> bool:
    """Only `<dir>/__pycache__/<file>.pyc|.pyo` is a cache artifact.

    Python never imports from that directory, so these cannot change behavior. Anything else
    is importable or unknown and must fail the pin: a `.py` or other file in any directory, a
    stray `.pyc` beside its source (a sourceless import), or a name that merely contains
    `__pycache__` or ends in `.pyc` elsewhere.
    """
    parts = PurePosixPath(name).parts
    return len(parts) >= 2 and parts[-2] == "__pycache__" and name.endswith((".pyc", ".pyo"))


def untracked_production_files(repository: Path) -> list[str] | None:
    """Untracked or ignored files under the pinned paths (not bytecode); None if unknown."""
    found: list[str] = []
    for extra in ((), ("--ignored",)):
        listing = _git(
            repository, "ls-files", "--others", "--exclude-standard", *extra, "--", *PINNED_TREES
        )
        if listing is None:
            return None
        found += listing.splitlines()
    return sorted({name for name in found if not _is_bytecode_cache(name)})


def production_identity(repository: Path) -> dict:
    """Observed identities of the production tree, and whether each equals the accepted pin."""
    observed = {path: _git(repository, "rev-parse", f"HEAD:{path}") for path in PINNED_TREES}
    status = _git(repository, "status", "--porcelain", "--untracked-files=no", "--", *PINNED_TREES)
    untracked = untracked_production_files(repository)
    return {
        "pinned_production_sha": PRODUCTION_SHA,
        "head": _git(repository, "rev-parse", "HEAD"),
        "pinned_object_ids": PINNED_TREES,
        "observed_object_ids": observed,
        "production_files_modified": None if status is None else bool(status),
        "untracked_production_files": untracked,
        "pin_matches": observed == PINNED_TREES and status == "" and untracked == [],
    }


def require_pin(repository: Path) -> dict:
    """Fail closed. Unknown (git unavailable) counts as a mismatch."""
    identity = production_identity(repository)
    if not identity["pin_matches"]:
        raise CodePinMismatch(
            "Production code is not the accepted production code "
            f"{PRODUCTION_SHA[:7]}: {identity['observed_object_ids']}"
        )
    return identity
