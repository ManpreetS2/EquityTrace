"""Linux only: a tiny parent that takes a clean OS memory reading of the capacity worker.

Linux carries `ru_maxrss` across `exec`, so a worker started directly by the controller reports at
least the controller's own high-water mark. This process stays small and forks the worker, so its
`wait4` reading covers the worker's whole life (including anything after its last reply, or a death
before any reply) and nothing of the controller's.

The worker keeps this process's stdin and stdout, so the protocol is unchanged. Reports go to the
separate descriptor the controller passed in: "pid <worker pid>", then
"exit <exit code> <ru_maxrss KiB>". Nothing here terminates or retries anything.

usage: capacity_supervise.py REPORT_FD WORKER_SCRIPT
"""

from __future__ import annotations

import os
import sys


def main() -> None:
    report, worker = int(sys.argv[1]), sys.argv[2]
    pid = os.fork()
    if pid == 0:
        try:
            os.close(report)
            os.execv(sys.executable, [sys.executable, "-I", "-B", worker])
        finally:
            os._exit(127)  # only reached if exec failed
    # Only the worker may hold the protocol pipes, so the controller sees EOF when it dies.
    os.close(0)
    os.close(1)
    os.write(report, f"pid {pid}\n".encode())
    _, status, usage = os.wait4(pid, 0)
    code = os.waitstatus_to_exitcode(status)
    os.write(report, f"exit {code} {usage.ru_maxrss}\n".encode())
    os._exit(0 if code == 0 else 1)


if __name__ == "__main__":
    main()
