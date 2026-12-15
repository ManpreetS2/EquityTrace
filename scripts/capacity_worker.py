"""WORKER process for capacity qualification. It runs production ingest and reconcile; nothing else.

Process roles (also documented in docs/audits/v1-e3-capacity-adapter.md):

* WORKER (this process): production `IngestionRepository.ingest_ticker`, `SecClient` HTTP decode,
  normalization, inserts, COMMIT, close, and `reconcile_run`. It also performs every database
  read the controller verifies (`read_state`, `digests`, `reconcile` via `capacity_reads`). The
  controller opens the database only once, before the worker starts, to create the schema and
  insert synthetic history; it does no reads or writes after that. It reads the operation's pinned
  response bytes from files the controller staged, so those bytes are in worker memory exactly as
  response bodies would be. Network is blocked for the whole process lifetime. Its RSS is the frozen
  "worker peak RSS" measurement, and nothing genuine is excluded from it.
* CONTROLLER: builds the pinned inputs (fixture generation), derives expected state with the
  independent oracle, compares it against the state the worker reads back between operations,
  applies the gates and writes evidence. Its memory is reported separately and added to the
  guest-level assessment; it is never hidden.

The worker never imports the oracle, corpus or evidence modules, and refuses to start if they are
loaded. Protocol: one JSON object per line on stdin, one JSON reply per line on stdout. Every
reply carries this process's pid and its own RSS/peak RSS so the controller can prove whose
memory it is reading. There is no retry and nothing here terminates any process.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
for entry in (str(SCRIPTS.parent / "src"), str(SCRIPTS)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

FORBIDDEN_MODULES = (
    "capacity_oracle",
    "capacity_corpus",
    "capacity_evidence",
    "capacity_adapter",
    "capacity_split",
    "capacity_execute",
    "qualify_sec_capacity",
)


def forbidden_loaded() -> list[str]:
    return [name for name in FORBIDDEN_MODULES if name in sys.modules]


def read_inputs(request: dict):
    from capacity_ingest import IngestInputs

    root = Path(request["inputs_dir"])
    archives = {}
    for name in request["archive_names"]:
        if name != Path(name).name or name in ("", ".", ".."):
            raise ValueError(f"Unsafe archive name: {name!r}")
        archives[name] = (root / "archives" / name).read_bytes()
    return IngestInputs(
        encoded=True,
        ticker=request["ticker"],
        cik=request["cik"],
        ticker_map=(root / "ticker-map.json").read_bytes(),
        primary=(root / "primary.json").read_bytes(),
        facts=(root / "facts.json").read_bytes(),
        archives=archives,
    )


def handle(request: dict) -> dict:
    import capacity_reads
    from capacity_ingest import run_ingest

    command = request["command"]
    if command == "ingest":
        inputs = read_inputs(request)
        return run_ingest(
            Path(request["database"]),
            Path(request["scratch"]),
            inputs,
            request["identity"],
            datetime.fromisoformat(request["at"]),
            request["rollback_batch"],
        )
    database = Path(request["database"])
    if command == "read_state":
        return {"state": capacity_reads.read_state(database, request["request"])}
    if command == "digests":
        return {"digests": capacity_reads.digests(database, tuple(request["tables"]))}
    if command == "reconcile":
        return {"reconciled": capacity_reads.reconcile_checked(database, request["identity"])}
    raise ValueError(f"Unknown command: {command!r}")


def reply(payload: dict, started: float) -> None:
    from qualify_sec_memory import process_memory

    current, peak = process_memory()
    payload.update(
        {
            "pid": os.getpid(),
            "rss_bytes": current,
            "peak_rss_bytes": peak,
            "seconds": time.perf_counter() - started,
            "forbidden_modules_loaded": forbidden_loaded(),
            "worker_role": "production-ingest-only",
        }
    )
    sys.stdout.write(json.dumps(payload, sort_keys=True) + "\n")
    sys.stdout.flush()


def main() -> int:
    from capacity_transport import network_blocked

    if forbidden_loaded():
        print(f"Worker must not load {forbidden_loaded()}", file=sys.stderr)
        return 3
    with network_blocked():
        for line in sys.stdin:
            started = time.perf_counter()
            try:
                request = json.loads(line)
            except ValueError as error:
                reply(
                    {
                        "ok": False,
                        "command": None,
                        "error_type": type(error).__name__,
                        "error": f"Malformed request JSON: {error}",
                    },
                    started,
                )
                continue
            if not isinstance(request, dict):
                reply(
                    {
                        "ok": False,
                        "command": None,
                        "error_type": "ValueError",
                        "error": "Request must be a JSON object",
                    },
                    started,
                )
                continue
            if request.get("command") == "shutdown":
                reply({"ok": True, "command": "shutdown"}, started)
                return 0
            if request.get("command") == "hello":
                import equitytrace

                reply(
                    {
                        "ok": True,
                        "command": "hello",
                        "platform": sys.platform,
                        "equitytrace_file": str(Path(equitytrace.__file__).resolve()),
                        "python": sys.version.split()[0],
                    },
                    started,
                )
                continue
            try:
                result = handle(request)
                reply({"ok": True, "command": request["command"], **result}, started)
            except Exception as error:  # reported, never retried
                reply(
                    {
                        "ok": False,
                        "command": request.get("command"),
                        "error_type": type(error).__name__,
                        "error": str(error),
                    },
                    started,
                )
    return 0  # controller closed the pipe


if __name__ == "__main__":
    raise SystemExit(main())
