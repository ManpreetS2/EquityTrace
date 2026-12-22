"""Offline controls for the SEC capacity adapter. Tiny stand-ins only: no private corpus, no
network, no capacity run.

These tests show the adapter, its independent oracle and its refusals behave. They are not
capacity evidence.
"""

from __future__ import annotations

import importlib
import json
import socket
from dataclasses import replace
from pathlib import Path

import duckdb
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@pytest.fixture
def mods(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    names = (
        "capacity_adapter",
        "capacity_corpus",
        "capacity_evidence",
        "capacity_oracle",
        "capacity_recipes",
        "capacity_transport",
        "qualify_sec_capacity",
    )
    return type("Mods", (), {n: importlib.import_module(n) for n in names})


@pytest.mark.parametrize("higher_cik_first", [False, True])
def test_oracle_matches_when_two_issuers_share_an_accession(mods, tmp_path, higher_cik_first):
    spec = mods.capacity_corpus.mini_cases(history_rows=20)[0]
    shared = "0000999999-26-000001"  # one SEC filing listed by both background issuers

    def sharing(source):
        own = f"{source.cik}-26-000001".encode()
        return replace(
            source,
            primary=lambda op: source.primary(op).replace(own, shared.encode()),
            facts=lambda op: source.facts(op).replace(own, shared.encode()),
        )

    background = tuple(
        sorted(map(sharing, spec.background), key=lambda s: s.cik, reverse=higher_cik_first)
    )
    spec = replace(spec, background=background)
    result = mods.capacity_adapter.CaseRunner(spec, tmp_path / "case", diagnostic_index=True).run()
    assert result["failure"] is None, result
    assert result["status"] == "passed"
    with duckdb.connect(str(next((tmp_path / "case").rglob("*.duckdb"))), read_only=True) as conn:
        ciks = conn.execute(
            "SELECT cik FROM filings WHERE accession_number = ? ORDER BY cik", [shared]
        ).fetchall()
    assert ciks == [("0000111111",), ("0000222222",)]


@pytest.mark.parametrize(
    "index", [0, 1, 2], ids=["authentic-archive", "joint-repeats", "text-concentration"]
)
def test_mini_case_passes_all_operations_against_the_oracle(mods, tmp_path, index):
    spec = mods.capacity_corpus.mini_cases(history_rows=200)[index]
    result = mods.capacity_adapter.CaseRunner(spec, tmp_path / "case", diagnostic_index=True).run()
    assert result["failure"] is None, result
    assert result["status"] == "passed"
    assert result["operations_completed"] == result["operations_expected"] == 5 + spec.repeats
    assert result["process_termination_executed"] is False and result["retries"] == 0
    records = sorted((tmp_path / "case").glob("operation-*.json"))
    first, rollback = (json.loads(records[0].read_text()), json.loads(records[3].read_text()))
    assert (
        first["index_plan"] == "index_scan"
        and first["reconciled_without_change"] == first["tables"]
    )
    assert (
        rollback["operation"] == "rollback"
        and rollback["rollback_publication_tables_unchanged"] is True
    )
    assert (
        rollback["rollback_batch"] == 2
    )  # more than one 2,000-row production batch: a LATER batch fails


def test_rollback_in_a_single_batch_issuer_injects_after_its_only_batch(mods, tmp_path):
    corpus = mods.capacity_corpus
    background = (
        corpus.mini_authentic_source("MINIB", "0000222222", facts=100, filings=8, archived=0),
    )
    target = corpus.mini_authentic_source("MINIS", "0000444444", facts=150, filings=9, archived=3)
    spec = mods.capacity_adapter.CaseSpec("mini-single-batch", target, background, history_rows=50)
    result = mods.capacity_adapter.CaseRunner(spec, tmp_path / "case", diagnostic_index=True).run()
    assert result["status"] == "passed", result
    rollback = json.loads(next((tmp_path / "case").glob("operation-04-rollback.json")).read_text())
    assert rollback["rollback_batch"] == 1


def _finished_runner(mods, tmp_path):
    spec = mods.capacity_corpus.mini_cases(history_rows=50)[0]
    runner = mods.capacity_adapter.CaseRunner(spec, tmp_path / "case", diagnostic_index=True)
    assert runner.run()["status"] == "passed"
    return runner


DAMAGE = {
    "issuer": "UPDATE issuers SET legal_name = 'wrong' WHERE cik = '0000333333'",
    "security": "UPDATE securities SET exchange = 'wrong' WHERE ticker = 'MINIT'",
    "filing_provenance": "UPDATE filings SET primary_document = 'wrong' WHERE cik = '0000333333'",
    "fact_value": "UPDATE financial_facts SET value = value + 1 WHERE cik = '0000111111'",
    "fact_timestamp": (
        "UPDATE financial_facts SET updated_at = updated_at + INTERVAL 1 SECOND "
        "WHERE cik = '0000222222'"
    ),
    "run_status": "UPDATE ingestion_runs SET status = 'success' WHERE run_id = 'historical-000000'",
    "run_count": "UPDATE ingestion_runs SET fact_count = 1 WHERE run_id LIKE 'historical-00000%'",
    "extra_row": (
        "INSERT INTO securities (ticker, cik, title, is_primary, created_at, updated_at) "
        "VALUES ('EXTRA', '0000333333', 'x', FALSE, now(), now())"
    ),
}


@pytest.mark.parametrize("damage", sorted(DAMAGE))
def test_oracle_rejects_every_kind_of_post_hoc_damage(mods, tmp_path, damage):
    """Damage in any table or column, including unrelated issuers, must not be certified."""
    runner = _finished_runner(mods, tmp_path)
    with runner.db.session() as conn:
        conn.execute(DAMAGE[damage])
    now = mods.capacity_adapter.datetime.now(mods.capacity_adapter.UTC)
    with pytest.raises(mods.capacity_adapter.QualificationFailure):
        runner.verify("again", (now, now), target_cik="0000333333", profiles=tmp_path / "profiles")


def test_created_at_tamper_on_a_previous_run_is_detected(mods, tmp_path):
    runner = _finished_runner(mods, tmp_path)
    earlier = next(iter(runner.observed_created))
    with runner.db.session() as conn:
        conn.execute(
            "UPDATE ingestion_runs SET created_at = created_at + INTERVAL 1 SECOND "
            "WHERE run_id = ?",
            [earlier],
        )
    now = mods.capacity_adapter.datetime.now(mods.capacity_adapter.UTC)
    with pytest.raises(mods.capacity_adapter.QualificationFailure, match="created_at"):
        runner.verify("again", (now, now), target_cik=None, profiles=tmp_path / "profiles")


def test_first_read_needs_the_raised_index_limit_above_2048_target_facts(mods, tmp_path):
    """E4 rehearsal finding: DuckDB plans an index scan for at most 2,048 matching rows by
    default, so a target with more facts reads by full scan and the case is INCONCLUSIVE. The
    raised limit on the profiled verification read lets the same case observe the index."""
    spec = mods.capacity_corpus.mini_cases(history_rows=20)[0]  # 2,100 target facts
    default = mods.capacity_adapter.CaseRunner(spec, tmp_path / "default").run()
    assert default["status"] == "inconclusive"
    assert default["index_plan_absent_for"] == [
        "initial",
        "identical",
        "changed_value",
        "rollback",
        "retry",
    ]
    raised = mods.capacity_adapter.CaseRunner(
        spec, tmp_path / "raised", diagnostic_index=True
    ).run()
    assert raised["status"] == "passed" and raised["index_plan_absent_for"] == []


def test_gates_fail_on_breach_and_missing_evidence_is_inconclusive(mods, tmp_path):
    spec = mods.capacity_corpus.mini_cases(history_rows=20)[0]
    tight = mods.capacity_adapter.CaseRunner(
        spec,
        tmp_path / "a",
        diagnostic_index=True,
        gates={**mods.capacity_adapter.GATES, "operation_seconds": 0.0},
    ).run()
    assert tight["status"] == "failed" and "operation_seconds" in tight["gate_breaches"]
    no_diagnostic = mods.capacity_adapter.CaseRunner(
        spec, tmp_path / "b", diagnostic_index=False
    ).run()
    # Without the diagnostic planner threshold a tiny table need not use the index:
    # INCONCLUSIVE, never a pass.
    assert no_diagnostic["status"] in {"passed", "inconclusive"}
    if no_diagnostic["index_plan_absent_for"]:
        assert no_diagnostic["status"] == "inconclusive"


def test_a_failed_operation_stops_the_case_and_is_not_retried(mods, tmp_path, monkeypatch):
    spec = mods.capacity_corpus.mini_cases(history_rows=20)[0]
    runner = mods.capacity_adapter.CaseRunner(spec, tmp_path / "case", diagnostic_index=True)
    original = runner._reconcile

    def wrong(identity, expected):
        return original(identity, "failed" if expected == "success" else "success")

    monkeypatch.setattr(runner, "_reconcile", wrong)
    result = runner.run()
    assert result["status"] == "failed" and "reconcile_run" in result["failure"]
    assert result["operations_completed"] == 0 and result["retries"] == 0


def test_network_is_blocked_and_unregistered_urls_fail(mods):
    transport = mods.capacity_transport.OfflineSecTransport()
    import httpx

    with pytest.raises(mods.capacity_transport.UnregisteredUrl):
        transport.handle_request(
            httpx.Request("GET", "https://data.sec.gov/submissions/CIK0000000001.json")
        )
    with mods.capacity_transport.network_blocked(), pytest.raises(RuntimeError, match="blocked"):
        socket.create_connection(("example.com", 80))


def test_recipes_are_pinned_and_deterministic(mods):
    recipes = mods.capacity_recipes
    assert (
        recipes.case_seed("corpus-AAPL") == 1369116075824355074
    )  # value frozen in deterministic-seeds.json
    assert recipes.case_seed("joint-boundary") == 11351194110502762306
    assert (
        recipes.run_id("c", "initial")
        == recipes.run_id("c", "initial")
        != recipes.run_id("c", "identical")
    )
    assert recipes.persisted_time(100).isoformat() == "2026-10-29T01:01:40+00:00"
    assert (
        recipes.delta_for("changed_value")
        == recipes.delta_for("retry")
        == recipes.delta_for("identical-repeat-03")
        == 1.0
    )
    assert (
        recipes.delta_for("rollback") == 2.0
        and recipes.delta_for("initial") == recipes.delta_for("identical") == 0.0
    )
    with pytest.raises(recipes.RecipeError):
        recipes.delta_for("expand")
    pool = [("L", "D"), (None, None)]

    def build(op):
        return recipes.synthetic_issuer(
            op, facts=40, filings=6, concepts=5, groups=7, label_pool=pool
        )

    assert recipes.canonical_bytes(build("initial")) == recipes.canonical_bytes(build("identical"))
    initial, changed = build("initial"), build("changed_value")
    assert initial[0]["tickers"] == ["SYNTH.Q", "SYNTH.Q.A"] and changed[0]["tickers"] == [
        "SYNTH.Q"
    ]
    groups = [(c, u) for c, p in initial[1]["facts"]["us-gaap"].items() for u in p["units"]]
    assert len(groups) == 7 and sum(1 for _, u in groups if u == "shares") == 2
    first_initial = initial[1]["facts"]["us-gaap"]["SyntheticConcept0000"]["units"]["USD"][0]["val"]
    first_changed = changed[1]["facts"]["us-gaap"]["SyntheticConcept0000"]["units"]["USD"][0]["val"]
    assert (first_initial, first_changed) == (100000.125, 100001.125)
    assert (
        build("rollback")[1]["facts"]["us-gaap"]["SyntheticConcept0000"]["units"]["USD"][0]["val"]
        == 100002.125
    )


def test_shift_rejects_unrepresentable_and_nonfinite_values(mods):
    shift = mods.capacity_recipes.shift_company_facts

    def payload(value):
        return {"facts": {"us-gaap": {"C": {"units": {"USD": [{"val": value}]}}}}}

    assert shift(payload(5), 1.0)["facts"]["us-gaap"]["C"]["units"]["USD"][0]["val"] == 6.0
    with pytest.raises(mods.capacity_recipes.RecipeError):
        shift(payload(2.0**60), 1.0)
    with pytest.raises(mods.capacity_recipes.RecipeError):
        shift(payload(float("inf")), 1.0)
    original = payload(5)
    shift(original, 1.0)
    assert (
        original["facts"]["us-gaap"]["C"]["units"]["USD"][0]["val"] == 5
    )  # authentic input never rewritten


def test_oracle_fails_closed_on_ambiguity_and_unsupported_input(mods):
    oracle = mods.capacity_oracle
    with pytest.raises(oracle.OracleUnsupported):
        oracle._acceptance("20260102210000")
    assert oracle._acceptance("2026-01-02") is None and oracle._acceptance("") is None
    document = {
        "facts": {
            "us-gaap": {
                "C": {
                    "label": "a",
                    "units": {
                        "USD": [
                            {
                                "val": 1.0,
                                "end": "2025-12-31",
                                "filed": "2026-01-02",
                                "accn": "0000000001-26-000001",
                                "fy": 1,
                                "fp": "FY",
                            },
                            {
                                "val": 1.0,
                                "end": "2025-12-31",
                                "filed": "2026-01-02",
                                "accn": "0000000001-26-000001",
                                "fy": 1,
                                "fp": "FY",
                                "frame": None,
                            },
                        ]
                    },
                }
            }
        }
    }
    rows = oracle.derive_facts(document, "0000000001", [])
    assert len(rows) == 1  # exact duplicates collapse
    second = document["facts"]["us-gaap"]["C"]["units"]["USD"][1]
    second["val"] = 1.00000000001  # differs past the tenth digit: its own ID now (#100)
    assert len(oracle.derive_facts(document, "0000000001", [])) == 2
    second["val"] = 1.0
    document["facts"]["us-gaap"]["C"]["units"]["USD"][0]["fy"] = None
    second["fy"] = 0  # same ID as a missing year, different bytes
    with pytest.raises(oracle.OracleAmbiguity):
        oracle.derive_facts(document, "0000000001", [])


def test_oracle_does_not_import_production_normalization(mods):
    source = (SCRIPTS / "capacity_oracle.py").read_text(encoding="utf-8")
    assert "equitytrace" not in source.replace("equitytrace.", "").replace('"equitytrace"', "")
    assert "import equitytrace" not in source and "from equitytrace" not in source


def test_evidence_refuses_paths_inside_the_checkout_and_tampering(mods, tmp_path, monkeypatch):
    evidence = mods.capacity_evidence
    repository = SCRIPTS.parent
    with pytest.raises(evidence.EvidenceError, match="inside the repository"):
        evidence.ensure_outside_repository(repository / "docs", repository)
    assert evidence.ensure_outside_repository(tmp_path, repository) == tmp_path.resolve()
    package = tmp_path / "package"
    package.mkdir()
    (package / "file.txt").write_text("pinned")
    digest = evidence.sha256_file(package / "file.txt")
    (package / "SHA256SUMS").write_text(f"{digest}  file.txt\n")
    monkeypatch.setattr(evidence, "PACKAGE_SHA256", {"file.txt": digest})
    assert evidence.verify_review_package(package) == {"file.txt": digest}
    (package / "file.txt").write_text("altered")
    with pytest.raises(evidence.EvidenceError, match="mismatch"):
        evidence.verify_review_package(package)
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    (snapshot / "FINAL-SHA256SUMS.json").write_text(json.dumps({"../escape": "0"}))
    monkeypatch.setattr(
        evidence,
        "SNAPSHOT_FINAL_MANIFEST_SHA256",
        evidence.sha256_file(snapshot / "FINAL-SHA256SUMS.json"),
    )
    with pytest.raises(evidence.EvidenceError, match="escapes"):
        evidence.verify_snapshot(snapshot)
    monkeypatch.undo()
    with pytest.raises(evidence.EvidenceError, match="pinned identity"):
        evidence.verify_snapshot(snapshot)


def test_cli_plan_never_executes_and_execute_authorized_refuses(mods, tmp_path, capsys):
    cli = mods.qualify_sec_capacity
    assert cli.plan()["executed"] is False and cli.plan()["capacity_execution"] == "NOT_AUTHORIZED"
    assert cli.plan()["cases"] == 9 and cli.plan()["target_operations"] == 55
    platform = cli.plan()["guest_platform"]
    assert platform.startswith("SELECTED, UNVERIFIED") and "Hyper-V" in platform
    assert "4096 MiB" in platform and "not qualification evidence" in platform
    import sys

    sys.argv = ["qualify_sec_capacity.py", "--execute-authorized"]
    assert cli.main() == 2
    assert "are required" in capsys.readouterr().err
    with pytest.raises(mods.capacity_evidence.EvidenceError):
        cli.self_check(SCRIPTS.parent / "inside-checkout")
    assert not (SCRIPTS.parent / "inside-checkout").exists()


def test_oracle_facts_do_not_depend_on_observation_order(mods):
    """Tie order in the payload is unstable between runs; compare by fact_id, never by position."""
    import random

    primary, archives, facts = mods.capacity_recipes.mini_authentic_issuer(
        "0000555555", "MINIO", facts=60, filings=8, archived=2
    )
    oracle = mods.capacity_oracle
    merged = oracle.merge_submissions(primary, [archives[0][1]])
    filings = oracle.derive_filings(merged, "0000555555")
    baseline = oracle.derive_facts(facts, "0000555555", filings)
    observations = facts["facts"]["us-gaap"]["MiniRevenue"]["units"]["USD"]
    random.Random(7).shuffle(observations)
    assert oracle.derive_facts(facts, "0000555555", filings) == baseline
    assert [row[0] for row in baseline] == sorted(row[0] for row in baseline)


def test_first_data_read_is_the_index_first_lookup(mods, tmp_path):
    spec = mods.capacity_corpus.mini_cases(history_rows=30)[0]
    runner = mods.capacity_adapter.CaseRunner(spec, tmp_path / "case", diagnostic_index=True)
    assert runner.run()["status"] == "passed"
    for record in sorted((tmp_path / "case").glob("operation-*.json")):
        read = json.loads(record.read_text())["first_data_read"]
        assert "FROM financial_facts WHERE cik = ?" in read
    selects = [s for s in runner.last_trace if s.lstrip().upper().startswith("SELECT")]
    assert "FROM financial_facts WHERE cik = ?" in selects[0]
    assert "FROM ingestion_runs" not in selects[0]


def test_a_data_read_before_the_index_first_lookup_is_rejected(mods, tmp_path, monkeypatch):
    """Discriminating control: the old ordering (created_at read first) must now fail."""
    adapter = mods.capacity_adapter
    spec = mods.capacity_corpus.mini_cases(history_rows=30)[0]
    runner = adapter.CaseRunner(spec, tmp_path / "case", diagnostic_index=True)
    assert runner.run()["status"] == "passed"
    reads = importlib.import_module("capacity_reads")
    original = reads.read_connection

    def early_read(path, trace=None):
        conn = original(path, trace)
        conn.execute("SELECT run_id, created_at FROM ingestion_runs").fetchall()
        return conn

    monkeypatch.setattr(reads, "read_connection", early_read)
    now = adapter.datetime.now(adapter.UTC)
    with pytest.raises(adapter.QualificationFailure, match="preceded the index-first"):
        runner.verify("again", (now, now), target_cik="0000333333", profiles=tmp_path / "p")


@pytest.mark.parametrize("final_operation_only", [False, True], ids=["first-op", "final-op"])
def test_reconcile_that_returns_the_right_status_but_changes_data_is_rejected(
    mods, tmp_path, monkeypatch, final_operation_only
):
    adapter = mods.capacity_adapter
    spec = mods.capacity_corpus.mini_cases(history_rows=30)[0]
    runner = adapter.CaseRunner(spec, tmp_path / "case", diagnostic_index=True)
    final = mods.capacity_recipes.run_id(spec.case_id, "retry")
    first = mods.capacity_recipes.run_id(spec.case_id, "initial")
    original = adapter.ingestion.IngestionRepository.reconcile_run

    def mutating(self, run_id):
        status = original(self, run_id)
        if run_id == (final if final_operation_only else first):
            with self._database.session() as conn:
                conn.execute(
                    "UPDATE financial_facts SET value = value + 1 WHERE cik = '0000111111'"
                )
        return status

    monkeypatch.setattr(adapter.ingestion.IngestionRepository, "reconcile_run", mutating)
    result = runner.run()
    assert result["status"] == "failed"
    assert "changed stored state" in result["failure"]
    assert result["operations_completed"] == (4 if final_operation_only else 0)


def test_checksum_list_must_match_the_pinned_entries_exactly(mods, tmp_path, monkeypatch):
    evidence = mods.capacity_evidence
    package = tmp_path / "package"
    package.mkdir()
    names = ("a.txt", "b.txt")
    for name in names:
        (package / name).write_text(name)
    digests = {n: evidence.sha256_file(package / n) for n in names}
    monkeypatch.setattr(evidence, "PACKAGE_SHA256", digests)
    lines = [f"{d}  {n}" for n, d in digests.items()]

    def write(entries):
        (package / "SHA256SUMS").write_text("\n".join(entries) + "\n")

    write(lines)
    assert evidence.verify_review_package(package) == digests
    write(lines[:1])  # a removed entry was silently accepted before
    with pytest.raises(evidence.EvidenceError, match="missing"):
        evidence.verify_review_package(package)
    write([*lines, lines[0]])
    with pytest.raises(evidence.EvidenceError, match="Duplicate"):
        evidence.verify_review_package(package)
    write([*lines, f"{digests['a.txt']}  c.txt"])
    with pytest.raises(evidence.EvidenceError, match="extra"):
        evidence.verify_review_package(package)
    write([lines[0], f"{'0' * 64}  b.txt"])
    with pytest.raises(evidence.EvidenceError, match="disagrees"):
        evidence.verify_review_package(package)


def _git_repository(path):
    import subprocess

    def git(*args):
        return subprocess.run(
            ["git", "-C", str(path), *args], capture_output=True, text=True, check=True
        ).stdout.strip()

    path.mkdir()
    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    (path / "src" / "equitytrace").mkdir(parents=True)
    (path / "src" / "equitytrace" / "a.py").write_text("x = 1\n")
    (path / "uv.lock").write_text("lock\n")
    (path / "pyproject.toml").write_text("[project]\n")
    git("add", "-A")
    git("commit", "-q", "-m", "init")
    return git


def test_production_code_pin_fails_closed(mods, tmp_path, monkeypatch):
    pin = importlib.import_module("capacity_code_pin")
    repository = tmp_path / "repo"
    git = _git_repository(repository)
    assert pin.production_identity(repository)["pin_matches"] is False  # not the accepted repair
    with pytest.raises(pin.CodePinMismatch):
        pin.require_pin(repository)
    ids = {p: git("rev-parse", f"HEAD:{p}") for p in pin.PINNED_TREES}
    monkeypatch.setattr(pin, "PINNED_TREES", ids)
    assert pin.require_pin(repository)["pin_matches"] is True
    (repository / "src" / "equitytrace" / "a.py").write_text("x = 2\n")  # uncommitted change
    assert pin.production_identity(repository)["production_files_modified"] is True
    with pytest.raises(pin.CodePinMismatch):
        pin.require_pin(repository)
    git("commit", "-q", "-am", "change")  # committed change: tree id moves
    with pytest.raises(pin.CodePinMismatch):
        pin.require_pin(repository)
    (repository / "docs").mkdir()
    (repository / "docs" / "harness-only.md").write_text("not production\n")
    monkeypatch.setattr(pin, "PINNED_TREES", {p: git("rev-parse", f"HEAD:{p}") for p in ids})
    assert pin.require_pin(repository)["pin_matches"] is True  # non-production changes are fine


def test_this_checkout_runs_the_accepted_e2_production_code(mods):
    pin = importlib.import_module("capacity_code_pin")
    identity = pin.production_identity(SCRIPTS.parent)
    if identity["head"] is None:
        pytest.skip("not a git checkout")
    assert identity["pinned_production_sha"] == "e0db6bcf4b9a5245865b8aeced93eec128b846c4"
    assert identity["pin_matches"], identity
    assert (
        mods.qualify_sec_capacity.plan()["production_code_target"]["accepted_repair_sha"]
        == (identity["pinned_production_sha"])
    )


def test_untracked_production_file_fails_the_pin(mods, tmp_path, monkeypatch):
    pin = importlib.import_module("capacity_code_pin")
    repository = tmp_path / "repo"
    git = _git_repository(repository)
    monkeypatch.setattr(
        pin, "PINNED_TREES", {p: git("rev-parse", f"HEAD:{p}") for p in pin.PINNED_TREES}
    )
    assert pin.require_pin(repository)["pin_matches"] is True
    cache = repository / "src" / "equitytrace" / "__pycache__"
    cache.mkdir()
    (cache / "a.cpython-312.pyc").write_bytes(b"\0")
    assert pin.require_pin(repository)["untracked_production_files"] == []  # bytecode is not code
    extra = repository / "src" / "equitytrace" / "injected.py"
    extra.write_text("raise SystemExit\n")  # importable, not in any tree id
    identity = pin.production_identity(repository)
    assert identity["observed_object_ids"] == pin.PINNED_TREES  # tree ids alone cannot see it
    assert identity["untracked_production_files"] == ["src/equitytrace/injected.py"]
    assert identity["pin_matches"] is False
    with pytest.raises(pin.CodePinMismatch):
        pin.require_pin(repository)
    extra.unlink()
    (repository / ".gitignore").write_text("hidden.py\n")  # ignored files are still importable
    git("add", ".gitignore")
    git("commit", "-q", "-m", "ignore")
    monkeypatch.setattr(
        pin, "PINNED_TREES", {p: git("rev-parse", f"HEAD:{p}") for p in pin.PINNED_TREES}
    )
    (repository / "src" / "equitytrace" / "hidden.py").write_text("x = 3\n")
    assert pin.production_identity(repository)["pin_matches"] is False
    (repository / "src" / "equitytrace" / "hidden.py").unlink()
    assert pin.production_identity(repository)["pin_matches"] is True


def test_self_check_is_not_fully_pinned_with_untracked_production_code(mods, tmp_path, monkeypatch):
    cli = mods.qualify_sec_capacity
    real = cli.production_identity

    def with_untracked(repository):
        return {
            **real(repository),
            "untracked_production_files": ["src/equitytrace/x.py"],
            "pin_matches": False,
        }

    monkeypatch.setattr(cli, "production_identity", with_untracked)
    report = cli.self_check(tmp_path / "out")
    assert report["status"] == "controls_passed_on_unpinned_code"
    assert report["code"]["production"]["untracked_production_files"] == ["src/equitytrace/x.py"]
    monkeypatch.setattr("sys.argv", ["qualify", "--self-check", "--output", str(tmp_path / "out2")])
    assert cli.main() == 1  # the CLI exits nonzero unless every pin matched


def test_only_real_bytecode_caches_are_exempt_from_the_pin(mods, tmp_path, monkeypatch):
    pin = importlib.import_module("capacity_code_pin")
    repository = tmp_path / "repo"
    git = _git_repository(repository)
    monkeypatch.setattr(
        pin, "PINNED_TREES", {p: git("rev-parse", f"HEAD:{p}") for p in pin.PINNED_TREES}
    )
    package = repository / "src" / "equitytrace"
    (package / "__pycache__").mkdir()
    (package / "__pycache__" / "a.cpython-312.pyc").write_bytes(b"\0")
    (package / "__pycache__" / "b.cpython-312.opt-1.pyo").write_bytes(b"\0")
    assert pin.production_identity(repository)["pin_matches"] is True
    importable = [
        package / "__pycache__" / "evil.py",  # a .py inside a cache directory
        package / "__pycache__x.py",  # name merely contains the cache word
        package / "x.pyc",  # sourceless import beside the package, not under __pycache__
        package / "sub" / "__pycache__" / "also.txt",  # not a bytecode suffix
        package / "pyc_helper.py",
    ]
    for path in importable:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x = 1\n")
        identity = pin.production_identity(repository)
        assert identity["pin_matches"] is False, path
        relative = path.relative_to(repository).as_posix()
        assert relative in identity["untracked_production_files"], path
        path.unlink()
        assert pin.production_identity(repository)["pin_matches"] is True, path
