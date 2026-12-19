# E5 — crash / process-termination qualification package

**Status: PREPARATION ONLY — NOT AUTHORIZED, NOT RUN. No process has been
terminated.** Binds to candidate commit
`d3a7d0161b7f942477110925ce937dfa81ce34e2` and harness digest
`5e1f071a0427011fca0285b014cc1fec1387b3dc0d74d9f4f9fbe189cef0da62`. Digests:
[`candidate-identity.json`](candidate-identity.json). E5 is a separate gate:
an E4 authorization can never authorize E5, and E5 is not run merely because
E4 passed. Execution needs independent review of this package and of the six
frozen cases at this exact harness, an owner decision on lane order (an E4
result or an explicit decision), and a separate owner-signed
`equitytrace-recovery-authorization-v1` document (see
[`e5-authorization-request-draft.md`](e5-authorization-request-draft.md)).

Governing documents at the candidate (unchanged by this package):
`docs/verification/v1-e5-authorization-package.md`,
`docs/verification/v1-qualification-checklist.md` (E5),
`docs/releases/v1.0-completion-spec.md`.

## 1. Harness identity

| Item | Value | Run-time check (`scripts/recovery_authorization.py::preflight`) |
|---|---|---|
| `harness_head` | `d3a7d0161b7f942477110925ce937dfa81ce34e2` | equals `git rev-parse HEAD`; tree clean with `--untracked-files=all`; Git unavailable means refuse |
| `harness_sha256` (`scripts/qualify_sec_recovery.py`) | `5e1f071a0427011fca0285b014cc1fec1387b3dc0d74d9f4f9fbe189cef0da62` | equals the SHA-256 of the file about to run |
| `production_sha` / `src_tree` | `240d3c0f8b4d04b9f1d667e73b16b15b445820ac` / `6d43cdbd5bd21d872a84a1bc7a3de5bf5a41f876` | exact; plus live `require_pin` (`uv.lock` `436ef02a…`, `pyproject.toml` `41beabe6…`, no untracked importable files) |
| `scripts/recovery_authorization.py` | sha256 `88cee108428e011be32143f4f00d51b6895c653c493bf43ec4f4b6148d5c9a96` | covered by `harness_head` |
| `scripts/sec_recovery_checks.py` | sha256 `f6a869e7c4f8f5bab1f7ec1a28842fc3719d4b2995b4e1a055625678647dd645` | covered by `harness_head`; also recorded per run in `environment.json` `source_sha256` |
| `scripts/sec_ingestion_synthetic.py` | sha256 `afb1ca22f14eaee9d17d29dee06e41bed27f21cda8a82fb96a74b24e3788f25a` | as above |

`harness_sha256` is the digest of the **LF** file, which is the Git blob.
On a Windows checkout with `core.autocrlf=true`, the working file hashes to
`58dcae38551d860a63c4b1aaa9e7f2b244dffeb03d84f49b1e17f11f6bdd3ab8`, and the
preflight would refuse it
([`evidence/…/10-…`](evidence/windows-host-2026-12-18/10-e5-plan-autocrlf-true-checkout.txt)).
E5 runs from a Linux checkout, and step 1 below makes the LF digest a checked
precondition.

### 1.1 Bytecode and runtime identity

The harness digest, the clean tree and the recorded `source_sha256` do not by
themselves prove that the imported code came from those source bytes. Ignored
`__pycache__/*.pyc` files are invisible to `git status`, and the production pin
deliberately exempts them (`scripts/capacity_code_pin.py:45-67`).
`PYTHONDONTWRITEBYTECODE=1` stops writes, not reads, and ordinary commands
(test collection, `python -I` helpers) create caches.

**Control: required for every Python invocation in this package**, including
the regression tests. Use the `fresh_pycache` and `check_no_bytecode`
functions defined in [`e4-package.md`](e4-package.md) §1.1: a new private
`PYTHONPYCACHEPREFIX` that does not exist yet, together with
`PYTHONDONTWRITEBYTECODE=1`, immediately before each command, and an absence
check for `__pycache__`/`.pyc` under `src`, `scripts`, `tests` and `.venv`
before and after each qualification invocation. `PYTHONPYCACHEPREFIX` is not
on the preflight's forbidden-environment list. The check names its
directories explicitly, and every named directory must exist. A missing
directory or a traversal error is an incomplete scan (exit 2), never success.
Each dependent command is chained with `&&` or placed inside an `if`, so a
failed check stops it.

