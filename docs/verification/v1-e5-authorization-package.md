# EquityTrace v1.0 — E5 Crash / Process-Termination Qualification Package

**Status:** **PREPARATION PACKAGE — NOT AUTHORIZED.** Separate from E4 capacity qualification (`v1-e4-authorization-package.md`).
> **CRITICAL OPERATOR WARNING:** Unlike E4 (`scripts/qualify_sec_capacity.py`), `scripts/qualify_sec_recovery.py --execute-authorized` does **NOT** require an external `--authorization` JSON file on the CLI — passing `--execute-authorized --output <DIR>` immediately executes real OS worker process termination (`process.kill()` across the 6 cases). Run `--plan` and `--self-check` ONLY unless the owner explicitly signs and authorizes E5 execution below.

---

## 1. Safe Pre-Authorization Checks (`termination_authorized: false`)

Run on a disposable directory **outside** the checkout (`<NEW_DIR>` must not exist):

```bash
git status --porcelain
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_recovery.py --plan
# Verify: "termination_authorized": false, "executed": false, "cases": 6

PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_recovery.py \
  --self-check \
  --output /absolute/path/outside/repo/e5-selfcheck-$(date -u +%Y%m%dT%H%M%SZ)
```

Confirm `matrix.json` in the self-check output shows `"status": "normal_controls_only"` and `"termination_executed": false`.

---

## 2. Explicit Owner Authorization Record Required Before `--execute-authorized`

Owner must record the following explicit authorization externally (or in a separate reviewed release-gate ticket) prior to running `--execute-authorized`:

- **Target Repository & Commit (`HEAD`):** `<EXACT_40_HEX_GIT_HEAD>` (with `PINNED_TREES` verified: `src/equitytrace` `6d43cdbd5bd21d872a84a1bc7a3de5bf5a41f876`, `uv.lock` `436ef02a...`, `pyproject.toml` `41beabe6...`)
- **Statement:**
  > I separately authorize one invocation of `scripts/qualify_sec_recovery.py --execute-authorized` against commit `<EXACT_40_HEX_GIT_HEAD>` writing to new external directory `<OUTPUT_DIR>`. This authorizes deliberate worker `process.kill()` termination across the six cases (`before_commit`, `pre_or_during_commit`, `after_ack` × `direct_index_first`, `recovery_close_index_first`). Ambiguous ACK races remain `INCONCLUSIVE`, never a pass.
- **Authorized by / Timestamp:** `<OWNER_NAME>` · `<ISO-8601 UTC>`

---

## 3. Authorized Crash Execution Command (Owner Only)

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_recovery.py \
  --execute-authorized \
  --output /absolute/path/outside/repo/e5-crash-run-01
```

Preserve all generated markers (`ready.json`, `commit_call_pending.json`, `commit_ack.json`, `termination.json`, `expected.json`, `verified.json`, `matrix.json`, and `synthetic.duckdb`) in the external evidence archive. Note: exit non-zero on `acknowledged_commit_race` is an intentional fail-closed ambiguity safeguard (`RecoveryMismatch`), not a silent retry trigger.
