# EquityTrace v1.0 — E5 Crash / Process-Termination Qualification Package

**Status:** **PREPARATION TEMPLATE — NOT AUTHORIZED.** Agents must never fill in, sign, or execute this package. Separate from E4 capacity qualification (`v1-e4-authorization-package.md`); an E4 authorization file can never authorize E5 (different schema and statement).
**v1.0.0:** released without E5 by owner decision (2026-12-25). E5 was never run. Keep this package for a later run.

`scripts/qualify_sec_recovery.py --execute-authorized` deliberately terminates synthetic qualification workers with `process.kill()` (six cases). It is gated by an external owner-signed authorization file, exactly like E4:

- `--execute-authorized` **requires** `--output <NEW_DIR>` **and** `--authorization <FILE>`.
- `scripts/recovery_authorization.py::preflight` checks every field below against what the process actually observes. Any missing, unreadable, invalid, stale, dirty, pin-mismatched, environment-polluted, or inside-checkout condition prints `AuthorizationRefused: …` to stderr and **exits `2` before `--output` is created and before any worker is spawned**. All problems found are reported together.
- `qualify_sec_recovery.run(..., execute_authorized=True)` itself refuses unless it is handed the token that `preflight` returns for that exact resolved output directory, so no code path reaches `process.kill()` without a checked authorization.
- `--authorization` is rejected (argparse exit `2`) with any mode other than `--execute-authorized`.

---

## 1. Safe Pre-Authorization Checks (`termination_authorized: false`)

Run on a disposable directory **outside** the checkout (`<NEW_DIR>` must not exist):

```bash
git status --porcelain                         # must be empty
git rev-parse HEAD                             # record exact <HARNESS_HEAD>
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_recovery.py --plan
# Verify: "termination_authorized": false, "requires_external_authorization": true,
#         "executed": false, "cases": 6, and record authorization.harness_sha256

PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_recovery.py \
  --self-check \
  --output /absolute/path/outside/repo/e5-selfcheck-$(date -u +%Y%m%dT%H%M%SZ)
```

Confirm `matrix.json` in the self-check output shows `"status": "normal_controls_only"` and `"termination_executed": false`. Neither `--plan` nor `--self-check` needs or accepts `--authorization`.

Refusal check. Agents must not invoke `--execute-authorized`, even without an authorization file; the permitted agent evidence is the existing automated regression `uv run pytest tests/test_sec_recovery_auth.py::test_real_cli_refuses_before_creating_output -q` (real CLI, no token, exit `2`, output directory not created).

**Owner-only (optional)** direct smoke check (must exit `2` and must not create the directory):

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_recovery.py \
  --execute-authorized --output /tmp/e5-refuse-$$; echo "exit=$?"; test ! -e /tmp/e5-refuse-$$
