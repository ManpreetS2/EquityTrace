"""Comprehensive offline tests for PR #45 worker/controller split & authorization executor."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import capacity_adapter as adapter  # noqa: E402
import capacity_corpus as corpus  # noqa: E402
import capacity_execute as execute  # noqa: E402
import capacity_oracle as oracle  # noqa: E402
import capacity_reads as reads  # noqa: E402
import capacity_split as split  # noqa: E402
import capacity_transport as transport  # noqa: E402
import capacity_worker as worker  # noqa: E402
import qualify_sec_memory  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


def _windows_parent_pid(pid: int) -> int | None:
    """Parent process id of `pid` on Windows (Toolhelp snapshot), or None if not found."""
    import ctypes
    from ctypes import wintypes

    class ProcessEntry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snapshot is None or snapshot == ctypes.c_void_p(-1).value:
        return None
    try:
        entry = ProcessEntry()
        entry.dwSize = ctypes.sizeof(ProcessEntry)
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            if entry.th32ProcessID == pid:
                return int(entry.th32ParentProcessID)
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        return None
    finally:
        kernel32.CloseHandle(snapshot)


@pytest.fixture(autouse=True)
def _tolerate_windows_venv_launcher(monkeypatch):
    """Test-only Windows allowance; does nothing on Linux or macOS.

    Under a Windows virtual environment `sys.executable` is a small launcher that starts the
    real interpreter as a child process, so the pid the controller recorded (the launcher) is not
    the pid the worker reports (its child). The product check is correct to be strict, so this
    only lets the tests accept a reply whose pid is a direct child of the pid the controller
    started. Any other pid is still rejected, and the production code is unchanged.
    """
    if sys.platform != "win32":
        return
    original = split.WorkerExecutor._validate

    def validate(self, reply, *, expected_command=None):
        if (
            isinstance(reply, dict)
            and self.proc is not None
            and self.pid == self.proc.pid
            and isinstance(reply.get("pid"), int)
            and reply["pid"] != self.pid
            and _windows_parent_pid(reply["pid"]) == self.pid
        ):
            self.pid = reply["pid"]  # the real interpreter, launched by the recorded launcher
        return original(self, reply, expected_command=expected_command)

    monkeypatch.setattr(split.WorkerExecutor, "_validate", validate)


def _linux_facts(**overrides: object) -> dict:
    base: dict = {
        "system": "Linux",
        "machine": "x86_64",
        "release": "6.8.0",
        "python": "3.12.0",
        "supported": True,
        "memory_total_bytes": 4 * execute.GIB - 128 * 1024 * 1024,
        "swap_total_bytes": 0,
        "swap_devices": [],
        "observed_identifier": "vm-test-host-01",
    }
    base.update(overrides)
    return base


def _auth_doc(output: Path, *, head: str = "a" * 40, now: datetime | None = None) -> dict:
    ts = now or datetime.now(UTC)
    return {
        "schema": execute.SCHEMA,
        "statement": execute.AUTHORIZATION_STATEMENT,
        "harness_head": head,
        "production_sha": execute.PRODUCTION_SHA,
        "src_tree": execute.PINNED_TREES["src/equitytrace"],
        "evidence": {
            "package_id": execute.PACKAGE_ID,
            "snapshot_final_manifest_sha256": execute.SNAPSHOT_FINAL_MANIFEST_SHA256,
            "design_pin": execute.DESIGN_PIN,
        },
        "output_directory": str(output),
        "guest": {
            "system": "Linux",
            "machine": "x86_64",
            "memory_total_min_bytes": execute.GUEST_MEMORY_MIN,
            "memory_total_max_bytes": execute.GUEST_MEMORY_MAX,
            "identifier": "vm-test-host-01",
        },
        "case_ids": list(execute.FROZEN_CASE_IDS),
        "authorized_by": "test-reviewer",
        "authorized_at": (ts - timedelta(minutes=5)).isoformat(),
        "expires_at": (ts + timedelta(days=1)).isoformat(),
    }


def test_reads_tables_and_order_by_match_oracle():
    assert reads.TABLES == oracle.TABLES
    assert reads.ORDER_BY == oracle.ORDER_BY


def test_worker_mini_case_matches_inprocess_oracle_and_isolation(tmp_path):
    spec = corpus.mini_cases(history_rows=20)[0]
    inproc = adapter.CaseRunner(spec, tmp_path / "inproc", diagnostic_index=True).run()
    assert inproc["status"] == "passed"

    worker_dir = tmp_path / "worker"
    executor = split.WorkerExecutor(worker_dir, expected_source_root=REPO / "src")
    hello = executor.start()
    try:
        assert hello["worker_role"] == "production-ingest-only"
        assert hello["forbidden_modules_loaded"] == []
    finally:
        # CaseRunner owns lifecycle cleanly once started via fresh dir.
        executor.finish()

    split_dir = tmp_path / "split"
    split_runner = adapter.CaseRunner(
        spec,
        split_dir,
        diagnostic_index=True,
        executor=split.WorkerExecutor(split_dir, expected_source_root=REPO / "src"),
    )
    split_res = split_runner.run()
    assert split_res["status"] == "passed", split_res
    assert split_res["measurement_scope"] == "separate_worker_process"
    assert split_res["operations_completed"] == inproc["operations_completed"]
    assert split_res["guest_level_rss_upper_bound_bytes"] == (
        split_res["worker_peak_rss_bytes"] + split_res["controller_peak_rss_bytes"]
    )
    # Worker PID stayed constant and distinct from controller PID.
    pids = {r["worker_pid"] for r in split_runner.records}
    assert len(pids) == 1 and next(iter(pids)) != os.getpid()
    if sys.platform != "win32":
        assert split.valid_bytes(split_res["measurement_final"]["worker_os_peak_rss_bytes"])


def test_pre_encoded_transport_matches_inprocess_bytes():
    raw_inputs = adapter.IngestInputs(
        ticker="AAPL",
        cik="0000320193",
        ticker_map=b'{"0":{"cik_str":320193,"ticker":"AAPL","title":"Apple Inc."}}',
        primary=b'{"cik":"0000320193","tickers":["AAPL"],"filings":{"recent":{}}}',
        facts=b'{"cik":320193,"facts":{}}',
        archives={"arch.json": b'{"ok":true}'},
    )
    encoded_inputs = adapter.IngestInputs(
        encoded=True,
        ticker=raw_inputs.ticker,
        cik=raw_inputs.cik,
        ticker_map=split.encode(raw_inputs.ticker_map),
        primary=split.encode(raw_inputs.primary),
        facts=split.encode(raw_inputs.facts),
        archives={k: split.encode(v) for k, v in raw_inputs.archives.items()},
    )
    t_raw = transport.OfflineSecTransport()
    t_raw.register_ticker_map(raw_inputs.ticker_map)
    t_enc = transport.OfflineSecTransport(pre_encoded=True)
    t_enc.register_ticker_map(encoded_inputs.ticker_map)
    url = "https://www.sec.gov/files/company_tickers.json"
    import httpx

    assert (
        t_raw.handle_request(httpx.Request("GET", url)).content
        == t_enc.handle_request(httpx.Request("GET", url)).content
    )


def test_worker_reply_validation_and_timeout_cleanup(tmp_path, monkeypatch):
    ex = split.WorkerExecutor(tmp_path / "exec", expected_source_root=REPO / "src")
    ex.pid = 999999

    valid = {
        "pid": 999999,
        "command": "digests",
        "forbidden_modules_loaded": [],
        "rss_bytes": 1024,
        "peak_rss_bytes": 2048,
        "seconds": 0.1,
        "ok": True,
    }
    assert ex._validate(dict(valid), expected_command="digests")["pid"] == 999999

    bad_cases = [
        ("not an object", "not an object"),
        ({**valid, "pid": 123}, "not the worker this controller started"),
        ({**valid, "pid": os.getpid()}, None),
        ({**valid, "command": "other"}, "!= expected 'digests'"),
        ({**valid, "forbidden_modules_loaded": ["capacity_oracle"]}, "controller-only"),
        ({**valid, "rss_bytes": 0}, "rss_bytes"),
        ({**valid, "peak_rss_bytes": True}, "peak_rss_bytes"),
        ({**valid, "seconds": True}, "operation duration"),
        ({**valid, "ok": False, "error_type": "Boom", "error": "nope"}, "Boom: nope"),
    ]
    for bad, _match in bad_cases:
        if bad != "not an object" and bad.get("pid") == os.getpid():
            ex.pid = os.getpid()
        else:
            ex.pid = 999999
        with pytest.raises(split.WorkerFailure):
            ex._validate(bad, expected_command="digests")

    # Timeout poisons executor and skips shutdown _call cleanly without retry.
    ex2 = split.WorkerExecutor(tmp_path / "t", operation_timeout=0.05)
    ex2.start()
    try:
        # Inject an empty queue timeout directly on a synthetic wait without killing child.
        import queue

        monkeypatch.setattr(ex2._lines, "get", lambda timeout: (_ for _ in ()).throw(queue.Empty()))
        with pytest.raises(split.WorkerFailure, match="NOT terminated"):
            ex2._call({"command": "digests", "tables": ["issuers"]}, timeout=0.05)
        assert ex2._timed_out is True
        with pytest.raises(split.WorkerFailure, match="timed out"):
            ex2._call({"command": "digests", "tables": ["issuers"]}, timeout=0.05)
    finally:
        fin = ex2.finish()
        assert "timed out earlier" in fin["error"]


def test_worker_source_root_mismatch_fails_closed(tmp_path):
    ex = split.WorkerExecutor(tmp_path / "wrong-root", expected_source_root=tmp_path / "other")
    with pytest.raises(split.WorkerFailure, match="not from this checkout"):
        ex.start()
    ex.finish()


def test_worker_startup_failure_closes_stderr_handle(tmp_path):
    """A failed handshake or spawn must not leave the controller's stderr log handle open."""
    silent = tmp_path / "silent_worker.py"
    silent.write_text("import sys\nsys.exit(0)\n")
    ex = split.WorkerExecutor(tmp_path / "eof", worker_script=silent, startup_timeout=30)
    with pytest.raises(split.WorkerFailure, match="closed its output unexpectedly"):
        ex.start()
    assert ex._stderr is not None and ex._stderr.closed
    assert ex.finish()["worker_exit_code"] == 0

    missing = split.WorkerExecutor(tmp_path / "nospawn", python=str(tmp_path / "no-python"))
    with pytest.raises(OSError):
        missing.start()
    assert missing.proc is None
    assert missing._stderr is not None and missing._stderr.closed