**Coverage.** The E5 harness starts every child (`--worker`, `--verify`,
`--minimal-open`, `--retry`) as `[sys.executable, SCRIPT, …]` without `-I`
and with the inherited environment (`scripts/qualify_sec_recovery.py:350-356`).
The prefix therefore applies to the harness and all its children. Every
non-frozen module they import (checkout code, installed dependencies,
standard library) is compiled from source in memory, and nothing is written.

**Limitations.** Frozen modules compiled into the interpreter binary are
covered only by the interpreter identity: record `readlink -f .venv/bin/python`,
its sha256 and `.venv/bin/python -VV`. Installed dependencies, including
DuckDB's native extension, were hash-checked by `uv sync --locked` at install
time and are not re-hashed at run time, so use a `.venv` created fresh for
this checkout. Stronger technical enforcement would be a candidate code change
needing separate review and refreshed exact-SHA evidence.

**Ordering.** The qualification checkout (`~/et-e5`) is used only for §5
steps 1, 2 and 4. Regression tests (step 3) run in a separate clone.

## 2. Frozen cases

Three phases × two open sequences, in this exact order
(`recovery_authorization.FROZEN_CASES`, printed by `--plan`):

1. `before_commit-direct_index_first`
2. `before_commit-recovery_close_index_first`
3. `pre_or_during_commit-direct_index_first`
4. `pre_or_during_commit-recovery_close_index_first`
5. `after_ack-direct_index_first`
6. `after_ack-recovery_close_index_first`

Each case seeds a disposable synthetic DuckDB (2501 target facts, 17 facts per
unrelated issuer). It starts one worker, which waits at a cooperative
boundary, and terminates that worker at the case's phase. It then verifies all
five tables and columns, indexed against unfiltered-scan agreement, run
ID/status/counts, point-in-time behaviour, cross-issuer isolation,
reconciliation and retries. An acknowledgement race or missing phase coverage
is **INCONCLUSIVE**, never PASS (`plan()["ack_race"]`).

## 3. Bounded scope: what may be terminated

