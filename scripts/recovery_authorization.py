"""External owner authorization for `qualify_sec_recovery.py --execute-authorized` (E5).

E5 deliberately kills synthetic qualification workers with `process.kill()`. Nothing in this
module authorizes that. It only checks an authorization FILE that someone other than this code
wrote, field by field, against what this process actually observes, using the same fail-closed
discipline as the E4 capacity gate (`capacity_execute.py`):

* the exact schema and the exact owner statement below;
* `harness_head` equal to the checked-out commit, on a clean Git tree;
* `harness_sha256` equal to the SHA-256 of the harness file that is about to run;
* `production_sha` / `src_tree` equal to the accepted E2 repair, and the live production pin
  (`capacity_code_pin.require_pin`) satisfied;
* exactly the six frozen recovery cases, in order;
* a non-placeholder `authorized_by`;
* timezone-aware `authorized_at` <= now < `expires_at`, a window of at most seven days;
* an `output_directory` that resolves to the requested `--output`, lies strictly outside the
  checkout and does not exist yet;
* no ambient `EQUITYTRACE_*` / `FILINGEDGE_*` / `PYTHONPATH`-style variables (the workers
  inherit this environment);
* not native Windows (`process.pid` would be the venv launcher, not the worker).

Every problem is collected and the run is refused BEFORE the output directory is created or any
worker is spawned. Only `preflight` creates the `RecoveryAuthorization` that
`qualify_sec_recovery.run(..., execute_authorized=True)` demands.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from capacity_code_pin import PINNED_TREES, PRODUCTION_SHA, CodePinMismatch, _git, require_pin
from capacity_evidence import ensure_outside_repository

SCHEMA = "equitytrace-recovery-authorization-v1"
MAX_AUTHORIZATION_WINDOW = timedelta(days=7)
PHASES = ("before_commit", "pre_or_during_commit", "after_ack")
OPEN_SEQUENCES = ("direct_index_first", "recovery_close_index_first")
FROZEN_CASES = [f"{phase}-{sequence}" for phase in PHASES for sequence in OPEN_SEQUENCES]
AUTHORIZATION_STATEMENT = (
    "I authorize exactly one invocation of qualify_sec_recovery.py --execute-authorized "
    "for the six frozen recovery cases, against the stated commit and harness, writing to the "
    "stated new directory. This authorizes deliberate process.kill() termination of the "
    "synthetic qualification worker in each case and of nothing else. No retry is authorized, "
    "and an acknowledgement race or missing phase coverage is INCONCLUSIVE, never a pass."
)
REQUIRED_KEYS = frozenset(
    {
        "schema",
        "statement",
        "harness_head",
        "harness_sha256",
        "production_sha",
        "src_tree",
        "cases",
        "output_directory",
        "authorized_by",
        "authorized_at",
        "expires_at",
    }
)
FORBIDDEN_ENVIRONMENT_PREFIXES = ("EQUITYTRACE_", "FILINGEDGE_")
FORBIDDEN_ENVIRONMENT_NAMES = ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONINSPECT")
HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
PLACEHOLDER = re.compile(r"[<>]|OWNER|TODO|FILL", re.IGNORECASE)


class AuthorizationRefused(RuntimeError):
    """A precondition failed. Nothing was created and no worker was started or terminated."""


@dataclass(frozen=True)
class RecoveryAuthorization:
    """Proof that `preflight` accepted an authorization for exactly this output directory."""

    output: Path
    document: Mapping[str, object]
    document_sha256: str
    git: Mapping[str, object]
    production: Mapping[str, object]
    checked_at: str
    raw: bytes = field(default=b"", repr=False)  # the owner's file exactly as hashed
    _token: object = field(default=None, repr=False, compare=False)


_PREFLIGHT_TOKEN = object()


def is_valid_token(value: object) -> bool:
    return isinstance(value, RecoveryAuthorization) and value._token is _PREFLIGHT_TOKEN


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and not PLACEHOLDER.search(value)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_authorization(
    auth: object, *, head: str, harness_sha256: str, output: Path, now: datetime
) -> list[str]:
    """Check an authorization document against live facts. Returns every problem found."""
    if not isinstance(auth, dict):
        return ["authorization is not a JSON object"]
    if set(auth) != REQUIRED_KEYS:
        return [
            f"authorization keys differ: missing {sorted(REQUIRED_KEYS - set(auth))}, "
            f"unknown {sorted(set(auth) - REQUIRED_KEYS)}"
        ]
    problems = []
    if auth["schema"] != SCHEMA:
        problems.append(f"authorization schema is not {SCHEMA}")
    if auth["statement"] != AUTHORIZATION_STATEMENT:
        problems.append("authorization statement is not the exact required statement")
    if not (isinstance(auth["harness_head"], str) and HEX40.match(auth["harness_head"])):
        problems.append("harness_head is not a full lowercase commit id")
    elif auth["harness_head"] != head:
        problems.append("authorization names a different commit than the one checked out")
    if not (isinstance(auth["harness_sha256"], str) and HEX64.match(auth["harness_sha256"])):
        problems.append("harness_sha256 is not a lowercase SHA-256")
    elif auth["harness_sha256"] != harness_sha256:
        problems.append("authorization names a different harness than the file about to run")
    if auth["production_sha"] != PRODUCTION_SHA:
        problems.append("authorization names different production code than the pinned E2 repair")
    if auth["src_tree"] != PINNED_TREES["src/equitytrace"]:
        problems.append("authorization names a different src/equitytrace tree than the pin")
    if auth["cases"] != FROZEN_CASES:
        problems.append("authorization does not list exactly the six frozen cases in order")
    if not _text(auth["output_directory"]):
        problems.append("output_directory is empty or a placeholder")
    elif not Path(auth["output_directory"]).is_absolute():
        problems.append("output_directory is not an absolute path")
    elif Path(auth["output_directory"]).resolve() != output.resolve():
        problems.append("authorization names a different output directory")
    if not _text(auth["authorized_by"]):
        problems.append("authorized_by is empty or a placeholder")
    try:
        if not (isinstance(auth["authorized_at"], str) and isinstance(auth["expires_at"], str)):
            raise TypeError("timestamps must be strings")
        issued = datetime.fromisoformat(auth["authorized_at"])
        expires = datetime.fromisoformat(auth["expires_at"])
        if issued.tzinfo is None or expires.tzinfo is None:
            raise ValueError("naive timestamp")
        if issued > now or expires <= now:
            problems.append("authorization is not currently valid (future-dated or expired)")
        if expires <= issued:
            problems.append("expires_at is not after authorized_at")
        elif expires - issued > MAX_AUTHORIZATION_WINDOW:
            problems.append("authorization window is longer than seven days")
    except (TypeError, ValueError):
        problems.append("authorized_at/expires_at are not timezone-aware ISO timestamps")
    return problems


def environment_problems(environ: Mapping[str, str]) -> list[str]:
    bad = sorted(
        name
        for name in environ
        if name.upper().startswith(FORBIDDEN_ENVIRONMENT_PREFIXES)
        or name.upper() in FORBIDDEN_ENVIRONMENT_NAMES
    )
    return [f"environment variable {name} is set; unset it" for name in bad]


def git_state(repository: Path) -> dict:
    head = _git(repository, "rev-parse", "HEAD")
    status = _git(repository, "status", "--porcelain", "--untracked-files=all")
    return {
        "head": head,
        "dirty": None if status is None else bool(status),
        "dirty_paths": None if status is None else status.splitlines()[:50],
    }


def preflight(
    *,
    repository: Path,
    harness: Path,
    output: Path | None,
    authorization_path: Path | None,
    environ: Mapping[str, str] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    observe_git: Callable[[Path], dict] = git_state,
    check_pin: Callable[[Path], dict] = require_pin,
    os_name: str = os.name,
) -> RecoveryAuthorization:
    """Everything that must hold before anything is created. Raises AuthorizationRefused."""
    if authorization_path is None:
        raise AuthorizationRefused(
            "--execute-authorized requires --authorization FILE (an external owner-signed "
            f"{SCHEMA} document); nothing was created"
        )
    if output is None:
        raise AuthorizationRefused("--execute-authorized requires --output NEW_DIRECTORY")
    if os_name == "nt":
        raise AuthorizationRefused(
            "native Windows is not supported: the venv launcher starts the worker as a child, so "
            "process.kill() would not hit the pid in ready.json; run under Linux. "
            "Nothing was created"
        )
    try:
        output = ensure_outside_repository(output, repository)
    except Exception as error:
        raise AuthorizationRefused(str(error)) from error
    if output.exists() or output.is_symlink():
        raise AuthorizationRefused(
            f"Output path already exists and will not be overwritten: {output}"
        )
    try:
        authorization_path = authorization_path.resolve(strict=True)
        if authorization_path == output or output in authorization_path.parents:
            raise AuthorizationRefused("authorization file lies inside the output directory")
        raw = authorization_path.read_bytes()
        auth = json.loads(raw)
    except AuthorizationRefused:
        raise
    except (OSError, ValueError) as error:
        raise AuthorizationRefused(f"Authorization file unreadable: {error}") from error
    problems: list[str] = list(
        environment_problems(dict(os.environ if environ is None else environ))
    )
    state = observe_git(repository)
    if not state.get("head") or state.get("dirty") is not False:
        problems.append("checkout is not a clean Git tree (or Git is unavailable)")
    production: dict = {}
    try:
        production = check_pin(repository)
    except CodePinMismatch as error:
        problems.append(str(error))
    checked_at = now()
    problems += validate_authorization(
        auth,
        head=str(state.get("head") or ""),
        harness_sha256=sha256_file(harness),
        output=output,
        now=checked_at,
    )
    if problems:
        raise AuthorizationRefused("; ".join(problems))
    return RecoveryAuthorization(
        output=output,
        document=auth,
        document_sha256=hashlib.sha256(raw).hexdigest(),
        git=state,
        production=production,
        checked_at=checked_at.isoformat(),
        raw=raw,
        _token=_PREFLIGHT_TOKEN,
    )