def test_worker_handshake_interrupt_closes_stderr_and_reraises(tmp_path, monkeypatch):
    """A BaseException (e.g. KeyboardInterrupt) mid-handshake releases the pipe and the stderr
    handle, exactly as an ordinary handshake failure does, and still propagates unchanged."""
    waiting = tmp_path / "waiting_worker.py"
    waiting.write_text("import sys\nsys.stdin.read()\n")
    ex = split.WorkerExecutor(tmp_path / "interrupt", worker_script=waiting, startup_timeout=30)

    def interrupted(request: dict, timeout: float) -> dict:
        raise KeyboardInterrupt

    monkeypatch.setattr(ex, "_call", interrupted)
    with pytest.raises(KeyboardInterrupt):
        ex.start()
    assert ex.proc is not None and ex.proc.stdin is not None and ex.proc.stdin.closed
    assert ex._stderr is not None and ex._stderr.closed
    assert ex.finish()["worker_exit_code"] == 0


def test_worker_runs_isolated_without_writing_bytecode(tmp_path):
    """-I ignores PYTHONDONTWRITEBYTECODE, so the worker needs -B to keep src/ free of .pyc."""
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "probe_module.py").write_text("VALUE = 1\n")
    marker = tmp_path / "imported.txt"
    probe = tmp_path / "probe_worker.py"
    probe.write_text(
        "import sys\n"
        f"sys.path.insert(0, {str(package)!r})\n"
        "import probe_module\n"
        f"open({str(marker)!r}, 'w').write(f'{{probe_module.VALUE}} {{sys.flags.isolated}} "
        "{sys.flags.dont_write_bytecode}')\n"
    )
    ex = split.WorkerExecutor(tmp_path / "nopyc", worker_script=probe, startup_timeout=30)
    with pytest.raises(split.WorkerFailure, match="closed its output unexpectedly"):
        ex.start()
    assert ex.finish()["worker_exit_code"] == 0
    assert ex.proc is not None and ex.proc.args[1:3] == ["-I", "-B"]
    assert marker.read_text() == "1 1 1"
    assert not list(tmp_path.rglob("__pycache__")) and not list(tmp_path.rglob("*.pyc"))


