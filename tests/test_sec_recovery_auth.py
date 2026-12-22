"""E5 external-authorization gate for `qualify_sec_recovery.py --execute-authorized`.

Every test is offline. No real worker is ever terminated: refusals are checked before anything
is created, and the one authorized-path test drives `_run_matrix` with fake processes.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import platform
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "qualify_sec_recovery.py"
HEAD = "a" * 40
NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


@pytest.fixture
def auth_mod(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("recovery_authorization")


@pytest.fixture
def harness(monkeypatch, auth_mod):
    return importlib.import_module("qualify_sec_recovery")


def document(auth_mod, output: Path, **changes) -> dict:
    doc = {
        "schema": auth_mod.SCHEMA,
        "statement": auth_mod.AUTHORIZATION_STATEMENT,
        "harness_head": HEAD,
        "harness_sha256": auth_mod.sha256_file(SCRIPT),
        "production_sha": auth_mod.PRODUCTION_SHA,
        "src_tree": auth_mod.PINNED_TREES["src/equitytrace"],
        "cases": list(auth_mod.FROZEN_CASES),
        "output_directory": str(output.resolve()),
        "authorized_by": "Release approver, ticket E5-1",
        "authorized_at": (NOW - timedelta(hours=1)).isoformat(),
        "expires_at": (NOW + timedelta(days=2)).isoformat(),
    }
    doc.update(changes)
    return doc


def write_auth(directory: Path, doc: object) -> Path:
    path = directory / "authorization.json"
    path.write_text(json.dumps(doc))
    return path


def clean_kwargs(**changes) -> dict:
    kwargs = {
        "repository": ROOT,
        "harness": SCRIPT,
        "environ": {},
        "now": lambda: NOW,
        "observe_git": lambda repo: {"head": HEAD, "dirty": False, "dirty_paths": []},
        "check_pin": lambda repo: {"pin_matches": True},
        "os_name": "posix",
    }
    kwargs.update(changes)
    return kwargs


@pytest.fixture
def paths(tmp_path):
    output = tmp_path / "e5-run"
    secrets = tmp_path / "owner"
    secrets.mkdir()
    return output, secrets


def refused(auth_mod, match: str, **kwargs):
    with pytest.raises(auth_mod.AuthorizationRefused, match=match):
        auth_mod.preflight(**kwargs)


# ----- preflight: inputs -----
def test_valid_authorization_is_accepted_without_creating_output(auth_mod, paths):
    output, secrets = paths
    doc = document(auth_mod, output)
    token = auth_mod.preflight(
        output=output, authorization_path=write_auth(secrets, doc), **clean_kwargs()
    )
    assert auth_mod.is_valid_token(token)
    assert token.output == output.resolve()
    assert token.document == doc
    assert not output.exists()


def test_missing_authorization_refused(auth_mod, paths):
    output, _ = paths
    refused(
        auth_mod,
        "requires --authorization",
        output=output,
        authorization_path=None,
        **clean_kwargs(),
    )
    assert not output.exists()


def test_missing_output_refused(auth_mod, paths):
    output, secrets = paths
    path = write_auth(secrets, document(auth_mod, output))
    refused(auth_mod, "requires --output", output=None, authorization_path=path, **clean_kwargs())


@pytest.mark.parametrize("body", ["", "{not json", "\x00\x01"])
def test_unreadable_authorization_refused(auth_mod, paths, body):
    output, secrets = paths
    path = secrets / "authorization.json"
    path.write_text(body)
    refused(auth_mod, "unreadable", output=output, authorization_path=path, **clean_kwargs())
    refused(
        auth_mod,
        "unreadable",
        output=output,
        authorization_path=secrets / "absent.json",
        **clean_kwargs(),
    )
    assert not output.exists()


@pytest.mark.parametrize("doc", [[], "authorize", 1, None])
def test_non_object_authorization_refused(auth_mod, paths, doc):
    output, secrets = paths
    refused(
        auth_mod,
        "not a JSON object",
        output=output,
        authorization_path=write_auth(secrets, doc),
        **clean_kwargs(),
    )


def test_missing_or_unknown_keys_refused(auth_mod, paths):
    output, secrets = paths
    doc = document(auth_mod, output)
    del doc["harness_sha256"]
    refused(
        auth_mod,
        "missing \\['harness_sha256'\\]",
        output=output,
        authorization_path=write_auth(secrets, doc),
        **clean_kwargs(),
    )
    doc = document(auth_mod, output, retries=1)
    refused(
        auth_mod,
        "unknown \\['retries'\\]",
        output=output,
        authorization_path=write_auth(secrets, doc),
        **clean_kwargs(),
    )


# ----- preflight: every field -----
def _mutations(auth_mod, output: Path):
    later = NOW + timedelta(days=1)
    return {
        "schema": ({"schema": "equitytrace-capacity-authorization-v1"}, "schema"),
        "statement": (
            {"statement": auth_mod.AUTHORIZATION_STATEMENT + " "},
            "exact required statement",
        ),
        "short head": ({"harness_head": HEAD[:7]}, "full lowercase commit id"),
        "upper head": ({"harness_head": HEAD.upper()}, "full lowercase commit id"),
        "other head": ({"harness_head": "b" * 40}, "different commit"),
        "harness hash": ({"harness_sha256": "0" * 64}, "different harness"),
        "harness hash format": ({"harness_sha256": "sha256:abc"}, "not a lowercase SHA-256"),
        "production": ({"production_sha": "c" * 40}, "different production code"),
        "src tree": ({"src_tree": "d" * 40}, "different src/equitytrace tree"),
        "five cases": ({"cases": auth_mod.FROZEN_CASES[:5]}, "six frozen cases"),
        "reordered cases": (
            {"cases": list(reversed(auth_mod.FROZEN_CASES))},
            "six frozen cases",
        ),
        "placeholder owner": ({"authorized_by": "<OWNER_NAME>"}, "authorized_by"),
        "todo owner": ({"authorized_by": "TODO"}, "authorized_by"),
        "empty owner": ({"authorized_by": "  "}, "authorized_by"),
        "non-text owner": ({"authorized_by": 7}, "authorized_by"),
        "other output": (
            {"output_directory": str(output.parent / "elsewhere")},
            "different output directory",
        ),
        "relative output": ({"output_directory": "e5-run"}, "not an absolute path"),
        "placeholder output": ({"output_directory": "<OUTPUT_DIR>"}, "placeholder"),
        "expired": (
            {
                "authorized_at": (NOW - timedelta(days=3)).isoformat(),
                "expires_at": (NOW - timedelta(seconds=1)).isoformat(),
            },
            "future-dated or expired",
        ),
        "expires now": ({"expires_at": NOW.isoformat()}, "future-dated or expired"),
        "future": (
            {
                "authorized_at": (NOW + timedelta(minutes=5)).isoformat(),
                "expires_at": later.isoformat(),
            },
            "future-dated or expired",
        ),
        "naive issued": ({"authorized_at": "2026-12-12T11:00:00"}, "timezone-aware"),
        "naive expiry": ({"expires_at": "2026-12-13T11:00:00"}, "timezone-aware"),
        "not iso": ({"expires_at": "next Tuesday"}, "timezone-aware"),
        "numeric": ({"expires_at": 1797000000}, "timezone-aware"),
        "too long": (
            {"expires_at": (NOW - timedelta(hours=1) + timedelta(days=7, seconds=1)).isoformat()},
            "longer than seven days",
        ),
        "inverted": (
            {
                "authorized_at": (NOW - timedelta(hours=1)).isoformat(),
                "expires_at": (NOW - timedelta(hours=2)).isoformat(),
            },
            "not after authorized_at",
        ),
    }


MUTATION_CASES = [
    "schema",
    "statement",
    "short head",
    "upper head",
    "other head",
    "harness hash",
    "harness hash format",
    "production",
    "src tree",
    "five cases",
    "reordered cases",
    "placeholder owner",
    "todo owner",
    "empty owner",
    "non-text owner",
    "other output",
    "relative output",
    "placeholder output",
    "expired",
    "expires now",
    "future",
    "naive issued",
    "naive expiry",
    "not iso",
    "numeric",
    "too long",
    "inverted",
]


@pytest.mark.parametrize("case", MUTATION_CASES)
def test_each_field_is_checked(auth_mod, paths, case):
    output, secrets = paths
    changes, match = _mutations(auth_mod, output)[case]
    doc = document(auth_mod, output, **changes)
    refused(
        auth_mod,
        match,
        output=output,
        authorization_path=write_auth(secrets, doc),
        **clean_kwargs(),
    )
    assert not output.exists()


def test_mutation_table_is_complete(auth_mod, paths):
    output, _ = paths
    assert sorted(_mutations(auth_mod, output)) == sorted(MUTATION_CASES)


def test_exactly_seven_days_is_allowed(auth_mod, paths):
    output, secrets = paths
    issued = NOW - timedelta(hours=1)
    doc = document(
        auth_mod,
        output,
        authorized_at=issued.isoformat(),
        expires_at=(issued + timedelta(days=7)).isoformat(),
    )
    assert auth_mod.preflight(
        output=output, authorization_path=write_auth(secrets, doc), **clean_kwargs()
    )


def test_problems_are_all_reported(auth_mod, paths):
    output, secrets = paths
    doc = document(auth_mod, output, schema="x", authorized_by="<OWNER>", harness_head="b" * 40)
    with pytest.raises(auth_mod.AuthorizationRefused) as error:
        auth_mod.preflight(
            output=output,
            authorization_path=write_auth(secrets, doc),
            **clean_kwargs(environ={"PYTHONPATH": "/x"}),
        )
    message = str(error.value)
    for fragment in ("schema", "authorized_by", "different commit", "PYTHONPATH"):
        assert fragment in message


# ----- preflight: live state -----
@pytest.mark.parametrize(
    "state",
    [
        {"head": HEAD, "dirty": True, "dirty_paths": [" M scripts/qualify_sec_recovery.py"]},
        {"head": HEAD, "dirty": None, "dirty_paths": None},
        {"head": None, "dirty": None, "dirty_paths": None},
    ],
)
def test_dirty_or_unknown_checkout_refused(auth_mod, paths, state):
    output, secrets = paths
    refused(
        auth_mod,
        "clean Git tree",
        output=output,
        authorization_path=write_auth(secrets, document(auth_mod, output)),
        **clean_kwargs(observe_git=lambda repo: state),
    )


def test_production_pin_mismatch_refused(auth_mod, paths):
    output, secrets = paths

    def mismatch(repo):
        raise auth_mod.CodePinMismatch("Production code is not the accepted E2 repair")

    refused(
        auth_mod,
        "not the accepted E2 repair",
        output=output,
        authorization_path=write_auth(secrets, document(auth_mod, output)),
        **clean_kwargs(check_pin=mismatch),
    )


@pytest.mark.parametrize(
    "name",
    [
        "EQUITYTRACE_DATABASE_PATH",
        "equitytrace_cache_dir",
        "FILINGEDGE_SEC_EMAIL",
        "PYTHONPATH",
        "PYTHONHOME",
        "PYTHONSTARTUP",
        "PYTHONINSPECT",
    ],
)
def test_forbidden_environment_refused(auth_mod, paths, name):
    output, secrets = paths
    refused(
        auth_mod,
        name,
        output=output,
        authorization_path=write_auth(secrets, document(auth_mod, output)),
        **clean_kwargs(environ={name: "1", "HOME": "/home/x"}),
    )


def test_environment_contract_matches_e4(auth_mod, monkeypatch):
    capacity = importlib.import_module("capacity_execute")
    assert auth_mod.FORBIDDEN_ENVIRONMENT_PREFIXES == capacity.FORBIDDEN_ENVIRONMENT_PREFIXES
    assert auth_mod.FORBIDDEN_ENVIRONMENT_NAMES == capacity.FORBIDDEN_ENVIRONMENT_NAMES
    assert auth_mod.MAX_AUTHORIZATION_WINDOW == capacity.MAX_AUTHORIZATION_WINDOW
    assert auth_mod.SCHEMA != capacity.SCHEMA  # an E4 file can never authorize E5


def test_native_windows_refused_before_anything_is_created(auth_mod, paths):
    output, secrets = paths
    path = write_auth(secrets, document(auth_mod, output))
    with pytest.raises(auth_mod.AuthorizationRefused, match="native Windows"):
        auth_mod.preflight(output=output, authorization_path=path, **clean_kwargs(os_name="nt"))
    assert not output.exists()


def test_output_inside_checkout_refused(auth_mod, paths):
    _, secrets = paths
    inside = ROOT / "build" / "e5-never-created"
    refused(
        auth_mod,
        "inside the repository",
        output=inside,
        authorization_path=write_auth(secrets, document(auth_mod, inside)),
        **clean_kwargs(),
    )
    assert not inside.exists()


def test_existing_output_refused_and_untouched(auth_mod, paths):
    output, secrets = paths
    output.mkdir()
    (output / "keep.txt").write_text("prior evidence")
    refused(
        auth_mod,
        "already exists",
        output=output,
        authorization_path=write_auth(secrets, document(auth_mod, output)),
        **clean_kwargs(),
    )
    assert [p.name for p in output.iterdir()] == ["keep.txt"]


# ----- the run itself demands the preflight token -----
def test_run_refuses_termination_without_token(harness, auth_mod, paths):
    output, _ = paths
    with pytest.raises(auth_mod.AuthorizationRefused):
        harness.run(output, execute_authorized=True)
    forged = auth_mod.RecoveryAuthorization(
        output=output.resolve(),
        document={},
        document_sha256="",
        git={},
        production={},
        checked_at="",
    )
    assert not auth_mod.is_valid_token(forged)
    with pytest.raises(auth_mod.AuthorizationRefused):
        harness.run(output, execute_authorized=True, authorization=forged)
    with pytest.raises(auth_mod.AuthorizationRefused):
        harness._run_matrix(output, execute_authorized=True, authorization=forged)
    assert not output.exists()


def test_token_is_bound_to_its_output(harness, auth_mod, paths):
    output, secrets = paths
    token = auth_mod.preflight(
        output=output,
        authorization_path=write_auth(secrets, document(auth_mod, output)),
        **clean_kwargs(),
    )
    other = output.parent / "other"
    with pytest.raises(auth_mod.AuthorizationRefused, match="different output"):
        harness.run(other, execute_authorized=True, authorization=token)
    with pytest.raises(auth_mod.AuthorizationRefused, match="different output"):
        harness._run_matrix(other, execute_authorized=True, authorization=token)
    with pytest.raises(ValueError):
        harness.run(output, self_check=True, authorization=token)
    assert not output.exists() and not other.exists()


class FakeProcess:
    def __init__(self, kills: list, pid: int):
        self.kills, self.pid, self.returncode = kills, pid, None

    def poll(self):
        return self.returncode

    def kill(self):
        self.kills.append(self.pid)
        self.returncode = -9

    def wait(self, timeout=None):
        return self.returncode


def test_authorized_path_terminates_only_fakes(harness, auth_mod, paths, monkeypatch):
    """With a valid token the controller reaches kill() once per case; only fakes are killed."""
    output, secrets = paths
    doc = document(auth_mod, output)
    token = auth_mod.preflight(
        output=output, authorization_path=write_auth(secrets, doc), **clean_kwargs()
    )
    kills: list[int] = []
    spawned: list[str] = []

    def fake_prepare(directory, phase, sequence, count=2501):
        directory.mkdir(parents=True)
        harness.write_json(directory / "case.json", {"case_id": directory.name, "phase": phase})
        harness.write_json(directory / "expected.json", {"run_id": f"run-{directory.name}"})

    def fake_child(directory, mode):
        spawned.append(mode)
        if mode == "verify":
            harness.write_json(directory / "verified.json", {"phase_coverage": True})
        return FakeProcess(kills, pid=1000 + len(spawned))

    def no_real_popen(*args, **kwargs):
        raise AssertionError("a real process was spawned")

    monkeypatch.setattr(harness, "prepare_case", fake_prepare)
    monkeypatch.setattr(harness, "child", fake_child)
    monkeypatch.setattr(harness, "await_file", lambda *a, **k: None)
    monkeypatch.setattr(harness, "checked_wait", lambda *a, **k: None)
    monkeypatch.setattr(harness, "classify_phase", lambda d: ("proven", ["old"], True))
    monkeypatch.setattr(harness, "source_hashes", lambda: {})
    monkeypatch.setattr(harness, "git_provenance", lambda: {})
    monkeypatch.setattr(harness.platform, "platform", lambda: "test-platform")
    monkeypatch.setattr(subprocess, "Popen", no_real_popen)
    harness.run(output, execute_authorized=True, authorization=token)
    assert len(kills) == 6
    assert spawned.count("worker") == 6 and spawned.count("verify") == 6
    assert json.loads((output / "authorization.json").read_text()) == doc
    environment = json.loads((output / "environment.json").read_text())
    assert environment["termination_authorized"] is True
    assert environment["authorization"]["document_sha256"] == token.document_sha256
    matrix = json.loads((output / "matrix.json").read_text())
    assert matrix["termination_executed"] is True and matrix["status"] == "passed"
    for case in auth_mod.FROZEN_CASES:
        receipt = json.loads((output / case / "termination.json").read_text())
        assert receipt["method"] == "process.kill" and receipt["exit_code"] == -9


def test_authorized_run_saves_the_owner_file_byte_for_byte(harness, auth_mod, paths, monkeypatch):
    """The saved copy is the file that was hashed, not a re-serialization of it."""
    output, secrets = paths
    path = secrets / "authorization.json"
    # Layout that no re-serialization would reproduce: tabs, CRLF, trailing newline.
    text = json.dumps(document(auth_mod, output), indent="\t") + "\n"
    raw = text.replace("\n", "\r\n").encode()
    path.write_bytes(raw)
    token = auth_mod.preflight(output=output, authorization_path=path, **clean_kwargs())

    def stop(*args, **kwargs):
        raise RuntimeError("stop before any case")

    monkeypatch.setattr(harness, "prepare_case", stop)
    monkeypatch.setattr(harness, "source_hashes", lambda: {})
    monkeypatch.setattr(harness, "git_provenance", lambda: {})
    monkeypatch.setattr(harness.platform, "platform", lambda: "test-platform")
    with pytest.raises(RuntimeError, match="stop before any case"):
        harness.run(output, execute_authorized=True, authorization=token)
    saved = (output / "authorization.json").read_bytes()
    assert saved == raw
    environment = json.loads((output / "environment.json").read_text())
    assert environment["authorization"]["document_sha256"] == hashlib.sha256(saved).hexdigest()


def test_acknowledged_race_is_inconclusive_and_pending_wait_polls_finely(
    harness, auth_mod, paths, monkeypatch
):
    """A kill that misses its phase never passes; only the pending-COMMIT wait polls finely."""
    output, secrets = paths
    token = auth_mod.preflight(
        output=output,
        authorization_path=write_auth(secrets, document(auth_mod, output)),
        **clean_kwargs(),
    )
    kills: list[int] = []
    polls: dict[str, set] = {}

    def fake_prepare(directory, phase, sequence, count=2501):
        directory.mkdir(parents=True)
        harness.write_json(directory / "case.json", {"case_id": directory.name, "phase": phase})
        harness.write_json(directory / "expected.json", {"run_id": f"run-{directory.name}"})

    def fake_child(directory, mode):
        if mode == "verify":
            missed = directory.name.startswith("pre_or_during_commit")
            harness.write_json(directory / "verified.json", {"phase_coverage": not missed})
        return FakeProcess(kills, pid=1)

    def fake_await(path, process=None, **kwargs):
        polls.setdefault(path.name, set()).add(kwargs.get("poll"))

    monkeypatch.setattr(harness, "prepare_case", fake_prepare)
    monkeypatch.setattr(harness, "child", fake_child)
    monkeypatch.setattr(harness, "await_file", fake_await)
    monkeypatch.setattr(harness, "checked_wait", lambda *a, **k: None)
    monkeypatch.setattr(harness, "classify_phase", lambda d: ("faked", ["new"], False))
    monkeypatch.setattr(harness, "source_hashes", lambda: {})
    monkeypatch.setattr(harness, "git_provenance", lambda: {})
    platform.platform()  # first use may start `uname`; Python caches the answer after that
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("real process"))
    with pytest.raises(harness.RecoveryMismatch, match="incomplete"):
        harness.run(output, execute_authorized=True, authorization=token)
    assert json.loads((output / "matrix.json").read_text())["status"] == "INCONCLUSIVE"
    assert polls["ready.json"] == {None}
    assert polls["commit_call_pending.json"] == {harness.COMMIT_PENDING_POLL_SECONDS}
    assert harness.COMMIT_PENDING_POLL_SECONDS <= 0.001


# ----- CLI -----
def test_cli_refuses_without_authorization(harness, paths, monkeypatch, capsys):
    output, _ = paths

    def never(*args, **kwargs):
        raise AssertionError("run/worker reached without authorization")

    monkeypatch.setattr(harness, "run", never)
    monkeypatch.setattr(subprocess, "Popen", never)
    assert harness.main(["--execute-authorized", "--output", str(output)]) == 2
    assert "requires --authorization" in capsys.readouterr().err
    assert not output.exists()


def test_cli_refuses_invalid_authorization(harness, auth_mod, paths, monkeypatch, capsys):
    output, secrets = paths
    path = write_auth(secrets, document(auth_mod, output, authorized_by="<OWNER_NAME>"))
    monkeypatch.setattr(harness, "run", lambda *a, **k: pytest.fail("run reached"))
    code = harness.main(
        ["--execute-authorized", "--output", str(output), "--authorization", str(path)]
    )
    assert code == 2
    assert "AuthorizationRefused" in capsys.readouterr().err
    assert not output.exists()


def test_cli_authorized_hands_token_to_run(harness, auth_mod, paths, monkeypatch):
    output, secrets = paths
    path = write_auth(secrets, document(auth_mod, output))
    calls = []
    real = auth_mod.preflight
    monkeypatch.setattr(harness, "preflight", lambda **kw: real(**{**kw, **clean_kwargs()}))
    monkeypatch.setattr(harness, "run", lambda root, **kw: calls.append((root, kw)))
    code = harness.main(
        ["--execute-authorized", "--output", str(output), "--authorization", str(path)]
    )
    assert code == 0
    [(root, kwargs)] = calls
    assert root == output.resolve()
    assert kwargs["execute_authorized"] is True
    assert auth_mod.is_valid_token(kwargs["authorization"])


def test_cli_rejects_authorization_outside_execute(harness, paths):
    output, secrets = paths
    with pytest.raises(SystemExit) as error:
        harness.main(
            ["--self-check", "--output", str(output), "--authorization", str(secrets / "a.json")]
        )
    assert error.value.code == 2
    assert not output.exists()


def _cli(*args):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("EQUITYTRACE_", "FILINGEDGE_"))
    }
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        cwd=ROOT,
    )


def test_real_cli_refuses_before_creating_output(paths):
    output, _ = paths
    done = _cli("--execute-authorized", "--output", str(output))
    assert done.returncode == 2, done.stderr
    assert "AuthorizationRefused" in done.stderr
    assert not output.exists()


def test_real_cli_plan_requires_external_authorization(auth_mod):
    done = _cli("--plan")
    assert done.returncode == 0, done.stderr
    plan = json.loads(done.stdout)
    assert plan["termination_authorized"] is False
    assert plan["requires_external_authorization"] is True
    assert plan["executed"] is False and plan["cases"] == 6
    assert plan["authorization"]["schema"] == auth_mod.SCHEMA
    assert plan["authorization"]["statement"] == auth_mod.AUTHORIZATION_STATEMENT
    assert plan["authorization"]["cases"] == auth_mod.FROZEN_CASES
    assert plan["authorization"]["harness_sha256"] == auth_mod.sha256_file(SCRIPT)


def test_frozen_cases_match_the_matrix(harness, auth_mod):
    assert [
        f"{phase}-{sequence}" for phase in harness.PHASES for sequence in harness.OPEN_SEQUENCES
    ] == auth_mod.FROZEN_CASES
    assert len(auth_mod.FROZEN_CASES) == 6


def test_package_documents_the_implemented_contract(auth_mod):
    package = (ROOT / "docs/verification/v1-e5-authorization-package.md").read_text()
    assert auth_mod.SCHEMA in package
    assert auth_mod.AUTHORIZATION_STATEMENT in package
    assert "--authorization" in package
    for key in auth_mod.REQUIRED_KEYS:
        assert f'"{key}"' in package
    assert "does **NOT** require an external" not in package
