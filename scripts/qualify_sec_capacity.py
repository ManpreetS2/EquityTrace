"""SEC capacity-qualification adapter: plan, evidence verification, generated-input manifests,
offline controls, and authorization-gated worker/controller execution.

Nothing here executes the frozen nine-case capacity matrix without an external owner-signed
authorization file, clean pinned checkout, verified evidence, and verified 4-GiB swap-disabled
Linux guest. No process is terminated, nothing is retried, and no network is used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from capacity_adapter import GATES, CaseRunner
from capacity_code_pin import PRODUCTION_SHA, production_identity
from capacity_corpus import Corpus, build_cases, expected_totals, load_json, mini_cases
from capacity_evidence import (
    DESIGN_PIN,
    PACKAGE_ID,
    SNAPSHOT_FINAL_MANIFEST_SHA256,
    ensure_outside_repository,
    load_matrix,
    verify_evidence,
)
from capacity_recipes import operation_ids
from sec_recovery_checks import write_json

REPOSITORY = Path(__file__).resolve().parents[1]
REFUSAL = (
    "Capacity execution is NOT authorized. It requires E4 owner authorization, "
    "one verified 4-GiB swap-free Linux guest, and the worker/controller split."
)


def plan() -> dict:
    return {
        "executed": False,
        "capacity_execution": "NOT_AUTHORIZED",
        "process_termination": False,
        "network": "blocked; offline transport serves pinned bytes only",
        "cases": 9,
        "target_operations": 55,
        "setup_publications": 56,
        "historical_failed_audit_rows_per_case": 5000,
        "authentic_issuers": 7,
        "gates": GATES,
        "evidence_identity": {
            "package_id": PACKAGE_ID,
            "snapshot_final_manifest_sha256": SNAPSHOT_FINAL_MANIFEST_SHA256,
            "design_pin": DESIGN_PIN,
        },
        "production_code_target": {
            "accepted_repair_sha": PRODUCTION_SHA,
            "meaning": (
                "tree ids of src/equitytrace, uv.lock and pyproject.toml "
                "must equal the accepted production code"
            ),
        },
        "guest_platform": (
            "SELECTED, UNVERIFIED: dedicated Hyper-V Ubuntu guest, fixed 4096 MiB, zero swap; "
            "guest identity and resources are not yet evidenced, and this host is not "
            "qualification evidence"
        ),
        "oracle": "independent, derived from pinned input bytes and frozen clocks/run IDs",
    }


def git_head() -> dict:
    def git(*args: str) -> str | None:
        try:
            done = subprocess.run(
                ["git", "-C", str(REPOSITORY), *args],
                capture_output=True,
                text=True,
                timeout=30,
                check=True,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout.strip()

    status = git("status", "--porcelain", "--untracked-files=all")
    return {"head": git("rev-parse", "HEAD"), "dirty": None if status is None else bool(status)}


def sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def generate_manifests(review: Path, snapshot: Path, output: Path) -> dict:
    """Hash every byte string the adapter would serve, and check oracle-derived totals against the
    frozen matrix."""
    identity = verify_evidence(review, snapshot, REPOSITORY)
    output = ensure_outside_repository(output, REPOSITORY)
    output.mkdir(parents=True, exist_ok=False)
    matrix = load_matrix(review)
    cases = build_cases(
        matrix,
        load_json(review / "deterministic-seeds.json"),
        Corpus(snapshot, load_json(review / "coverage.json")),
    )
    report = {
        "evidence": identity,
        "code": {**git_head(), "production": production_identity(REPOSITORY)},
        "generation": "offline; no database, no ingestion",
        "cases": {},
    }
    for spec, frozen in zip(cases, matrix["cases"], strict=True):
        totals = expected_totals(spec)
        agrees = (
            totals["final_live_facts"] == frozen["final_live_facts"]
            and totals["final_live_filings"] == frozen["final_live_filings"]
            and totals["final_live_securities"] == frozen["final_live_securities"]
            and totals["initial_background_facts"] == frozen["initial_background_facts"]
            and totals["initial_background_filings"] == frozen["initial_background_filings"]
            and totals["target"]["initial"]["facts"] == frozen["target_facts"]
            and totals["target"]["initial"]["filings"] == frozen["target_filings"]
        )
        entries = {}
        for operation in operation_ids(spec.case_id, spec.repeats):
            primary, facts = spec.target.primary(operation), spec.target.facts(operation)
            entries[operation] = {
                "primary": {"bytes": len(primary), "sha256": sha256(primary)},
                "facts": {"bytes": len(facts), "sha256": sha256(facts)},
                "archives": {
                    name: {"bytes": len(body), "sha256": sha256(body)}
                    for name, body in spec.target.archives(operation).items()
                },
            }
        report["cases"][spec.case_id] = {
            "oracle_totals_match_frozen_matrix": agrees,
            "oracle_totals": totals,
            "served_target_inputs": entries,
        }
    report["all_totals_match"] = all(
        c["oracle_totals_match_frozen_matrix"] for c in report["cases"].values()
    )
    write_json(output / "generated-manifest.json", report)
    return report


def self_check(output: Path) -> dict:
    """Offline controls on tiny stand-ins through the same runner and oracle. Not capacity
    evidence."""
    output = ensure_outside_repository(output, REPOSITORY)
    output.mkdir(parents=True, exist_ok=False)
    results = {}
    for spec in mini_cases():
        results[spec.case_id] = CaseRunner(spec, output / spec.case_id, diagnostic_index=True).run()
    production = production_identity(REPOSITORY)
    if not all(r["status"] == "passed" for r in results.values()):
        status = "controls_failed"
    elif not production["pin_matches"]:
        status = "controls_passed_on_unpinned_code"
    else:
        status = "controls_passed"
    report = {
        "status": status,
        "scope": "tiny offline stand-ins; proves adapter and oracle wiring, NOT capacity",
        "code": {**git_head(), "production": production},
        "platform": platform.platform(),
        "cases": results,
        "process_termination_executed": False,
    }
    write_json(output / "self-check.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    for name in (
        "plan",
        "verify-evidence",
        "generate-manifests",
        "self-check",
        "execute-authorized",
    ):
        modes.add_argument(f"--{name}", action="store_true")
    parser.add_argument(
        "--review", type=Path, help="private review package directory (outside this checkout)"
    )
    parser.add_argument(
        "--snapshot", type=Path, help="private snapshot directory (outside this checkout)"
    )
    parser.add_argument("--output", type=Path, help="NEW directory outside this checkout")
    parser.add_argument(
        "--authorization",
        type=Path,
        help="external owner-signed authorization JSON (required for --execute-authorized)",
    )
    args = parser.parse_args()
    if args.execute_authorized:
        from capacity_execute import ExecutionRefused, run_authorized

        if not (args.review and args.snapshot and args.output and args.authorization):
            print(
                f"{REFUSAL} (--review, --snapshot, --output, and --authorization are required)",
                file=sys.stderr,
            )
            return 2
        try:
            summary = run_authorized(
                repository=REPOSITORY,
                review=args.review,
                snapshot=args.snapshot,
                output=args.output,
                authorization_path=args.authorization,
                cases_factory=lambda: build_cases(
                    load_matrix(args.review),
                    load_json(args.review / "deterministic-seeds.json"),
                    Corpus(args.snapshot, load_json(args.review / "coverage.json")),
                ),
                diagnostic_index=True,
            )
        except ExecutionRefused as error:
            print(f"ExecutionRefused: {error}", file=sys.stderr)
            return 2
        print(json.dumps(summary, indent=2))
        return 0 if summary["status"] == "passed" else 1
    if (args.verify_evidence or args.generate_manifests) and not (args.review and args.snapshot):
        parser.error("--review and --snapshot are required")
    if args.verify_evidence:
        print(json.dumps(verify_evidence(args.review, args.snapshot, REPOSITORY), indent=2))
    elif args.generate_manifests:
        if not args.output:
            parser.error("--output is required")
        report = generate_manifests(args.review, args.snapshot, args.output)
        print(
            json.dumps(
                {"all_totals_match": report["all_totals_match"], "output": str(args.output)},
                indent=2,
            )
        )
        return 0 if report["all_totals_match"] else 1
    elif args.self_check:
        if not args.output:
            parser.error("--output is required")
        report = self_check(args.output)
        print(json.dumps({"status": report["status"], "output": str(args.output)}, indent=2))
        return 0 if report["status"] == "controls_passed" else 1
    else:
        print(json.dumps(plan(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