def test_relative_output_directory_refused(tmp_path, monkeypatch):
    """E4 parity with E5: a relative output_directory is refused even if it resolves correctly."""
    now = datetime.now(UTC)
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    doc = {**_auth_doc(out, now=now), "output_directory": "out"}
    assert Path(doc["output_directory"]).resolve() == out.resolve()
    problems = execute.validate_authorization(doc, head="a" * 40, output=out, now=now)
    assert problems == ["output_directory is not an absolute path"]


def test_worker_environment_strips_python_and_proxy_vars(monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "/evil")
    monkeypatch.setenv("EQUITYTRACE_TEST", "1")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9999")
    env = split.worker_environment()
    assert "PYTHONPATH" not in env
    assert "EQUITYTRACE_TEST" not in env
    assert "HTTP_PROXY" not in env
    assert set(worker.FORBIDDEN_MODULES) >= {
        "capacity_oracle",
        "capacity_corpus",
        "capacity_evidence",
        "capacity_adapter",
        "capacity_split",
        "capacity_execute",
        "qualify_sec_capacity",
    }


def test_validate_authorization_and_evaluate_guest_matrix(tmp_path):
    now = datetime.now(UTC)
    out = tmp_path / "out"
    base = _auth_doc(out, now=now)
    assert execute.validate_authorization(base, head="a" * 40, output=out, now=now) == []

    mutations = [
        {**base, "schema": "wrong"},
        {**base, "statement": "different"},
        {**base, "harness_head": "b" * 40},
        {**base, "production_sha": "0" * 40},
        {**base, "src_tree": "0" * 40},
        {**base, "evidence": {**base["evidence"], "design_pin": "changed"}},
        {**base, "output_directory": str(tmp_path / "other")},
        {**base, "case_ids": list(reversed(execute.FROZEN_CASE_IDS))},
        {**base, "authorized_by": "OWNER_PLACEHOLDER"},
        {**base, "guest": {**base["guest"], "identifier": "TODO"}},
        {**base, "expires_at": (now - timedelta(minutes=1)).isoformat()},
        {**base, "expires_at": (now + timedelta(days=10)).isoformat()},
        {**base, "authorized_at": datetime.now().isoformat()},  # naive
    ]
    for bad in mutations:
        assert execute.validate_authorization(bad, head="a" * 40, output=out, now=now)

    assert execute.evaluate_guest(_linux_facts(), base["guest"]) == []
    assert execute.evaluate_guest(_linux_facts(supported=False), base["guest"])
    assert execute.evaluate_guest(_linux_facts(swap_total_bytes=4096), base["guest"])
    assert execute.evaluate_guest(
        _linux_facts(cgroup_memory_limit_bytes=2 * execute.GIB), base["guest"]
    )
    assert execute.evaluate_guest(_linux_facts(observed_identifier="other-vm"), base["guest"])
    # Missing declared memory keys produce problems list instead of KeyError.
    bad_decl = {"system": "Linux", "machine": "x86_64", "identifier": "vm-test-host-01"}
    assert execute.evaluate_guest(_linux_facts(), bad_decl)


