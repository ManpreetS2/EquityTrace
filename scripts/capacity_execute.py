"""The `--execute-authorized` path for the frozen nine-case capacity matrix.

Nothing in this module runs by default and nothing here authorizes anything. Execution needs an
authorization FILE that someone other than this code wrote, and every field of it is checked
against what this process actually observes. A missing or stale file, a different commit,
different production code, different evidence, a different output directory, a guest that is not
the frozen 4-GiB swap-disabled one, or a path that already exists makes the run refuse BEFORE
anything is created.

Once started the run: uses one separate worker process per case (never the single-process
executor), blocks the network, retries nothing, terminates nothing, never overwrites, stops at
the first case that does not pass and says which cases were not run. Tests exercise this module
with tiny stand-in cases and an injected guest probe; the real private corpus is only read by the
CLI wiring.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from capacity_adapter import GATES, CaseRunner
from capacity_code_pin import PINNED_TREES, PRODUCTION_SHA, CodePinMismatch, require_pin
from capacity_evidence import (
    DESIGN_PIN,
    PACKAGE_ID,
    SNAPSHOT_FINAL_MANIFEST_SHA256,
    ensure_outside_repository,
    verify_evidence,
)
from capacity_reads import INDEX_FIRST_SCAN_MAX_COUNT
from capacity_split import WorkerExecutor
from capacity_transport import network_blocked
from qualify_sec_memory import process_memory
from sec_recovery_checks import write_json

SCHEMA = "equitytrace-capacity-authorization-v1"
GIB = 1024**3
GUEST_MEMORY_MIN = int(3.5 * GIB)  # a "4 GiB" guest reports somewhat less than 4 GiB
GUEST_MEMORY_MAX = 4 * GIB
MAX_AUTHORIZATION_WINDOW = timedelta(days=7)
FROZEN_CASE_IDS = [
    "corpus-AAPL",
    "corpus-BRK-B",
    "corpus-F",
    "corpus-JNJ",
    "corpus-MSFT",
    "corpus-NVDA",
    "corpus-XOM",
    "joint-boundary",
    "text-concentration",
]
AUTHORIZATION_STATEMENT = (
    "I authorize exactly one invocation of qualify_sec_capacity.py --execute-authorized "
    "for the nine frozen capacity cases, on the stated guest, against the stated commit and "
    "evidence, writing to the stated new directory. No retry is authorized, no process "
    "termination is authorized, and a failed or inconclusive case ends the run."
)
FORBIDDEN_ENVIRONMENT_PREFIXES = ("EQUITYTRACE_", "FILINGEDGE_")
FORBIDDEN_ENVIRONMENT_NAMES = ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONINSPECT")
HEX40 = re.compile(r"^[0-9a-f]{40}$")
PLACEHOLDER = re.compile(r"[<>]|OWNER|TODO|FILL", re.IGNORECASE)


class ExecutionRefused(RuntimeError):
    """A precondition failed. Nothing was created and nothing was run."""


# ----- guest -----
def read_guest_facts() -> dict:
    """What this machine actually is. Only Linux can prove swap is disabled."""
    facts = {
        "system": platform.system(),
        "machine": platform.machine(),
        "release": platform.release(),
        "python": platform.python_version(),
        "supported": False,
    }
    if sys.platform.startswith("linux"):
        try:
            meminfo = Path("/proc/meminfo").read_text().splitlines()
            values = {
                line.split(":")[0]: int(line.split(":")[1].split()[0]) * 1024
                for line in meminfo
                if line.split(":")[0] in ("MemTotal", "SwapTotal")
            }
            swaps = Path("/proc/swaps").read_text().splitlines()[1:]
            facts.update(
                memory_total_bytes=values["MemTotal"],
                swap_total_bytes=values["SwapTotal"],
                swap_devices=[line.split()[0] for line in swaps if line.strip()],
                supported=True,
            )
            limit = Path("/sys/fs/cgroup/memory.max")
            if limit.exists() and limit.read_text().strip().isdigit():
                facts["cgroup_memory_limit_bytes"] = int(limit.read_text().strip())
            machine_id_path = Path("/etc/machine-id")
            if machine_id_path.exists():
                raw_mid = machine_id_path.read_text().strip()
                if raw_mid:
                    facts["observed_identifier"] = raw_mid
            elif platform.node():
                facts["observed_identifier"] = platform.node()
        except (OSError, KeyError, ValueError, IndexError) as error:
            facts["unreadable"] = f"{type(error).__name__}: {error}"
    return facts


def evaluate_guest(facts: dict, declared: dict) -> list[str]:
    """Every way the observed guest fails the frozen contract or the authorization."""
    problems = []
    if not facts.get("supported"):
        return [
            "Guest platform cannot prove a 4-GiB swap-disabled guest "
            f"({facts.get('system')}/{facts.get('machine')}); only Linux is implemented"
            + (f" ({facts['unreadable']})" if facts.get("unreadable") else "")
        ]
    if facts.get("system") != declared.get("system"):
        problems.append(
            f"guest system {facts.get('system')!r} != authorized {declared.get('system')!r}"
        )
    if facts.get("machine") != declared.get("machine"):
        problems.append(
            f"guest arch {facts.get('machine')!r} != authorized {declared.get('machine')!r}"
        )
    memory = facts.get("memory_total_bytes")
    effective = (
        min(memory, facts.get("cgroup_memory_limit_bytes", memory))
        if isinstance(memory, int) and not isinstance(memory, bool)
        else None
    )
    decl_min = declared.get("memory_total_min_bytes")
    decl_max = declared.get("memory_total_max_bytes")
    if (
        not isinstance(effective, int)
        or isinstance(effective, bool)
        or not (GUEST_MEMORY_MIN <= effective <= GUEST_MEMORY_MAX)
    ):
        problems.append(f"guest memory {effective!r} is outside the frozen 4-GiB envelope")
    elif not (
        isinstance(decl_min, int)
        and not isinstance(decl_min, bool)
        and isinstance(decl_max, int)
        and not isinstance(decl_max, bool)
        and decl_min <= effective <= decl_max
    ):
        problems.append(f"guest memory {effective} is outside the authorized range")
    if (
        facts.get("observed_identifier")
        and declared.get("identifier") != facts["observed_identifier"]
    ):
        problems.append(
            f"guest identifier {facts['observed_identifier']!r} != authorized "
            f"{declared.get('identifier')!r}"
        )
    if facts.get("swap_total_bytes") != 0 or facts.get("swap_devices"):
        problems.append("swap is not disabled on the guest")
    return problems


# ----- authorization -----
def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and not PLACEHOLDER.search(value)


def validate_authorization(auth: object, *, head: str, output: Path, now: datetime) -> list[str]:
    """Check an authorization document against live facts. Returns every problem found."""
    if not isinstance(auth, dict):
        return ["authorization is not a JSON object"]
    required = {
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
    problems = []
    if set(auth) != required:
        problems.append(
            f"authorization keys differ: missing {sorted(required - set(auth))}, "
            f"unknown {sorted(set(auth) - required)}"
        )
        return problems
    if auth["schema"] != SCHEMA:
        problems.append("authorization schema is not the current one")
    if auth["statement"] != AUTHORIZATION_STATEMENT:
        problems.append("authorization statement is not the exact required statement")
    if not (isinstance(auth["harness_head"], str) and HEX40.match(auth["harness_head"])):
        problems.append("harness_head is not a full commit id")
    elif auth["harness_head"] != head:
        problems.append("authorization names a different commit than the one checked out")
    if auth["production_sha"] != PRODUCTION_SHA:
        problems.append("authorization names different production code than the pinned E2 repair")
    if auth["src_tree"] != PINNED_TREES["src/equitytrace"]:
        problems.append("authorization names a different src/equitytrace tree than the pin")
    expected_evidence = {
        "package_id": PACKAGE_ID,
        "snapshot_final_manifest_sha256": SNAPSHOT_FINAL_MANIFEST_SHA256,
        "design_pin": DESIGN_PIN,
    }
    if auth["evidence"] != expected_evidence:
        problems.append("authorization names different evidence than the pinned package")
    if not _text(auth["output_directory"]):
        problems.append("output_directory is empty or a placeholder")
    elif not Path(auth["output_directory"]).is_absolute():
        problems.append("output_directory is not an absolute path")
    elif Path(auth["output_directory"]).resolve() != output.resolve():
        problems.append("authorization names a different output directory")
    if auth["case_ids"] != FROZEN_CASE_IDS:
        problems.append("authorization does not list exactly the nine frozen cases in order")
    if not _text(auth["authorized_by"]):
        problems.append("authorized_by is empty or a placeholder")
    guest = auth["guest"]
    if not (
        isinstance(guest, dict)
        and set(guest)
        == {"system", "machine", "memory_total_min_bytes", "memory_total_max_bytes", "identifier"}
        and _text(guest["system"])
        and _text(guest["machine"])
        and _text(guest["identifier"])
        and all(
            isinstance(guest[key], int) and not isinstance(guest[key], bool)
            for key in ("memory_total_min_bytes", "memory_total_max_bytes")
        )
        and GUEST_MEMORY_MIN <= guest["memory_total_min_bytes"] <= guest["memory_total_max_bytes"]
        and guest["memory_total_max_bytes"] <= GUEST_MEMORY_MAX
    ):
        problems.append(
            "guest declaration is incomplete, a placeholder, or outside the 4-GiB envelope"
        )
    try:
        issued = datetime.fromisoformat(auth["authorized_at"])
        expires = datetime.fromisoformat(auth["expires_at"])
        if issued.tzinfo is None or expires.tzinfo is None:
            raise ValueError("naive timestamp")
        if issued > now or expires <= now:
            problems.append("authorization is not currently valid (future-dated or expired)")
        if expires - issued > MAX_AUTHORIZATION_WINDOW:
            problems.append("authorization window is longer than seven days")
    except (TypeError, ValueError):
        problems.append("authorized_at/expires_at are not timezone-aware ISO timestamps")
    return problems


def environment_problems(environ: dict[str, str]) -> list[str]:
    bad = sorted(
        name
        for name in environ
        if name.upper().startswith(FORBIDDEN_ENVIRONMENT_PREFIXES)
        or name.upper() in FORBIDDEN_ENVIRONMENT_NAMES
    )
    return [f"environment variable {name} is set; unset it" for name in bad]


def git_state(repository: Path) -> dict:
    from capacity_code_pin import _git

    head = _git(repository, "rev-parse", "HEAD")
    status = _git(repository, "status", "--porcelain", "--untracked-files=all")
    return {"head": head, "dirty": None if status is None else bool(status)}


# ----- preflight and run -----
def preflight(
    *,
    repository: Path,
    review: Path,
    snapshot: Path,
    output: Path,
    authorization_path: Path,
    guest_probe: Callable[[], dict],
    environ: dict[str, str],
    now: datetime,
) -> dict:
    """Everything that must hold before anything is created. Raises ExecutionRefused."""
    problems: list[str] = []
    try:
        output = ensure_outside_repository(output, repository)
    except Exception as error:
        raise ExecutionRefused(str(error)) from error
    if output.exists():
        raise ExecutionRefused(f"Output path already exists and will not be overwritten: {output}")
    problems += environment_problems(environ)
    try:
        auth = json.loads(authorization_path.read_text())
    except (OSError, ValueError) as error:
        raise ExecutionRefused(f"Authorization file unreadable: {error}") from error
    state = git_state(repository)
    if state["head"] is None or state["dirty"] is not False:
        problems.append("checkout is not a clean Git tree (or Git is unavailable)")
    try:
        production = require_pin(repository)
    except CodePinMismatch as error:
        production = None
        problems.append(str(error))
    problems += validate_authorization(auth, head=state["head"] or "", output=output, now=now)
    guest = guest_probe()
    if isinstance(auth, dict) and isinstance(auth.get("guest"), dict):
        problems += evaluate_guest(guest, auth["guest"])
    else:
        problems.append("guest cannot be evaluated without a valid guest declaration")
    try:
        evidence = verify_evidence(review, snapshot, repository)
    except Exception as error:
        evidence = None
        problems.append(f"evidence verification failed: {error}")
    if problems:
        raise ExecutionRefused("; ".join(problems))
    return {
        "output": output,
        "git": state,
        "production": production,
        "evidence": evidence,
        "guest": guest,
        "authorization": auth,
    }


def file_inventory(root: Path) -> dict[str, str]:
    inventory = {}
    sums_path = root / "SHA256SUMS"
    for path in sorted(root.rglob("*")):
        if path.is_file() and path != sums_path:
            digest = hashlib.sha256()
            with path.open("rb") as handle:
                for block in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(block)
            inventory[str(path.relative_to(root))] = digest.hexdigest()
    return inventory


def run_authorized(
    *,
    repository: Path,
    review: Path,
    snapshot: Path,
    output: Path,
    authorization_path: Path,
    cases_factory: Callable[[], list],
    guest_probe: Callable[[], dict] = read_guest_facts,
    environ: dict[str, str] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    diagnostic_index: bool = True,
    executor_factory: Callable[..., object] | None = None,
) -> dict:
    checked = preflight(
        repository=repository,
        review=review,
        snapshot=snapshot,
        output=output,
        authorization_path=authorization_path,
        guest_probe=guest_probe,
        environ=dict(os.environ if environ is None else environ),
        now=now(),
    )
    output = checked["output"]
    specs = cases_factory()
    if [spec.case_id for spec in specs] != FROZEN_CASE_IDS:
        raise ExecutionRefused("The case list is not exactly the nine frozen cases in order")
    factory = executor_factory or (
        lambda directory: WorkerExecutor(
            directory,
            operation_timeout=GATES["operation_seconds"],
            expected_source_root=repository / "src",
        )
    )
    planned_runs: list[tuple[object, Path, object]] = []
    for spec in specs:
        directory = output / spec.case_id
        executor = factory(directory)
        if getattr(executor, "independent_measurement", False) is not True:
            raise ExecutionRefused(
                f"Executor for {spec.case_id} does not provide independent worker "
                "memory measurement"
            )
        planned_runs.append((spec, directory, executor))
    output.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(authorization_path, output / "authorization.json")
    write_json(
        output / "execution.json",
        {
            "started_at": now().isoformat(),
            "git": checked["git"],
            "production": checked["production"],
            "evidence": checked["evidence"],
            "guest": checked["guest"],
            "identifier_verification": (
                "observed" if checked["guest"].get("observed_identifier") else "owner_attested"
            ),
            "gates": GATES,
            "executor": "separate worker process per case",
            "network": "blocked in controller and worker",
            "retries": 0,
            "process_termination_executed": False,
            "index_first_read": {
                "index_scan_max_count": INDEX_FIRST_SCAN_MAX_COUNT if diagnostic_index else None,
                "scope": "profiled verification read connection only; production unchanged",
            },
            "controller_memory_at_start": process_memory(),
        },
    )
    results: dict[str, dict] = {}
    stopped_after = None
    with network_blocked():
        for spec, directory, executor in planned_runs:
            started = time.perf_counter()
            runner = CaseRunner(
                spec,
                directory,
                diagnostic_index=diagnostic_index,
                executor=executor,
            )
            results[spec.case_id] = runner.run(started=started)
            if results[spec.case_id]["status"] != "passed":
                stopped_after = spec.case_id
                break
    not_run = [case for case in FROZEN_CASE_IDS if case not in results]
    guest_after = guest_probe()
    # The guest must still meet the frozen contract (e.g. swap still off) when the run ends.
    guest_after_problems = evaluate_guest(guest_after, checked["authorization"]["guest"])
    passed = not (not_run or stopped_after or guest_after_problems)
    summary = {
        "status": "passed" if passed else "stopped",
        "cases": {
            case: {"status": r["status"], "failure": r["failure"]} for case, r in results.items()
        },
        "stopped_after": stopped_after,
        "not_run": not_run,
        "guest_after": guest_after,
        "guest_after_problems": guest_after_problems,
        "process_termination_executed": False,
        "retries": 0,
    }
    write_json(output / "matrix-result.json", summary)
    inventory = file_inventory(output)
    (output / "SHA256SUMS").write_text(
        "".join(f"{digest}  {name}\n" for name, digest in inventory.items())
    )
    return summary