Owner decision of 2026-12-18 (#66): only the bounded, disposable test worker
processes inside the isolated environment may be targeted. Host, system and
unrelated processes may not be terminated, and nothing may be spent or
destructively changed.

**Isolated environment.** The dedicated, disposable Hyper-V Ubuntu guest
described in [`e4-package.md`](e4-package.md) §3, used from a **new** clone
directory at `d3a7d01…`, as the same unprivileged user `etqual` (`id -u` ≠ 0; `e4-package.md` §3.1.2), with no
`sudo`. E5 does not need the 4-GiB limit, but running inside that guest keeps
every process the harness touches inside a disposable VM. The run starts only
after the E4 evidence has been preserved outside the guest, or after an
explicit owner lane-order decision. **These are manual conditions** (§4.1 M2,
M3 and M4). The preflight does not check VM identity, the effective user or
lane order, and the validator does not enforce isolation.

**Bounded by the code at `d3a7d01…`** (confirmed by reading the code and by
searching `scripts/` and `src/` for `os.kill`, `signal.`, `psutil`, `killpg`,
`taskkill`, `.terminate()` and `.kill()`):

- The only termination call in the harness is `process.kill()` at
  `scripts/qualify_sec_recovery.py:483`. It sits in the
  `--execute-authorized` branch of `_run_matrix`, which `run()` enters only
  with a token minted by `preflight` for that exact output directory (checked
  in `run()` and again in `_run_matrix`).
- `process` is the `subprocess.Popen` handle returned by
  `child(directory, "worker")` (`:472`, defined at `:350`): the harness's own
  direct child, running `qualify_sec_recovery.py --worker --output <case dir>`.
  There is no PID lookup, no process-name matching and no signal to a process
  group. On Linux, `Popen.kill()` sends `SIGKILL` to that one PID.
- There is one termination per case and six in total. Timeouts never kill
  (`await_file` raises `TimeoutError` "no timeout kill is issued";
  `checked_wait` only waits).
- The E4 path terminates nothing (`capacity_split` leaves a non-replying
  worker running and reports it).
- If the unprivileged-user condition (§4.1 M3) is met, the kernel adds a
  further bound: the run cannot signal processes owned by other users or by
  root. That condition is verified manually, not by the harness.

**Verifiable after the run:** for each case, `termination.json` `pid` equals
the `pid` written by the worker itself in `ready.json`, `method` is
`process.kill`, and `exit_code` is `-9`. There are exactly six
`termination.json` files. The harness already refuses a case whose receipt
does not match (`verify_case`, `scripts/qualify_sec_recovery.py:318-334`:
method, non-zero exit, `pid` = `ready.json` `pid`, `case_id`, `run_id`). The
reviewer checks the files again independently.

**What the bounded-target claim rests on.** It rests on two things only: the
reviewed direct-child termination path (`scripts/qualify_sec_recovery.py:472-484`,
where `process = child(directory, "worker")` is followed by `process.kill()`
on that same `Popen` handle), and the six per-case receipts checked above.
Before and after `ps` listings (§5 step 4) are **context only**. A process can
start and exit between two snapshots, and an unrelated exit cannot be
attributed to the harness from snapshots. The listings are therefore not
evidence for or against any claim about which processes ended.

### 3.1 Optional continuous process-event evidence

This package makes no claim about every process termination in the guest. If
the owner wants such a claim, for example that nothing other than the six
workers was sent a terminating signal during the run, the following becomes a
precondition of the run and its criteria become PASS criteria. The owner
decides this when approving the request.

Setup, by the owner, before step 4. `sudo` is used for this setup only,
outside the qualification command; the package install needs the network
once and costs nothing:

```bash
sudo apt-get install -y auditd
sudo systemctl enable --now auditd
sudo auditctl -a always,exit -F arch=b64 -S kill,tkill,tgkill,pidfd_send_signal -k et-e5-signal
sudo auditctl -l | grep et-e5-signal                   # expected: the rule above
date -u +%Y-%m-%dT%H:%M:%SZ > ~/e5-window-start.txt    # immediately before step 4
```

This records every signal sent through those system calls by any process in
the guest, with the sender's pid and executable, the target pid (`a0`, in
hexadecimal in the raw record) and the signal (`a1`). Signals sent by the
kernel itself, such as the out-of-memory killer, are not system calls, so the
kernel log covers them instead.

After step 4:

```bash
date -u +%Y-%m-%dT%H:%M:%SZ > ~/e5-window-end.txt
sudo ausearch -k et-e5-signal -i > ~/e5-audit-signals.txt   # the rule exists only around the run
journalctl -k --since "$(cat ~/e5-window-start.txt)" --until "$(cat ~/e5-window-end.txt)" > ~/e5-kernel-log.txt
sudo auditctl -d always,exit -F arch=b64 -S kill,tkill,tgkill,pidfd_send_signal -k et-e5-signal
```

Criteria, when this option is used:

- the six `termination.json` pids each appear as the target of exactly one
  `kill` record with signal `SIGKILL`. All six records come from a single
  sender pid (the harness) whose `exe` is the interpreter recorded under
  §1.1, and whose parent is the operator's shell;
- no record from the harness or any of its children targets any other pid;
- every other record in the window comes from a process outside the harness
  and is listed and explained by the reviewer;
- `e5-kernel-log.txt` shows no out-of-memory kill during the window.

Stopping a user-space process-exit tracer would itself require signalling it,
which is why the daemon-based audit rule is preferred here.

## 4. Refusal checks