def test_run_authorized_refuses_inprocess_and_runs_stub_with_checksums(tmp_path, monkeypatch):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    out_bad = tmp_path / "out-inproc"
    now = datetime.now(UTC)
    auth_path = tmp_path / "auth.json"
    auth_path.write_text(json.dumps(_auth_doc(out_bad, head="a" * 40, now=now)))

    monkeypatch.setattr(execute, "git_state", lambda r: {"head": "a" * 40, "dirty": False})
    monkeypatch.setattr(execute, "require_pin", lambda r: {"pin_matches": True})
    monkeypatch.setattr(execute, "verify_evidence", lambda r, s, repo: {"ok": True})

    fake_specs = [
        corpus.CaseSpec(cid, (), corpus.mini_cases()[0].target, 0, 0)
        for cid in execute.FROZEN_CASE_IDS
    ]
    with pytest.raises(execute.ExecutionRefused, match="independent worker memory"):
        execute.run_authorized(
            repository=repo_dir,
            review=repo_dir,
            snapshot=repo_dir,
            output=out_bad,
            authorization_path=auth_path,
            cases_factory=lambda: fake_specs,
            guest_probe=_linux_facts,
            environ={},
            executor_factory=lambda d: adapter.InProcessExecutor(d),
        )
    assert not out_bad.exists()

    # Now stub CaseRunner and fake independent executor, failing on the second case.
    out_ok = tmp_path / "out-run"
    auth_path.write_text(json.dumps(_auth_doc(out_ok, head="a" * 40, now=now)))
    seen_started: list[float | None] = []
    seen_index: list[bool] = []

    class FakeIndependentExecutor:
        independent_measurement = True

    class FakeRunner:
        def __init__(self, spec, directory, diagnostic_index=False, executor=None):
            self.spec = spec
            self.directory = directory
            seen_index.append(diagnostic_index)

        def run(self, started=None):
            seen_started.append(started)
            self.directory.mkdir(parents=True, exist_ok=True)
            status = "failed" if self.spec.case_id == execute.FROZEN_CASE_IDS[1] else "passed"
            (self.directory / "result.json").write_text(json.dumps({"status": status}))
            return {"status": status, "failure": "boom" if status == "failed" else None}

    monkeypatch.setattr(execute, "CaseRunner", FakeRunner)
    summary = execute.run_authorized(
        repository=repo_dir,
        review=repo_dir,
        snapshot=repo_dir,
        output=out_ok,
        authorization_path=auth_path,
        cases_factory=lambda: fake_specs,
        guest_probe=_linux_facts,
        environ={},
        executor_factory=lambda d: FakeIndependentExecutor(),
    )
    assert summary["status"] == "stopped"
    assert summary["stopped_after"] == execute.FROZEN_CASE_IDS[1]
    assert summary["not_run"] == execute.FROZEN_CASE_IDS[2:]
    assert len(seen_started) == 2 and all(isinstance(s, float) for s in seen_started)
    # The real run raises the index-use limit for the profiled first read of every case, and
    # records it; without it every frozen issuer above 2,048 facts would be inconclusive.
    assert seen_index == [True, True]
    recorded = json.loads((out_ok / "execution.json").read_text())["index_first_read"]
    assert recorded["index_scan_max_count"] == 1_000_000
    sums = (out_ok / "SHA256SUMS").read_text().splitlines()
    inv = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in sums}
    assert "authorization.json" in inv and "matrix-result.json" in inv and "execution.json" in inv
    assert inv["authorization.json"] == hashlib.sha256(auth_path.read_bytes()).hexdigest()


