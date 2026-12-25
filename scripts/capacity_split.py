"""Controller side of the worker/controller split.

`WorkerExecutor` starts one WORKER process per case (`capacity_worker.py`) and talks to it over
JSON lines. The controller opens the case database only once, before the worker starts, to
create the schema and insert the synthetic history; it does no database reads or writes after
that. Every database operation from then on runs in the worker (`ingest`, reopen, indexed
lookup, digests, selective per-issuer reads, PIT counts, and `reconcile_run`); this controller
stages the pinned input bytes, derives the independent expected state via `capacity_oracle`,
compares returned digests/counts against it, and applies the gates. See `capacity_reads.py` and
`capacity_worker.py` for the measurement ruling.

Measurement rules (every one fails closed):

* Each worker reply must carry the worker's own pid, equal to the pid this controller started,
  and positive integer RSS and peak RSS. A reply from any other process, a missing reading or a
  non-integer reading fails the case.
* On POSIX the OS's own accounting of the worker (`wait4` rusage `ru_maxrss`) is taken after it
  exits. That reading is mandatory there and is folded into the peak.
* On Linux `ru_maxrss` survives `exec`, so it must not come from the controller's own child. The
  worker is started by the small `capacity_supervise.py`, which takes the `wait4` reading that
  counts. The controller's `wait4` value includes its own high-water mark; it is recorded as
  `controller_wait4_maxrss_bytes` and never gated. Replies carry the worker's `VmHWM`.
* The worker reports which forbidden modules (oracle, corpus, evidence, adapter) it has loaded;
  any is a failure, so the worker's memory cannot be the oracle's.
* Controller RSS is recorded beside the worker's and added to the guest-level upper bound; it is
  never subtracted from or hidden in anything.

A worker that does not answer within the operation limit is a failure. It is NOT terminated: the
controller records its pid, closes the pipe (an idle worker then exits on its own) and stops.
No retries.
"""

from __future__ import annotations

import contextlib
import gzip
import json
import os
import queue
import select
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from capacity_adapter import QualificationFailure, valid_bytes
from capacity_ingest import IngestInputs
from qualify_sec_memory import process_memory

SCRIPTS = Path(__file__).resolve().parent
WORKER_SCRIPT = SCRIPTS / "capacity_worker.py"
SUPERVISOR_SCRIPT = SCRIPTS / "capacity_supervise.py"
STRIPPED_ENV_PREFIXES = (
    "EQUITYTRACE_",
    "FILINGEDGE_",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "NO_PROXY",
)
EOF_MARKER = object()


STRIPPED_ENV_NAMES = frozenset({"PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONINSPECT"})


class WorkerFailure(QualificationFailure):
    """The worker did not behave as a worker, or its measurements cannot be trusted."""


def encode(body: bytes) -> bytes:
    return gzip.compress(body, compresslevel=1, mtime=0)


def worker_environment() -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(STRIPPED_ENV_PREFIXES)
        and key.upper() not in STRIPPED_ENV_NAMES
    }
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    return env