```

---

## 2. External Owner Authorization File (`equitytrace-recovery-authorization-v1`)

The owner writes this JSON **outside the checkout** (never committed). The object must contain exactly these keys — no more, no fewer:

```json
{
  "schema": "equitytrace-recovery-authorization-v1",
  "statement": "<EXACT STATEMENT BELOW, ONE LINE>",
  "harness_head": "<EXACT_40_HEX_LOWERCASE_GIT_HEAD>",
  "harness_sha256": "<SHA-256 OF scripts/qualify_sec_recovery.py AT THAT HEAD>",
  "production_sha": "5d783550aa2efa68e53c180794ee16f9ffb8516d",
  "src_tree": "4a242c2228831c2bc4e86fc064b8cd57c476ee84",
  "cases": [
    "before_commit-direct_index_first",
    "before_commit-recovery_close_index_first",
    "pre_or_during_commit-direct_index_first",
    "pre_or_during_commit-recovery_close_index_first",
    "after_ack-direct_index_first",
    "after_ack-recovery_close_index_first"
  ],
  "output_directory": "<ABSOLUTE NEW DIRECTORY OUTSIDE THE CHECKOUT>",
  "authorized_by": "<NAME / TICKET>",
  "authorized_at": "<ISO-8601 WITH TIMEZONE, e.g. 2026-12-12T09:00:00+00:00>",
  "expires_at": "<ISO-8601 WITH TIMEZONE, AT MOST 7 DAYS AFTER authorized_at>"
}
```

**Verbatim statement** (the `statement` value must equal this string exactly, including punctuation and spacing):

> I authorize exactly one invocation of qualify_sec_recovery.py --execute-authorized for the six frozen recovery cases, against the stated commit and harness, writing to the stated new directory. This authorizes deliberate process.kill() termination of the synthetic qualification worker in each case and of nothing else. No retry is authorized, and an acknowledgement race or missing phase coverage is INCONCLUSIVE, never a pass.

The same schema, statement, case list and current `harness_sha256` are printed under `"authorization"` by `--plan`.

### What `preflight` enforces (all fail closed, exit `2`)

| Check | Rule |
|---|---|
| File | `--authorization` given, readable, a JSON object with exactly the keys above, not inside the output directory |
| `schema` / `statement` | exact strings above |
| `harness_head` | 40 lowercase hex, equal to `git rev-parse HEAD`; the checkout must be clean (`git status --porcelain --untracked-files=all` empty; Git unavailable = refuse) |
| `harness_sha256` | 64 lowercase hex, equal to the SHA-256 of the `qualify_sec_recovery.py` file about to run |
| `production_sha` / `src_tree` | exact accepted production code (`5d78355`, see `scripts/capacity_code_pin.py`); the live `PINNED_TREES` check (`capacity_code_pin.require_pin`: `src/equitytrace` `4a242c22…`, `uv.lock` `02f16132…`, `pyproject.toml` `a2dd093e…`, no untracked importable files) must also pass |
| `cases` | exactly the six frozen cases, in the order above |
| `output_directory` | absolute, non-placeholder, resolves to the same path as `--output`, strictly outside the checkout, and does not exist yet |
| `authorized_by` | non-empty and not a placeholder (rejects `<`, `>`, and the words `OWNER`, `TODO`, `FILL` case-insensitively — same rule as E4) |
| `authorized_at` / `expires_at` | timezone-aware ISO-8601; `authorized_at <= now < expires_at`; window at most 7 days |
| Environment | no `EQUITYTRACE_*`, `FILINGEDGE_*`, `PYTHONPATH`, `PYTHONHOME`, `PYTHONSTARTUP`, `PYTHONINSPECT` (same list as E4; workers inherit this environment) |
| Platform | not native Windows: the venv launcher starts the worker as a child, so the killed pid would not be the worker's. Use Linux |

---

## 3. Authorized Crash Execution Command (Owner Only)

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_recovery.py \
  --execute-authorized \
  --output /absolute/path/outside/repo/e5-crash-run-01 \
  --authorization /absolute/path/outside/repo/e5-authorization.json
```

On acceptance the run writes `authorization.json` (the accepted document) and records its SHA-256, the checked Git state and the production pin in `environment.json`. Preserve all generated markers (`authorization.json`, `environment.json`, `ready.json`, `commit_call_pending.json`, `commit_ack.json`, `termination.json`, `expected.json`, `verified.json`, `retries.json`, `matrix.json`, and `synthetic.duckdb`) in the external evidence archive.

A non-zero exit after acceptance on `acknowledged_commit_race` / missing phase coverage is an intentional fail-closed ambiguity safeguard (`RecoveryMismatch`, matrix `INCONCLUSIVE`), not a silent retry trigger. One authorization covers one invocation; the output directory cannot be reused, so a second run needs a new file naming a new directory.

**Scope limit:** the checks run once, immediately before the output directory is created. They prove what was checked out and configured at that moment; they do not lock the checkout against concurrent modification during the run.