def test_run_authorized_does_not_pass_when_swap_is_on_after_the_run(tmp_path, monkeypatch):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    now = datetime.now(UTC)
    monkeypatch.setattr(execute, "git_state", lambda r: {"head": "a" * 40, "dirty": False})
    monkeypatch.setattr(execute, "require_pin", lambda r: {"pin_matches": True})
    monkeypatch.setattr(execute, "verify_evidence", lambda r, s, repo: {"ok": True})
    fake_specs = [
        corpus.CaseSpec(cid, (), corpus.mini_cases()[0].target, 0, 0)
        for cid in execute.FROZEN_CASE_IDS
    ]

    class FakeIndependentExecutor:
        independent_measurement = True

    class PassingRunner:
        def __init__(self, spec, directory, diagnostic_index=False, executor=None):
            self.directory = directory

        def run(self, started=None):
            self.directory.mkdir(parents=True, exist_ok=True)
            return {"status": "passed", "failure": None}

    monkeypatch.setattr(execute, "CaseRunner", PassingRunner)
    swapped = _linux_facts(swap_total_bytes=1024**3, swap_devices=["/swapfile"])

    def run(name: str, after: dict) -> tuple[dict, Path]:
        output = tmp_path / name
        auth_path = tmp_path / f"{name}.json"
        auth_path.write_text(json.dumps(_auth_doc(output, head="a" * 40, now=now)))
        facts = iter([_linux_facts(), after])
        summary = execute.run_authorized(
            repository=repo_dir,
            review=repo_dir,
            snapshot=repo_dir,
            output=output,
            authorization_path=auth_path,
            cases_factory=lambda: fake_specs,
            guest_probe=lambda: next(facts),
            environ={},
            executor_factory=lambda d: FakeIndependentExecutor(),
        )
        return summary, output

    control, _ = run("out-clean", _linux_facts())
    assert control["status"] == "passed"
    summary, output = run("out-swapped", swapped)
    assert summary["status"] == "stopped"
    assert summary["guest_after_problems"] == ["swap is not disabled on the guest"]
    # The facts are still recorded, and every case that ran is still reported.
    recorded = json.loads((output / "matrix-result.json").read_text())
    assert recorded == summary
    assert recorded["guest_after"] == swapped and recorded["not_run"] == []


# ----- Linux peak memory: the worker's own, never the controller's -----

linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux accounting")
MIB = 1024**2
GATE_MIB = 512  # above the mini case's worker, below the bloated sizes used here