class WorkerExecutor:
    scope = "separate_worker_process"
    independent_measurement = True

    def __init__(
        self,
        directory: Path,
        *,
        operation_timeout: float = 300.0,
        startup_timeout: float = 120.0,
        exit_timeout: float = 60.0,
        python: str = sys.executable,
        worker_script: Path = WORKER_SCRIPT,
        expected_source_root: Path | None = None,
    ) -> None:
        self.expected_source_root = expected_source_root
        self.directory = directory
        self.operation_timeout = operation_timeout
        self.startup_timeout = startup_timeout
        self.exit_timeout = exit_timeout
        self.python = python
        self.worker_script = worker_script
        self.proc: subprocess.Popen | None = None
        self.pid: int | None = None
        self.last: dict | None = None
        self.finished: dict | None = None
        self._lines: queue.Queue = queue.Queue()
        self._staged = 0
        self._stderr = None
        self._timed_out = False
        self.supervised = sys.platform.startswith("linux")
        self._report_fd: int | None = None
        self._report = b""

    @property
    def database_path(self) -> Path:
        return self.directory / "case.duckdb"

    # ----- process and protocol -----
    def start(self) -> dict:
        if self.proc is not None:
            raise WorkerFailure("Worker already started")
        self.directory.mkdir(parents=True, exist_ok=True)
        self._stderr = open(self.directory / "worker.stderr.log", "xb")  # noqa: SIM115
        # -I ignores PYTHONDONTWRITEBYTECODE, so -B is what keeps the worker from writing .pyc
        # files into the checkout's src tree.
        command = [self.python, "-I", "-B", str(self.worker_script)]
        report_write = None
        try:
            if self.supervised:
                self._report_fd, report_write = os.pipe()
                command[3:3] = [str(SUPERVISOR_SCRIPT), str(report_write)]
            self.proc = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=self._stderr,
                cwd=self.directory,
                env=worker_environment(),
                pass_fds=() if report_write is None else (report_write,),
            )
        except BaseException:
            self._close_stderr()
            self._close_report()
            raise
        finally:
            if report_write is not None:
                os.close(report_write)
        self.pid = None if self.supervised else self.proc.pid
        threading.Thread(target=self._pump, daemon=True).start()
        try:
            if self.supervised:
                self.pid = self._supervised_pid()
            hello = self._call({"command": "hello"}, self.startup_timeout)
            if hello.get("worker_role") != "production-ingest-only":
                raise WorkerFailure(f"Unexpected worker role: {hello.get('worker_role')!r}")
            if self.expected_source_root is not None:
                loaded = Path(str(hello.get("equitytrace_file"))).resolve()
                root = self.expected_source_root.resolve()
                if root not in loaded.parents:
                    raise WorkerFailure(
                        f"Worker imported equitytrace from {loaded}, not from this checkout "
                        f"({root})"
                    )
        except BaseException:
            # BaseException, as on the spawn path: a KeyboardInterrupt during the handshake must
            # also release the pipe and the stderr handle before it propagates.
            if self.proc.stdin is not None:
                with contextlib.suppress(OSError):
                    self.proc.stdin.close()
            # The child holds its own copy of the descriptor; release the controller's now so a
            # failed handshake leaks no file handle even if finish() is never called.
            self._close_stderr()
            raise
        return hello

    def _close_stderr(self) -> None:
        if self._stderr is not None:
            with contextlib.suppress(OSError):
                self._stderr.close()

    # ----- supervisor reports (Linux) -----
    def _read_report(self, lines: int, timeout: float) -> list[list[str]]:
        """Up to `lines` report lines; fewer if the supervisor closes or `timeout` passes."""
        deadline = time.monotonic() + timeout
        while self._report_fd is not None and self._report.count(b"\n") < lines:
            wait = max(0.0, deadline - time.monotonic())
            if not select.select([self._report_fd], [], [], wait)[0]:
                break
            chunk = os.read(self._report_fd, 4096)
            if not chunk:
                break
            self._report += chunk
        return [line.split() for line in self._report.decode().split("\n")[:-1]]

    def _supervised_pid(self) -> int:
        for fields in self._read_report(1, self.startup_timeout):
            if len(fields) == 2 and fields[0] == "pid":
                return int(fields[1])
        raise WorkerFailure("Worker supervisor did not report the worker's pid")

    def _close_report(self) -> None:
        if self._report_fd is not None:
            with contextlib.suppress(OSError):
                os.close(self._report_fd)
            self._report_fd = None

    def _pump(self) -> None:
        assert self.proc is not None and self.proc.stdout is not None
        for line in self.proc.stdout:
            self._lines.put(line)
        self._lines.put(EOF_MARKER)

    def _call(self, request: dict, timeout: float) -> dict:
        if self._timed_out:
            raise WorkerFailure("Worker already timed out; refusing further commands")
        if self.proc is None or self.proc.stdin is None or self.proc.stdin.closed:
            raise WorkerFailure("Worker is not running")
        expected_command = request.get("command")
        try:
            self.proc.stdin.write((json.dumps(request, sort_keys=True) + "\n").encode())
            self.proc.stdin.flush()
        except OSError as error:
            raise WorkerFailure(f"Cannot send to worker pid {self.pid}: {error}") from error
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty:
            self._timed_out = True
            with contextlib.suppress(OSError):
                self.proc.stdin.close()
            raise WorkerFailure(
                f"Worker pid {self.pid} gave no reply within {timeout:.0f}s; it was NOT terminated "
                "(operator decision); the pipe is closed and nothing is retried"
            ) from None
        if line is EOF_MARKER:
            raise WorkerFailure(f"Worker pid {self.pid} closed its output unexpectedly")
        try:
            reply = json.loads(line)
        except ValueError as error:
            raise WorkerFailure(f"Unreadable worker reply: {line[:200]!r}") from error
        return self._validate(reply, expected_command=expected_command)

    def _validate(self, reply: object, *, expected_command: object = None) -> dict:
        if not isinstance(reply, dict):
            raise WorkerFailure("Worker reply is not an object")
        if expected_command is not None and reply.get("command") != expected_command:
            raise WorkerFailure(
                f"Worker reply command {reply.get('command')!r} != expected {expected_command!r}"
            )
        if reply.get("pid") != self.pid:
            raise WorkerFailure(
                f"Reply came from pid {reply.get('pid')!r}, not the worker this controller "
                f"started ({self.pid})"
            )
        if reply.get("pid") == os.getpid():
            raise WorkerFailure("Worker and controller are the same process")
        loaded = reply.get("forbidden_modules_loaded")
        if loaded != []:
            raise WorkerFailure(f"Worker holds controller-only modules: {loaded!r}")
        for key in ("rss_bytes", "peak_rss_bytes"):
            if not valid_bytes(reply.get(key)):
                raise WorkerFailure(
                    f"Worker reading {key} is missing or invalid: {reply.get(key)!r}"
                )
        if not isinstance(reply.get("seconds"), (int, float)) or isinstance(
            reply.get("seconds"), bool
        ):
            raise WorkerFailure("Worker did not report an operation duration")
        self.last = reply
        if reply.get("ok") is not True:
            raise WorkerFailure(
                f"Worker {reply.get('command')} failed: {reply.get('error_type')}: "
                f"{reply.get('error')}"
            )
        return reply

    # ----- executor interface -----
    def _stage(self, inputs: IngestInputs) -> Path:
        self._staged += 1
        root = self.directory / f"inputs-{self._staged:04d}"
        (root / "archives").mkdir(parents=True)
        # Bodies are staged already gzip-encoded, as a network response arrives, so the worker
        # holds only the encoded bytes and httpx still decodes them (same bytes the in-process
        # transport would produce).
        (root / "ticker-map.json").write_bytes(encode(inputs.ticker_map))
        (root / "primary.json").write_bytes(encode(inputs.primary))
        (root / "facts.json").write_bytes(encode(inputs.facts))
        for name, body in inputs.archives.items():
            if name != Path(name).name or name in ("", ".", ".."):
                raise WorkerFailure(f"Unsafe archive name: {name!r}")
            (root / "archives" / name).write_bytes(encode(body))
        return root

    def ingest(
        self, inputs: IngestInputs, identity: str, at: datetime, rollback_batch: int | None
    ) -> dict:
        if self.proc is None:
            self.start()
        root = self._stage(inputs)
        try:
            reply = self._call(
                {
                    "command": "ingest",
                    "database": str(self.database_path),
                    "scratch": str(self.directory),
                    "inputs_dir": str(root),
                    "archive_names": sorted(inputs.archives),
                    "ticker": inputs.ticker,
                    "cik": inputs.cik,
                    "identity": identity,
                    "at": at.isoformat(),
                    "rollback_batch": rollback_batch,
                },
                self.operation_timeout,
            )
        finally:
            shutil.rmtree(root, ignore_errors=True)  # staged copies of pinned bytes only
        return {"status": reply["status"], "message": reply.get("message", "")}

    def _database_call(self, request: dict) -> dict:
        if self.proc is None:
            self.start()
        return self._call({**request, "database": str(self.database_path)}, self.operation_timeout)

    def read_state(self, request: dict) -> dict:
        return self._database_call({"command": "read_state", "request": request})["state"]

    def digests(self, tables: tuple[str, ...]) -> dict:
        return self._database_call({"command": "digests", "tables": list(tables)})["digests"]

    def reconcile_checked(self, identity: str) -> dict:
        return self._database_call({"command": "reconcile", "identity": identity})["reconciled"]

    def measure(self) -> dict:
        rss, peak = process_memory()
        last = self.last or {}
        return {
            "worker_pid": last.get("pid"),
            "worker_rss_bytes": last.get("rss_bytes"),
            "worker_peak_rss_bytes": last.get("peak_rss_bytes"),
            "controller_pid": os.getpid(),
            "controller_rss_bytes": rss,
            "controller_peak_rss_bytes": peak,
        }

    def finish(self) -> dict:
        """Shut the worker down cleanly and take the OS's own accounting of it."""
        if self.finished is not None:
            return self.finished
        result: dict = {"scope": self.scope, "worker_pid": self.pid}
        if self.proc is None:
            result.update(error="worker never started", os_peak_expected=False)
            self.finished = result
            return result
        problems = []
        if self._timed_out:
            problems.append(f"Worker pid {self.pid} timed out earlier; skipped shutdown handshake")
        elif self.proc.stdin is not None and not self.proc.stdin.closed:
            try:
                self._call({"command": "shutdown"}, self.exit_timeout)
            except WorkerFailure as error:
                problems.append(str(error))
        if self.proc.stdin is not None:
            with contextlib.suppress(OSError):
                self.proc.stdin.close()
        posix = hasattr(os, "wait4")
        result["os_peak_expected"] = posix
        deadline = time.monotonic() + self.exit_timeout
        status = None
        while time.monotonic() < deadline:
            if posix:
                try:
                    done, raw, usage = os.wait4(self.proc.pid, os.WNOHANG)
                except ChildProcessError:
                    status = self.proc.returncode if self.proc.returncode is not None else -1
                    problems.append(f"Worker pid {self.pid} could not be reaped via wait4")
                    break
                if done:
                    status = os.waitstatus_to_exitcode(raw)
                    self.proc.returncode = status
                    peak = usage.ru_maxrss if sys.platform == "darwin" else usage.ru_maxrss * 1024
                    if self.supervised:
                        result["controller_wait4_maxrss_bytes"] = peak
                    else:
                        result["worker_os_peak_rss_bytes"] = peak
                    break
            else:
                if self.proc.poll() is not None:
                    status = self.proc.returncode
                    break
            time.sleep(0.05)
        if status is not None and self.supervised:
            # The supervisor's status says only that something failed; take the worker's own.
            exits = [f for f in self._read_report(2, self.exit_timeout) if f[:1] == ["exit"]]
            if exits:
                status = int(exits[0][1])
                result["worker_os_peak_rss_bytes"] = int(exits[0][2]) * 1024
            else:
                problems.append(f"Worker supervisor reported no exit reading for pid {self.pid}")
            self._close_report()
        if status is None:
            problems.append(f"Worker pid {self.pid} did not exit; it was NOT terminated")
        elif status != 0:
            problems.append(f"Worker exited with status {status}")
        result["worker_exit_code"] = status
        if status is not None:
            self._close_stderr()
        if problems:
            result["error"] = "; ".join(problems)
        self.finished = result
        return result