| # | Check | Who may run it | Status at `d3a7d01…` |
|---|---|---|---|
| R1 | `tests/test_sec_recovery_auth.py::test_real_cli_refuses_before_creating_output`: real CLI, no token, exit 2, output not created | anyone (the permitted non-owner evidence per #67) | **passed** on the Windows host ([`32`](evidence/windows-host-2026-12-18/32-e5-refusal-regression.txt)) |
| R2 | `--authorization` with any mode except `--execute-authorized` is rejected by argparse, exit 2 | anyone | **passed**: `--plan --authorization …` exits 2 ([`33`](evidence/windows-host-2026-12-18/33-e5-authorization-flag-rejected-outside-execute.txt)) |
| R3 | full authorization regression suite (placeholders, window, schema, statement, case order, output binding, environment, dirty tree, pin) | anyone | **passed**: `test_sec_recovery_auth.py` 66 tests, `test_sec_recovery_harness.py` 20, `test_e4_authorization_package.py` 2; 88 passed ([`34`](evidence/windows-host-2026-12-18/34-targeted-tests.txt)) |
| R4 | direct no-token smoke check: `--execute-authorized --output /tmp/e5-refuse-$$` must exit 2 and must not create the directory | **owner only, optional**, inside the guest | not run (not permitted to anyone else) |
| R5 | live preflight at invocation: every condition in the table of `docs/verification/v1-e5-authorization-package.md` §2 | part of the owner's invocation itself | — |

### 4.1 Manual conditions (not enforced by the validator)

**Terminology.** "Signed" means that the owner personally wrote the
authorization file and recorded the decision. The file has no cryptographic
signature. `recovery_authorization.preflight` checks the document's fields
against the live checkout, harness and environment
(`scripts/recovery_authorization.py:106-159, 182-247`). It does **not**
authenticate who wrote it, verify any signature, check VM identity or the
effective user, check lane order, or enforce isolation. Each condition below
has an explicit checklist step, and the run must not start until every step
is done and recorded.

| # | Condition | What the code does and does not check | Checklist step (who, when) | Record |
|---|---|---|---|---|
| M1 | Owner authentication and decision | `authorized_by` only has to be non-empty and not a placeholder (`:142-143`) | **Owner**, before the run: personally records the E5 decision on #60, naming the commit, the harness sha256 and the sha256 of the authorization file. **Operator**, immediately before step 4: `sha256sum <authorization>` must equal the recorded value; otherwise abort | decision link and sha256; after the run, `environment.json` `authorization.document_sha256` equals it |
| M2 | Guest identity | not checked | **Operator**, immediately before step 4: `systemd-detect-virt` = `microsoft`; `cat /etc/machine-id` and `sudo cat /sys/class/dmi/id/product_uuid` (read before the run, outside the qualification command) equal the values recorded for the dedicated VM in the E4 evidence. **Owner**, on the host: `Get-VM` shows that VM ID running | transcript |
| M3 | Unprivileged execution | not checked | **Operator**, immediately before step 4, in the shell that will run it: `id -u` ≠ 0; `test -z "${SUDO_USER:-}"`; the command is not prefixed with `sudo` | transcript |
| M4 | Lane order | not checked | **Owner**: records on #60 either that the E4 result has been accepted or an explicit decision to run E5 first. **Operator**: confirms that record before step 4 | decision link |
| M5 | Single use | the preflight refuses an output path that already exists (`:205`), but cannot detect a second run if that path was removed | **Operator**: never delete, rename or reuse an output directory. After the run, archive the output directory and the authorization file outside the guest, with their sha256. A second run needs a new authorization naming a new directory. **Reviewer**: confirms there is exactly one output directory for that authorization sha256 | archive listing with sha256 |

Stronger technical enforcement would be a candidate code change needing
separate review and refreshed exact-SHA evidence. Examples are a preflight
check of VM identity or effective user, document authentication, or a
persistent single-use ledger. None is proposed here.

## 5. Commands and expected outputs (inside the guest)

Steps 1–3 are normal-only preparation. Step 4 runs only under a valid,
separately signed authorization.

**Step 1 — exact checkout (LF), new directory.**

```bash
git clone https://github.com/ManpreetS2/EquityTrace ~/et-e5 && cd ~/et-e5
git config --get core.autocrlf || true                 # expected: no output (or "false"/"input")
git checkout --detach d3a7d0161b7f942477110925ce937dfa81ce34e2
test "$(git rev-parse HEAD)" = d3a7d0161b7f942477110925ce937dfa81ce34e2 && echo HEAD-OK
git status --porcelain --untracked-files=all          # expected: empty
sha256sum scripts/qualify_sec_recovery.py              # expected: 5e1f071a0427011fca0285b014cc1fec1387b3dc0d74d9f4f9fbe189cef0da62
id -u                                                  # expected: not 0
# define fresh_pycache and check_no_bytecode (e4-package.md §1.1) in this bash shell
check_no_bytecode src scripts tests && \
fresh_pycache && uv lock --check --offline && \
fresh_pycache && uv sync --all-groups --no-editable --locked && \
check_no_bytecode src scripts tests .venv && \
readlink -f .venv/bin/python && sha256sum "$(readlink -f .venv/bin/python)" && fresh_pycache && .venv/bin/python -VV \
  || echo "STOP: step 1 did not complete; see the output above"
env | grep -E '^(EQUITYTRACE_|FILINGEDGE_|PYTHONPATH=|PYTHONHOME=|PYTHONSTARTUP=|PYTHONINSPECT=)' || echo ENV-OK
```

**Step 2 — plan and normal-only self-check.**

```bash
check_no_bytecode src scripts tests .venv && fresh_pycache && \
.venv/bin/python scripts/qualify_sec_recovery.py --plan && \
fresh_pycache && .venv/bin/python scripts/qualify_sec_recovery.py --self-check \
  --output "$HOME/et-e5-selfcheck-$(date -u +%Y%m%dT%H%M%SZ)" && \
check_no_bytecode src scripts tests .venv \
  || echo "STOP: step 2 did not complete; see the output above"
```

Expected:

- `--plan`: identical to
  [`evidence/…/22-e5-plan.txt`](evidence/windows-host-2026-12-18/22-e5-plan.txt):
  `"termination_authorized": false`, `"requires_external_authorization": true`,
  `"executed": false`, `"cases": 6`, the six cases in §2 order,
  `"harness_sha256": "5e1f071a…cef0da62"`, `"max_window_days": 7`,
  `"refusal_exit_code": 2`, and the verbatim statement.
- `--self-check`: exit 0; `matrix.json` `status` `normal_controls_only`,
  `termination_executed` false, six cases each `passed`,
  `classification` `normal_exit_control`, `phase_coverage` false,
  `termination_executed` false; no `termination.json` anywhere;
  `environment.json` `harness_sha256` = `5e1f071a…`, `git.head` = `d3a7d01…`,
  `git.dirty` false, `termination_authorized` false, `authorization` null.
  Reference outputs from the Windows host:
  [`e5-self-check-matrix.json`](evidence/windows-host-2026-12-18/e5-self-check-matrix.json),
  [`e5-self-check-environment.json`](evidence/windows-host-2026-12-18/e5-self-check-environment.json).

**Step 3 — offline regression in the guest, in a separate clone.**

```bash
git clone https://github.com/ManpreetS2/EquityTrace ~/et-e5-regress && cd ~/et-e5-regress && \
git checkout --detach d3a7d0161b7f942477110925ce937dfa81ce34e2 && \
check_no_bytecode src scripts tests && fresh_pycache && uv sync --all-groups --no-editable --locked && \
check_no_bytecode src scripts tests .venv && fresh_pycache && uv run --no-sync pytest -p no:cacheprovider tests/test_sec_recovery_harness.py tests/test_sec_recovery_auth.py && \
check_no_bytecode src scripts tests .venv \
  || echo "STOP: regression tests did not complete or did not pass"
# expected: 86 passed; no "STOP" line
cd ~/et-e5
```

Optionally, the owner may run R4 here, in the regression clone and after
`fresh_pycache`, never in the qualification checkout.

**Step 4 — authorized crash execution (owner only, only with a valid signed
authorization).** As documented in
`docs/verification/v1-e5-authorization-package.md` §3. Before invoking it,
record a process listing for context only (§3):
`ps -eo pid,ppid,user,lstart,cmd > ~/e5-ps-before.txt`. If §3.1 is in force,
start its audit rule first.

```bash
if check_no_bytecode src scripts tests .venv && fresh_pycache; then
  .venv/bin/python scripts/qualify_sec_recovery.py \
    --execute-authorized \
    --output <ABSOLUTE_NEW_OUTPUT_DIRECTORY_NAMED_IN_THE_AUTHORIZATION> \
    --authorization <ABSOLUTE_PATH_OF_THE_SIGNED_AUTHORIZATION_OUTSIDE_THE_CHECKOUT_AND_OUTPUT>
  echo "exit=$?"
  check_no_bytecode src scripts tests .venv; echo "post-run scan exit=$?"   # must be 0
  if [ -e "$PYTHONPYCACHEPREFIX" ]; then echo "PREFIX-WRITTEN"; else echo "prefix still absent"; fi
else
  echo "STOP: bytecode precondition failed; step 4 was NOT invoked"
fi
ps -eo pid,ppid,user,lstart,cmd > ~/e5-ps-after.txt   # context only, not a criterion
```

## 6. Pass / inconclusive / fail criteria

**PASS** only if all of the following hold, and an independent reviewer then
accepts the evidence:

- exit 0;
- `matrix.json`: `status` `passed`, `termination_executed` true, six cases in
  §2 order, each `status` `passed` with `phase_coverage` true;
- each case has `termination.json` with `method` `process.kill`, `pid` equal
  to that case's `ready.json` `pid`, `exit_code` -9, and `case_id`/`run_id`
  matching `case.json`/`expected.json`; there are exactly six such files;
- each case has `verified.json` with `status` `passed`, and `retries.json`
  equal to `{"status": "passed", "rounds": ["identical", "changed"]}`;
- `environment.json`: `harness_sha256` = `5e1f071a…`, `git.head` = `d3a7d01…`,
  `git.dirty` false, `git.src_tree` = `6d43cdbd…`, `termination_authorized`
  true, `authorization.document_sha256` = `sha256sum` of the signed file,
  `authorization.production.pin_matches` true;
- `authorization.json` in the output equals the signed document, and its
  sha256 equals the value the owner recorded on #60 (§4.1 M1);
- the §4.1 checklist records M1–M5 as done immediately before the run, and
  there is exactly one output directory for this authorization;
- `check_no_bytecode src scripts tests .venv` exited 0 with a complete scan
  immediately before and after the run (`post-run scan exit=0`). The run's
  `PYTHONPYCACHEPREFIX` is still absent, and the interpreter identity is
  recorded;
- if the owner put §3.1 in force, every §3.1 criterion holds.

The `ps` listings are context only and are not a PASS criterion. The
bounded-target result rests on the reviewed direct-child path
(`scripts/qualify_sec_recovery.py:472-484`) and on the six receipts above.

**INCONCLUSIVE**: exit non-zero with `RecoveryMismatch` ("Acknowledgement race
leaves ambiguous-arm coverage incomplete") and `matrix.json` `status`
`INCONCLUSIVE`. This is the designed fail-closed safeguard. It is not a PASS,
and it may not be retried under the same authorization.

**FAIL**: any other non-zero exit after acceptance (a verification, retry or
minimal-open child failed, or a marker timed out; see `failure.json`). No retry.

**NOT RUN**: exit 2 with `AuthorizationRefused: …`. Nothing was created and no
worker was spawned. Report the refusal text. One authorization covers exactly
one invocation, so re-invoking needs the owner's explicit confirmation, and a
new document if any bound value changes.

## 7. Abort conditions

Stop **before** step 4 if any of these is true:

- the run would happen outside the dedicated disposable guest, as root, or with `sudo`;
- `git rev-parse HEAD` ≠ `d3a7d01…`, the tree is dirty, or `sha256sum scripts/qualify_sec_recovery.py` ≠ `5e1f071a…`;
- `check_no_bytecode src scripts tests .venv` returns non-zero (bytecode
  found, a directory missing, or the scan incomplete), `fresh_pycache` fails,
  or the qualification checkout was used for any command outside §5 steps 1, 2
  and 4;
- any manual condition M1–M5 (§4.1) has not been checked and recorded
  immediately before the invocation;
- step 2 or 3 deviates from the expected output;
- independent review of the six cases at this exact harness, or the owner's lane-order decision, is missing;
- the authorization is expired, not yet valid, longer than 7 days, names
  another output directory, sits inside the checkout or the output directory,
  or the output directory already exists;
- a forbidden environment variable is set;
- the guest is shared with any workload other than this qualification.

Abort **during** the run if the guest or host is paused, saved, checkpointed,
rebooted or put to sleep, or if anything other than the harness's own worker
appears to be affected. Preserve the output directory unchanged and report to
the owner. No retry.

## 8. Evidence to preserve (outside the repository)

The complete output directory: `authorization.json`, `environment.json`,
`matrix.json` and every per-case `case.json`, `ready.json`,
`commit_call_pending.json`, `commit_ack.json`, `termination.json`,
`expected.json`, `verified.json`, `retries.json`, the logs and
`synthetic.duckdb`. Also the step 1–3 transcripts, the before/after process
listings (context only), and, if §3.1 was in force, `e5-window-start.txt`,
`e5-window-end.txt`, `e5-audit-signals.txt` and `e5-kernel-log.txt`.