# Runs in its own interpreter so that bloating the "controller" cannot disturb other tests.
_CONTROLLER = """
import json, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import capacity_adapter, capacity_corpus, capacity_split

worker, directory, bloat_mib, gate_mib = sys.argv[2], Path(sys.argv[3]), *map(int, sys.argv[4:])
block = bytearray(b"x") * (bloat_mib * 1024**2)
del block
executor = capacity_split.WorkerExecutor(directory, worker_script=Path(worker))
gates = {**capacity_adapter.GATES, "worker_peak_rss_bytes": gate_mib * 1024**2}
result = capacity_adapter.CaseRunner(
    capacity_corpus.mini_cases(history_rows=20)[0], directory,
    diagnostic_index=True, gates=gates, executor=executor,
).run()
print(json.dumps(result))
"""

_BALLOON = "block = bytearray(b'x') * (600 * 1024**2)"


def _case_under_bloated_controller(tmp_path: Path, worker_body: str | None) -> dict:
    """One mini case, real runner and executor, after the controller has peaked at 900 MiB."""
    script = split.WORKER_SCRIPT
    if worker_body is not None:
        script = tmp_path / "wrapped_worker.py"
        script.write_text(
            f"import os, sys\nsys.path.insert(0, {str(SCRIPTS)!r})\n"
            f"import capacity_worker, qualify_sec_memory\nfrom pathlib import Path\n{worker_body}\n"
        )
    driver = tmp_path / "controller.py"
    driver.write_text(_CONTROLLER)
    command = [sys.executable, "-B", str(driver), str(SCRIPTS), str(script), str(tmp_path / "case")]
    done = subprocess.run(
        [*command, "900", str(GATE_MIB)], capture_output=True, text=True, check=True, timeout=600
    )
    return json.loads(done.stdout.splitlines()[-1])


@linux_only
def test_bloated_controller_does_not_count_against_a_small_worker(tmp_path):
    result = _case_under_bloated_controller(tmp_path, None)
    assert result["status"] == "passed", result
    assert result["controller_peak_rss_bytes"] > 900 * MIB
    assert 0 < result["worker_peak_rss_bytes"] < GATE_MIB * MIB
    final = result["measurement_final"]
    assert 0 < final["worker_os_peak_rss_bytes"] < GATE_MIB * MIB
    # Recorded for the evidence, inflated by the controller, and not gated.
    assert final["controller_wait4_maxrss_bytes"] > 900 * MIB


@linux_only
@pytest.mark.parametrize(
    ("worker_body", "case_fails_for_another_reason"),
    [
        # while working: the replies carry it
        (f"{_BALLOON}\ndel block\nraise SystemExit(capacity_worker.main())", False),
        # after the last reply: only the OS reading can see it
        (f"code = capacity_worker.main()\n{_BALLOON}\nraise SystemExit(code)", False),
        # dies before answering the first operation
        (
            f"def die(request):\n    {_BALLOON}\n    os._exit(3)\n"
            "capacity_worker.handle = die\nraise SystemExit(capacity_worker.main())",
            True,
        ),
    ],
    ids=["during-operations", "after-last-reply", "dies-before-replying"],
)
def test_bloated_worker_fails_with_its_own_peak(
    tmp_path, worker_body, case_fails_for_another_reason
):
    result = _case_under_bloated_controller(tmp_path, worker_body)
    assert result["status"] == "failed"
    assert result["gate_breaches"][0] == "worker_peak_rss_bytes", result
    # The worker's figure (600 MiB plus its baseline), not the controller's 900 MiB.
    assert 600 * MIB < result["worker_peak_rss_bytes"] < 900 * MIB
    assert (result["failure"] is not None) is case_fails_for_another_reason


@linux_only
def test_unreadable_vmhwm_cannot_pass(tmp_path, monkeypatch):
    status = tmp_path / "status"
    status.write_text("Name:\tpython\n")
    monkeypatch.setattr(qualify_sec_memory, "PROC_STATUS", status)
    with pytest.raises(RuntimeError, match="VmHWM"):
        qualify_sec_memory.process_memory()

    body = (
        f"qualify_sec_memory.PROC_STATUS = Path({str(status)!r})\n"
        "raise SystemExit(capacity_worker.main())"
    )
    result = _case_under_bloated_controller(tmp_path, body)
    assert result["status"] == "failed", result
    assert result["operations_completed"] == 0


@linux_only
def test_missing_supervisor_reading_fails_closed(tmp_path, monkeypatch):
    executor = split.WorkerExecutor(tmp_path / "exec", expected_source_root=REPO / "src")
    executor.start()
    read = executor._read_report
    monkeypatch.setattr(
        executor, "_read_report", lambda *a: [f for f in read(*a) if f[0] != "exit"]
    )
    final = executor.finish()
    assert "no exit reading" in final["error"]
    assert "worker_os_peak_rss_bytes" not in final
