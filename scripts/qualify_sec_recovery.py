"""Finite disposable recovery qualification; termination requires separate authorization.

Plan and self-check never terminate a process. `--execute-authorized` (which kills synthetic
qualification workers) additionally requires `--authorization FILE`, an external owner-signed
`equitytrace-recovery-authorization-v1` document checked by `recovery_authorization.preflight`
before the output directory is created or any worker is spawned; any problem exits 2.
The pending-COMMIT arm is explicitly ambiguous; no native-COMMIT timing claim or automatic retry
loop.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import duckdb
from recovery_authorization import (
    AUTHORIZATION_STATEMENT,
    FROZEN_CASES,
    MAX_AUTHORIZATION_WINDOW,
    OPEN_SEQUENCES,
    PHASES,
    SCHEMA,
    AuthorizationRefused,
    is_valid_token,
    preflight,
)
from sec_recovery_checks import (
    OTHER,
    TARGET,
    RecoveryMismatch,
    digest_query,
    probe_specs,
    publish,
    state,
    verify_first_reads,
    write_json,
)

from equitytrace.database import Database
from equitytrace.repositories.ingestion import IngestionRepository

LEASE_SECONDS = 90
# Kill-arm poll for `commit_call_pending`: every millisecond of detection delay is taken from the
# window in which the worker has not yet written `commit_ack`.
COMMIT_PENDING_POLL_SECONDS = 0.001
SCRIPT = Path(__file__).resolve()
REPOSITORY = SCRIPT.parents[1]


def plan():
    return {
        "termination_authorized": False,
        "requires_external_authorization": True,
        "executed": False,
        "cases": 6,
        "phases": PHASES,
        "open_sequences": OPEN_SEQUENCES,
        "facts_per_target": 2501,
        "facts_per_unrelated_issuer": 17,
        "first_data_query": "profiled SELECT * FROM financial_facts WHERE cik = ?",
        "planner_note": "index_scan_max_count=1000000 for diagnostic indexed reads only",
        "phase_limit": "Call-adjacent ambiguity includes post-return before durable ACK marker",
        "ack_race": "new must survive, but ambiguous-arm coverage remains INCONCLUSIVE",
        "checks": [
            "all five tables/all columns",
            "indexed/unfiltered-scan agreement",
            "run ID/status/counts",
            "PIT",
            "cross-issuer",
            "reconciliation",
            "retries",
        ],
        "product_review": "guarded reconciliation implemented; crash qualification remains pending",
        "authorization": {
            "flag": "--execute-authorized --output NEW_DIR --authorization FILE",
            "schema": SCHEMA,
            "statement": AUTHORIZATION_STATEMENT,
            "cases": FROZEN_CASES,
            "harness_sha256": hashlib.sha256(SCRIPT.read_bytes()).hexdigest(),
            "max_window_days": MAX_AUTHORIZATION_WINDOW.days,
            "refusal_exit_code": 2,
        },
    }


def event(directory, name, run_id):
    case = json.loads((directory / "case.json").read_text())
    previous = [
        json.loads(path.read_text())["ordinal"]
        for path in (
            directory / f"{label}.json" for label in ("ready", "commit_call_pending", "commit_ack")
        )
        if path.exists()
    ]
    write_json(
        directory / f"{name}.json",
        {
            "name": name,
            "run_id": run_id,
            "case_id": case["case_id"],
            "pid": os.getpid(),
            "monotonic_ns": time.monotonic_ns(),
            "ordinal": max(previous, default=-1) + 1,
        },
    )


def await_file(path, process=None, timeout=LEASE_SECONDS, poll=0.01):
    until = time.monotonic() + timeout
    while not path.exists():
        if process is not None and process.poll() is not None:
            raise RuntimeError(f"Worker exited before {path.name}: {process.returncode}")
        if time.monotonic() >= until:
            raise TimeoutError(f"No marker {path}; no timeout kill is issued")
        time.sleep(poll)


def hold(directory):
    until = time.monotonic() + LEASE_SECONDS
    while not (directory / "continue").exists():
        if (directory / "abort").exists() or time.monotonic() >= until:
            raise RuntimeError("Cooperative boundary abort/lease expired")
        time.sleep(0.01)


def prepare_case(directory, phase, sequence, count=2501):
    if phase not in PHASES or sequence not in OPEN_SEQUENCES:
        raise ValueError("Unknown qualification phase/open sequence")
    directory.mkdir(parents=True, exist_ok=False)
    write_json(
        directory / "case.json",
        {
            "case_id": uuid.uuid4().hex,
            "phase": phase,
            "sequence": sequence,
            "count": count,
            "database": "synthetic.duckdb",
            "fixture": "offline SEC synthetic",
        },
    )
    db = Database(directory / "synthetic.duckdb")
    db.initialize()
    publish(db, 17, 1, cik=OTHER)
    publish(db, count, 1)


def worker(directory):
    case = json.loads((directory / "case.json").read_text())
    db = Database(directory / case["database"])
    run_id = None

    def started(value):
        nonlocal run_id
        run_id = value

    def boundary(conn):
        with db.session() as old_conn:
            ids = [
                old_conn.execute(
                    "SELECT fact_id FROM financial_facts WHERE cik=? ORDER BY fact_id LIMIT 1",
                    [TARGET],
                ).fetchone()[0],
                conn.execute(
                    "SELECT fact_id FROM financial_facts WHERE cik=? ORDER BY fact_id LIMIT 1",
                    [TARGET],
                ).fetchone()[0],
            ]
            specs = probe_specs(run_id, ids)
            old, new = state(old_conn, specs), state(conn, specs)
        for name in specs:
            if name.startswith("other_") and old["probes"][name] != new["probes"][name]:
                raise RecoveryMismatch("Candidate mutated unrelated issuer")
        status = conn.execute(
            "SELECT status, issuer_count, security_count, filing_count, fact_count "
            "FROM ingestion_runs WHERE run_id=?",
            [run_id],
        ).fetchone()
        expected = ("success", 1, 3, (case["count"] + 199) // 200, case["count"])
        if status != expected:
            raise RecoveryMismatch(f"Candidate run/count mismatch: {status}")
        write_json(
            directory / "expected.json",
            {
                "case_id": case["case_id"],
                "run_id": run_id,
                "fact_ids": ids,
                "old": old,
                "new": new,
            },
        )
        if case["phase"] in ("before_commit", "pre_or_during_commit"):
            event(directory, "ready", run_id)
            hold(directory)
        event(directory, "commit_call_pending", run_id)
        conn.execute("COMMIT")
        event(directory, "commit_ack", run_id)  # Strictly after returned COMMIT.
        if case["phase"] == "after_ack":
            event(directory, "ready", run_id)
            hold(directory)

    publish(db, case["count"], 2, boundary=boundary, started=started)


def classify_phase(directory):
    case = json.loads((directory / "case.json").read_text())
    manifest = json.loads((directory / "expected.json").read_text())
    if manifest.get("case_id") != case["case_id"]:
        raise RecoveryMismatch("Oracle belongs to another case")
    events = {}
    for name in ("ready", "commit_call_pending", "commit_ack"):
        path = directory / f"{name}.json"
        if path.exists():
            item = json.loads(path.read_text())
            if (
                item["case_id"] != case["case_id"]
                or item["run_id"] != manifest["run_id"]
                or item.get("name") != name
                or not isinstance(item.get("ordinal"), int)
                or item["ordinal"] < 0
            ):
                raise RecoveryMismatch("Stale/unrelated synchronization marker")
            events[name] = item
    if "ready" not in events or len({x["pid"] for x in events.values()}) != 1:
        raise RecoveryMismatch("No single synchronized ready worker")
    if len({x["ordinal"] for x in events.values()}) != len(events):
        raise RecoveryMismatch("Synchronization ordinals are not distinct")
    if "commit_ack" in events and (
        "commit_call_pending" not in events
        or events["commit_ack"]["ordinal"] <= events["commit_call_pending"]["ordinal"]
    ):
        raise RecoveryMismatch("Acknowledgement ordering invalid")
    if case["phase"] == "before_commit":
        if "commit_call_pending" in events:
            raise RecoveryMismatch("Pre-COMMIT case advanced beyond held boundary")
        return "proven_before_commit", ["old"], True
    if case["phase"] == "after_ack":
        if "commit_ack" not in events:
            raise RecoveryMismatch("Post-ack case lacks returned-COMMIT evidence")
        if events["ready"]["ordinal"] <= events["commit_ack"]["ordinal"]:
            raise RecoveryMismatch("Post-ack ready preceded acknowledgement")
        return "proven_after_ack", ["new"], True
    if "commit_call_pending" not in events:
        raise RecoveryMismatch("Ambiguous arm never reached pending COMMIT call")
    if "commit_ack" in events:
        return "acknowledged_commit_race", ["new"], False
    return "ambiguous_commit_boundary_unacknowledged", ["old", "new"], True


def domain_state(conn):
    result = {}
    for table, key in (
        ("issuers", "cik"),
        ("securities", "ticker,cik"),
        ("filings", "accession_number, cik"),
        ("financial_facts", "fact_id"),
    ):
        columns = [
            r[1]
            for r in conn.execute(f"PRAGMA table_info('{table}')").fetchall()
            if r[1] not in ("created_at", "updated_at")
        ]
        result[table] = digest_query(
            conn, f"SELECT {','.join(columns)} FROM {table} ORDER BY {key}"
        )
    return result


def retry_case(directory):
    verdict = json.loads((directory / "verified.json").read_text())
    if verdict["status"] != "passed":
        raise RecoveryMismatch("Retries require complete verified recovery")
    case = json.loads((directory / "case.json").read_text())
    original = json.loads((directory / "expected.json").read_text())
    db = Database(directory / "synthetic.duckdb")
    with db.session() as conn:
        before = domain_state(conn)
    expected_status = "success" if verdict["recovered"] == "new" else "failed"
    if IngestionRepository(db).reconcile_run(original["run_id"]) != expected_status:
        raise RecoveryMismatch("Reconciliation changed committed-run meaning")
    version = 2 if verdict["recovered"] == "new" else 1
    for label, next_version in (("identical", version), ("changed", version + 1)):
        ids = []
        publish(db, case["count"], next_version, started=ids.append)
        with db.session() as conn:
            after = domain_state(conn)
            if (after == before) != (label == "identical"):
                raise RecoveryMismatch("Retry content does not match intended replacement")
            specs = probe_specs(ids[0], original["fact_ids"])
            current = state(conn, specs)
            for name, value in original[verdict["recovered"]]["probes"].items():
                if name.startswith("other_") and current["probes"][name] != value:
                    raise RecoveryMismatch("Retry mutated unrelated issuer")
            run = conn.execute(
                "SELECT status, fact_count FROM ingestion_runs WHERE run_id=?", ids
            ).fetchone()
            if run != ("success", case["count"]):
                raise RecoveryMismatch("Retry success/count mismatch")
            candidate = conn.execute(
                "SELECT status FROM ingestion_runs WHERE run_id=?", [original["run_id"]]
            ).fetchone()[0]
            if candidate != expected_status:
                raise RecoveryMismatch("Committed candidate run was demoted")
        expected = {"run_id": ids[0], "fact_ids": original["fact_ids"], "old": {}, "new": current}
        if verify_first_reads(directory, expected, label=label) != "new":
            raise RecoveryMismatch("Retry indexed/full state mismatch")
        before = after
    write_json(directory / "retries.json", {"status": "passed", "rounds": ["identical", "changed"]})


def verify_case(directory, normal_exit=False):
    manifest = json.loads((directory / "expected.json").read_text())
    if normal_exit:
        classification, allowed, covered = "normal_exit_control", ["new"], False
    else:
        receipt = json.loads((directory / "termination.json").read_text())
        ready = json.loads((directory / "ready.json").read_text())
        if (
            receipt["method"] != "process.kill"
            or receipt["exit_code"] == 0
            or receipt["pid"] != ready["pid"]
            or receipt["case_id"] != manifest["case_id"]
            or receipt["run_id"] != manifest["run_id"]
        ):
            raise RecoveryMismatch("Missing or inconsistent actual termination receipt")
        classification, allowed, covered = classify_phase(directory)
    recovered = verify_first_reads(directory, manifest)
    if recovered not in allowed:
        raise RecoveryMismatch(f"{classification} recovered disallowed {recovered} state")
    write_json(
        directory / "verified.json",
        {
            "status": "passed",
            "recovered": recovered,
            "classification": classification,
            "phase_coverage": covered,
            "run_id": manifest["run_id"],
            "termination_executed": not normal_exit,
        },
    )


def child(directory, mode):
    with (directory / f"{mode}.log").open("xb") as log:
        return subprocess.Popen(
            [sys.executable, str(SCRIPT), f"--{mode}", "--output", str(directory)],
            stdout=log,
            stderr=subprocess.STDOUT,
        )


def checked_wait(process, timeout=120):
    # Timeout raises and stops the matrix; Popen.wait never kills a child.
    code = process.wait(timeout=timeout)
    if code:
        raise RuntimeError(f"Qualification child {process.pid} exited {code}")


def source_hashes():
    root = SCRIPT.parents[1]
    paths = (
        "scripts/qualify_sec_recovery.py",
        "scripts/sec_recovery_checks.py",
        "scripts/sec_ingestion_synthetic.py",
        "pyproject.toml",
        "uv.lock",
        *(p.relative_to(root).as_posix() for p in sorted((root / "src/equitytrace").rglob("*.py"))),
    )
    return {path: hashlib.sha256((root / path).read_bytes()).hexdigest() for path in paths}


def git_provenance():
    """Record the checked-out commit and whether the tree is dirty; never fails the run."""
    root = SCRIPT.parents[1]

    def git(*args):
        try:
            done = subprocess.run(
                ["git", "-C", str(root), *args],
                capture_output=True,
                text=True,
                timeout=30,
                check=True,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout.strip()

    head = git("rev-parse", "HEAD")
    status = git("status", "--porcelain", "--untracked-files=all")
    return {
        "head": head,
        "src_tree": git("rev-parse", "HEAD:src/equitytrace"),
        "dirty": None if status is None else bool(status),
        "dirty_paths": None if status is None else status.splitlines()[:50],
    }


def run(root, *, execute_authorized=False, self_check=False, authorization=None):
    if execute_authorized:
        # Fail closed before anything is created: only preflight() mints this token, and it is
        # bound to exactly one resolved output directory.
        if not is_valid_token(authorization):
            raise AuthorizationRefused("Termination requires a preflight-checked authorization")
        if authorization.output != Path(root).resolve():
            raise AuthorizationRefused("Authorization was checked for a different output path")
    elif authorization is not None:
        raise ValueError("An authorization applies only to an authorized termination run")
    existed = root.exists()
    try:
        _run_matrix(
            root,
            execute_authorized=execute_authorized,
            self_check=self_check,
            authorization=authorization,
        )
    except BaseException as exc:
        # Never alter a previously existing directory when refusing its reuse.
        if not existed and root.exists():
            try:
                write_json(root / "failure.json", {"type": type(exc).__name__, "error": str(exc)})
            except Exception as evidence_error:
                exc.add_note(f"Failure evidence could not be written: {evidence_error}")
        raise


def _run_matrix(root, *, execute_authorized=False, self_check=False, authorization=None):
    if execute_authorized == self_check:
        raise ValueError("Choose exactly one authorized run or normal self-check")
    if execute_authorized:
        # Defense in depth: re-check the token and its output binding here as well as in run().
        if not is_valid_token(authorization):
            raise AuthorizationRefused("Termination requires a preflight-checked authorization")
        if authorization.output != Path(root).resolve():
            raise AuthorizationRefused("Authorization was checked for a different output path")
    root.mkdir(parents=True, exist_ok=False)
    if execute_authorized:
        # The owner's bytes, so this copy matches document_sha256 in environment.json.
        (root / "authorization.json").write_bytes(authorization.raw)
    write_json(
        root / "environment.json",
        {
            "python": sys.version,
            "platform": platform.platform(),
            "duckdb": duckdb.__version__,
            "harness_sha256": hashlib.sha256(SCRIPT.read_bytes()).hexdigest(),
            "source_sha256": source_hashes(),
            "git": git_provenance(),
            "termination_authorized": execute_authorized,
            "authorization": None
            if authorization is None
            else {
                "schema": SCHEMA,
                "document_sha256": authorization.document_sha256,
                "checked_at": authorization.checked_at,
                "git": dict(authorization.git),
                "production": dict(authorization.production),
            },
        },
    )
    coverage = []
    for phase in PHASES:
        for sequence in OPEN_SEQUENCES:
            directory = root / f"{phase}-{sequence}"
            prepare_case(directory, phase, sequence)
            process = child(directory, "worker")
            try:
                await_file(directory / "ready.json", process)
                if self_check:
                    (directory / "continue").write_text("ordinary completion")
                    checked_wait(process)
                else:
                    if phase == "pre_or_during_commit":
                        (directory / "continue").write_text("advance toward COMMIT")
                        await_file(
                            directory / "commit_call_pending.json",
                            process,
                            poll=COMMIT_PENDING_POLL_SECONDS,
                        )
                    # Only termination operation, unreachable in plan/self-check.
                    process.kill()
                    process.wait(timeout=30)
                    write_json(
                        directory / "termination.json",
                        {
                            "pid": process.pid,
                            "exit_code": process.returncode,
                            "classification": classify_phase(directory)[0],
                            "method": "process.kill",
                            "case_id": json.loads((directory / "case.json").read_text())["case_id"],
                            "run_id": json.loads((directory / "expected.json").read_text())[
                                "run_id"
                            ],
                        },
                    )
            except BaseException:
                (directory / "abort").write_text("cooperative abort; stop matrix")
                raise
            if sequence == "recovery_close_index_first":
                checked_wait(child(directory, "minimal-open"))
            checked_wait(child(directory, "verify-normal" if self_check else "verify"))
            checked_wait(child(directory, "retry"))
            coverage.append(json.loads((directory / "verified.json").read_text()))
    complete = not self_check and all(item["phase_coverage"] for item in coverage)
    write_json(
        root / "matrix.json",
        {
            "status": "passed"
            if complete
            else "normal_controls_only"
            if self_check
            else "INCONCLUSIVE",
            "cases": coverage,
            "termination_executed": execute_authorized,
        },
    )
    if execute_authorized and not complete:
        raise RecoveryMismatch("Acknowledgement race leaves ambiguous-arm coverage incomplete")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    for mode in (
        "plan",
        "execute-authorized",
        "self-check",
        "worker",
        "verify",
        "verify-normal",
        "minimal-open",
        "retry",
    ):
        modes.add_argument(f"--{mode}", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--authorization",
        type=Path,
        help=f"external owner-signed {SCHEMA} JSON (required for --execute-authorized)",
    )
    args = parser.parse_args(argv)
    selected = [k for k, v in vars(args).items() if k not in ("output", "authorization") and v]
    if args.authorization is not None and not args.execute_authorized:
        parser.error("--authorization applies only to --execute-authorized")
    if args.execute_authorized:
        # Refuse before --output is created or any worker is spawned.
        try:
            authorization = preflight(
                repository=REPOSITORY,
                harness=SCRIPT,
                output=args.output,
                authorization_path=args.authorization,
            )
        except AuthorizationRefused as error:
            print(f"AuthorizationRefused: termination is NOT authorized: {error}", file=sys.stderr)
            return 2
        run(authorization.output, execute_authorized=True, authorization=authorization)
        return 0
    if args.plan or not selected:
        print(json.dumps(plan(), indent=2))
        return 0
    if args.output is None:
        parser.error("--output must name a disposable qualification directory")
    if args.worker:
        worker(args.output)
    elif args.minimal_open:
        # Open as the product does, then close without reading any index (issue #114).
        with Database(args.output / "synthetic.duckdb").session() as conn:
            conn.execute("SELECT 1")
    elif args.verify or args.verify_normal:
        verify_case(args.output, normal_exit=args.verify_normal)
    elif args.retry:
        retry_case(args.output)
    else:
        run(args.output, self_check=args.self_check)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
