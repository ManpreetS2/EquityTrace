# E5 — crash-qualification readiness review and authorization packet

> **Newest pin (2026-12-26, EquityTrace #127 plus the certifi security update): `7b850a07c762fe8591e03c55fcee7dae636c702f`, `src/equitytrace` tree `a9420345dd69cf17ee2903d2e751be0ebe089ce4`.** It is the v1.1.0 code, approved by the owner on 2026-12-26. The accepted E4 result still covers v1.0.0 only (pin `5d78355`). It replaces every older pin named below, including `63368ae`, `5d78355`, `e0db6bc` and `0d77ac3`. The older text is kept as history.
>
> **Superseded by the `0d77ac3` re-pin (2026-12-20, EquityTrace #59).** This review is preserved as historical evidence. The production pin it names
> (E2 repair `240d3c0`, `src_tree` `6d43cdbd5bd21d872a84a1bc7a3de5bf5a41f876`) is the first pin. The pin after it was `0d77ac3b23e89af010eacf56a890edf40761676a`
> (E2 repair plus the batched filings insert) with `src_tree` `a2bb5a618064d93d57acd1efd527e26f931dfbbb`. Wherever this document says `240d3c0` or
> `6d43cdb…` as the pin, or `0d77ac3`, read the newest pin above; a crash campaign must be bound to `7b850a0`. Crash execution remains NOT RUN and NOT AUTHORIZED.


**Status: NORMAL CONTROLS ONLY. Crash execution NOT RUN and NOT AUTHORIZED.**
No process was terminated, no `--execute-authorized` mode was invoked, and no capacity run occurred.

Reviewed base: `5d26ab024c936592ec4594cfa0794ce4920e5a08` (PR #38). Harness paths reviewed:
`scripts/qualify_sec_recovery.py`, `scripts/sec_recovery_checks.py`,
`scripts/sec_ingestion_synthetic.py`, `tests/test_sec_recovery_harness.py`, checked against
`docs/releases/v1.0-readiness.md` and `docs/audits/v1-pr35-crash-gate-readiness.md`.
Production SEC code under `src/equitytrace/sec/**` and the ingestion repository were read, not changed.

A passing normal-exit control is **not** a crash certification. It proves the harness and oracles
operate; it does not show that any state survives an interrupted process.

## 1. What was run (non-destructive only)

| Command | Result |
| --- | --- |
| `uv run python scripts/qualify_sec_recovery.py --plan` | Printed the plan; `termination_authorized=false`, `executed=false`, 6 cases |
| `uv run python scripts/qualify_sec_recovery.py --self-check --output <new dir outside the repo>` | Exit 0; `matrix.json` status `normal_controls_only`, 6/6 cases `passed`, `termination_executed=false` everywhere |
| `uv run pytest tests/test_sec_recovery_harness.py` | All pass (19 existing + 1 added in this review) |
| `ruff check` / `ruff format --check` on the changed files | Clean |

Host: macOS arm64, CPython 3.12.13, DuckDB 1.5.5, uv 0.12.1. The earlier readiness evidence was
Windows. A normal control on this host says nothing about the platform a crash campaign must use
(section 5). The self-check output directory is retained outside the repository and is not committed.

## 2. Independent verification of the self-check artifacts

I did not rely on the harness verdict. I re-read the preserved artifacts of all six cases with a
separate script (read-only). Findings:

* **Phase markers.** Each case has exactly `ready`, `commit_call_pending` and `commit_ack` markers,
  one worker PID, distinct ordinals, and `case_id`/`run_id` equal to `case.json` and `expected.json`.
  Ordinal order is `pending < ack < ready` for `after_ack` and `ready < pending < ack` for the other
  two arms, as the protocol requires. In a normal exit all three markers exist in every arm; that is
  expected, because the worker is allowed to continue past the held boundary.
* **Old/new oracles.** `expected.json` holds both states for every case. Both cover all five tables
  (`issuers`, `securities`, `filings`, `financial_facts`, `ingestion_runs`) plus 17 probe views. The old
  state has 4 securities and the new state 5 (`SYNTH.B` is added, `SYNTH.A` is retained). Fact rows are
  2,518 in both (2,501 target plus 17 unrelated). `ingestion_runs` has 3 rows in both: the old state's
  candidate row is `running` and the new state's is `success`, so the status difference is part of the
  digest.
* **Index-first plans.** In all six cases the first data SELECT was the profiled
  `SELECT * FROM financial_facts WHERE cik = ?`, its profile contains an `Index Scan` on
  `synthetic.main.financial_facts`, and it returned 2,501 rows. This ran after the diagnostic
  `index_scan_max_count=1000000` setting, which the harness records and which is not a production tuning claim.
* **Scan agreement.** The index-first probe digests equal the independent scan-derived digests
  (`index-first.json == scan-probes.json`) in all six cases, over 17 probes. The full-table scans have no
  index node in their profiles.
* **Retries.** `retries.json` is `passed` for all six, with identical and changed rounds.
* **Cross-issuer isolation and PIT.** The `other_*` probes are compared between old and new before the
  state is written, and the recovered state is an exact whole-state match. PIT probes (`pit_before`,
  `pit_old_at`, `pit_new_at`) are part of every digest.
* **No termination.** No `termination.json` exists in any case, every `verified.json` has
  `termination_executed=false`, and no log mentions a kill.

## 3. Findings and gaps

None of these change the verdict that the harness is fit for normal controls. Items 1 to 3 limit what
the controls prove; 4 and 5 affect how the future campaign should be read.

1. **Normal controls only exercise the "new" outcome.** All six recovered `new`, including the
   `before_commit` arm, because the worker was allowed to finish. The "old" outcome and the
   `classify_phase` path are covered only by the in-process pre-COMMIT unwind test and by unit tests
   that feed hand-made markers. The real classifier-to-verifier chain runs for the first time in an
   authorized campaign.
2. **`verify_case(normal_exit=True)` skips `classify_phase`.** The normal path hard-codes
   `normal_exit_control` and `["new"]`. This is intended, but it means marker ordering is checked
   only in the crash path. The independent marker check in section 2 is the substitute evidence.
3. **The call-adjacent arm will probably end INCONCLUSIVE.** After `commit_call_pending` appears, the
   controller issues `process.kill()`. The commit of a few thousand rows is short, so the
   acknowledgement often exists first. The harness classifies that as
   `acknowledged_commit_race` with `phase_coverage=false`, and `run()` then raises after writing
   `matrix.json` as `INCONCLUSIVE`. That is correct, honest behavior and must be read as "not covered",
   not as a failure of the product. There is deliberately no retry loop.
4. **Provenance gap, fixed in this change.** `environment.json` recorded per-file hashes but not the
   git commit or whether the tree was dirty. A campaign could therefore not prove which commit it
   ran. `git_provenance()` now records `head`, `dirty` and up to 50 `dirty_paths` and never fails a run
   (values are `null` if git is unavailable). The packet below requires a clean tree and a recorded head
   equal to the pinned repair SHA. A test covers it. No behavior of plan, self-check or the
   termination path changed.
5. **The candidate must carry the production reconciliation guard.** `reconcile_run` and
   `reconcile_interrupted_runs` already raise `IngestionOutcomeUnknown` on contradictory or ambiguous
   views at the reviewed base (`src/equitytrace/repositories/ingestion.py`). The harness's retry stage
   calls `reconcile_run`, so a campaign against a candidate without that guard would not be meaningful.
   The pinned production code was the accepted E2 repair `240d3c0` at review time (now `0d77ac3`, see the banner above), not `5d26ab0`. If the production owner
   changes ingestion or reconciliation, the whole campaign is re-pinned.

## 4. Preconditions checklist (all must hold before any authorization request)

1. The repaired production candidate is frozen: the current pin `0d77ac3b23e89af010eacf56a890edf40761676a` (accepted E2 repair PR #42 `240d3c0` plus the batched filings insert), whose
   `src/equitytrace` tree id is `a2bb5a618064d93d57acd1efd527e26f931dfbbb` (superseded old pin: `240d3c0f…`, tree `6d43cdbd…`).
2. The harness is run from a clean checkout whose head is `0d77ac3b23e89af010eacf56a890edf40761676a` or a descendant of it,
   `git status --porcelain` is empty, and the recorded `environment.json.git` shows `dirty=false`,
   `head` equal to the reviewed harness commit, and `src_tree` equal to `a2bb5a618064d93d57acd1efd527e26f931dfbbb`. Harness-only commits
   on top of the repair do not change `src_tree`; any change to production code does, and re-pins the campaign.
3. `uv sync --all-groups --locked` succeeds from the pinned `uv.lock`. Record its SHA-256 (already in
   `environment.json.source_sha256["uv.lock"]`).
4. The campaign platform is chosen by the owner (section 5) and is not this Mac.
5. A fresh normal control on that platform and commit has passed with a new output path.
6. An independent reviewer (CODDEX) has accepted this packet and the harness diff on top of `0d77ac3` (originally reviewed on `240d3c0`).
7. The owner has given explicit written authorization for process termination (section 6).

## 5. Platform

The previous readiness evidence was gathered on Windows. Process termination semantics differ by
platform (`TerminateProcess` versus `SIGKILL`), as do file locking and fsync behavior, so one platform
must be named and used for the whole campaign. The owner has not selected it; this packet does not
choose one. A macOS result must not be reported as Windows evidence or the reverse. The same
disposable-path rule applies on every platform: a new, empty directory outside the repository.

## 6. Exact campaign packet (NOT AUTHORIZED)

From a clean checkout of the reviewed harness commit (a descendant of `0d77ac3` with the pinned `src_tree`) on the owner-selected platform:

```
uv sync --all-groups --locked
uv run python scripts/qualify_sec_recovery.py --plan                        > <NEW_DIR_PLAN>/plan.json
uv run python scripts/qualify_sec_recovery.py --self-check --output <NEW_DIR_A>
# only after written owner authorization naming the harness commit and `src_tree`, the platform and <NEW_DIR_B>:
uv run python scripts/qualify_sec_recovery.py --execute-authorized --output <NEW_DIR_B>
```

`<NEW_DIR_PLAN>` is a new directory outside the checkout; `plan.json` is an evidence artifact kept there so the
checkout stays clean (never redirect into the repository, which would make `git.dirty` true and fail precondition 2).
Both `<NEW_DIR_A>` and `<NEW_DIR_B>` must not exist. One authorized invocation schedules exactly six case databases and
at most six worker terminations. It stops on the first failed observation.

> **Superseded (2026-12-12):** `--execute-authorized` now also requires `--authorization <FILE>`, an
> external `equitytrace-recovery-authorization-v1` JSON document with its own verbatim statement; without a
> valid one the harness exits 2 before creating `<NEW_DIR_B>`. The command, schema and statement in
> `docs/verification/v1-e5-authorization-package.md` govern; the template below is kept as review history.

**Authorization text the owner must supply** (a template; filling it in is the owner's decision, not mine):

> I authorize one invocation of `qualify_sec_recovery.py --execute-authorized` against harness commit
> `<HARNESS_SHA>` (production `src_tree` `a2bb5a6…`, pin `0d77ac3`) on `<PLATFORM>`, writing to new directory `<NEW_DIR_B>`, terminating at most six
> disposable synthetic worker processes. I understand the call-adjacent arm may be INCONCLUSIVE and
> that no retry will be run without a new authorization.

**Required outcomes and how to read them:**

| Outcome | Meaning |
| --- | --- |
| `matrix.json` status `passed`, all `phase_coverage=true` | Crash qualification for the six cases on that platform and commit |
| `INCONCLUSIVE` (acknowledgement race in the ambiguous arm) | The other five arms may be valid; the ambiguous arm is **not** covered. Report as such. Do not rerun automatically |
| Any `RecoveryMismatch`, `failure.json`, mixed old/new state, scan disagreement or missing index plan | FAIL. Preserve everything and stop |
| A timeout (`TimeoutError`, `TimeoutExpired`) | Stop. No automatic kill of a verifier. Operator handles the PID using the preserved logs |

**Evidence to preserve unmodified** (outside Git): `environment.json` (including the git head and
`dirty=false`), `matrix.json`, every case directory with its markers, `expected.json`, `termination.json`,
`verified.json`, `retries.json`, all `reads-*` profiles and digests, the worker/verify/retry logs, and the
`--plan` output. Record SHA-256 of each file in a manifest. Never edit or regenerate a result to change
a verdict.

**Stop conditions** (any one ends the campaign): a failed or inconclusive gate other than the documented
acknowledgement race, an unexpected exit of a verifier, a needed second authorization, a change to the
candidate commit, or the owner revoking authorization.

## 7. What this review does not establish

It does not establish that the product survives a crash on any platform, native in-COMMIT behavior (the
harness itself disclaims that), cross-platform equivalence, or capacity (that is E3/E4 and separately
authorized). It does not select a platform or a repair SHA.
