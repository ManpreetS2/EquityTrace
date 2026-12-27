# E3 — SEC capacity adapter (draft, NOT executed)

**Status: ADAPTER AND OFFLINE CONTROLS ONLY. The nine-case capacity matrix was NOT run and is NOT authorized (that is E4).**
No process was terminated, nothing was retried, no network was used, and no private corpus byte is in this change.

Base: `5d26ab024c936592ec4594cfa0794ce4920e5a08` (PR #38), merged with the accepted E2 repair
`240d3c0f8b4d04b9f1d667e73b16b15b445820ac` (PR #42). Only `scripts/` and `tests/` and this note are changed by this PR. Nothing under
`src/equitytrace/sec/**` or any other production path is modified here; the E2 production code arrives only through the merge.

> **Newest pin (2026-12-26, EquityTrace #127 plus the certifi security update): `7b850a07c762fe8591e03c55fcee7dae636c702f`, `src/equitytrace` tree `a9420345dd69cf17ee2903d2e751be0ebe089ce4`.** It is the v1.1.0 code, approved by the owner on 2026-12-26. The accepted E4 result still covers v1.0.0 only (pin `5d78355`). It replaces every older pin named below, including `63368ae`, `5d78355`, `e0db6bc` and `0d77ac3`. The older text is kept as history.

**Production target: `240d3c0` at the time of this note; re-pinned on 2026-12-20 (EquityTrace #59) to `0d77ac3`, the E2 repair plus the batched filings insert.** `scripts/capacity_code_pin.py` pins the Git tree ids of `src/equitytrace`
(`a2bb5a618064d93d57acd1efd527e26f931dfbbb` after the re-pin; `6d43cdbd5bd21d872a84a1bc7a3de5bf5a41f876` before it), `uv.lock` and `pyproject.toml`. Plans, manifests and the self-check record the
observed ids and whether production files are modified; `--self-check` reports `controls_passed` only when they match and exits
nonzero otherwise (`controls_passed_on_unpinned_code` is a failure). Harness-only commits on top do not change the tree ids.
Untracked files under those paths, including ignored ones (only `__pycache__/*.pyc|.pyo` is exempt; a `.py`, a stray `.pyc` or a cache-like name elsewhere is not), are importable code that no tree id
covers, so they fail the pin and are listed as `untracked_production_files`. The check covers this checkout's pinned paths only:
it is no guarantee about externally installed packages, `.pth` files, `PYTHONPATH` or other import-path code.
Evidence identity (pinned hashes) stays separate. E2 changes dedup order among ties only; the independent oracle digests by
primary key, so its expectations and the generated manifests (totals match, byte-identical apart from the recorded code identity)
are unchanged.

## What this adds

| File | Role |
| --- | --- |
| `scripts/capacity_evidence.py` | Pins the private review package and snapshot by SHA-256, refuses any evidence path inside this checkout, and keeps evidence identity separate from the candidate code SHA. |
| `scripts/capacity_recipes.py` | The frozen counter-based recipes: `+1` changed / `+2` failed candidate, `SYNTH.Q` and its `SYNTH.Q.A` omission, text concentration, case seeds, run IDs, frozen persistence times. |
| `scripts/capacity_transport.py` | An `httpx` transport that serves only registered pinned bytes (gzip-encoded so HTTP decoding runs), plus a socket block. The production `SecClient` runs unchanged on top. |
| `scripts/capacity_oracle.py` | The **independent** expected-state oracle (see below). |
| `scripts/capacity_adapter.py` | The case runner: fresh DB, 5,000 failed audit rows, setup publications, target operations, verification and gates. |
| `scripts/capacity_corpus.py` | Builds `CaseSpec`s from the verified private snapshot (lazy, one issuer at a time) and from tiny stand-ins for controls. |
| `scripts/qualify_sec_capacity.py` | CLI: `--plan`, `--verify-evidence`, `--generate-manifests`, `--self-check`, and `--execute-authorized` which **always refuses**. |
| `tests/test_capacity_adapter.py` | 33 offline controls and negative controls. |

## Evidence identity (separate from code identity)

* Snapshot `snapshot-20261029T053350Z`, `FINAL-SHA256SUMS.json` SHA-256
  `87231b458d5fd5bd445365e7a77ac5983c029988f7d5bbfac63bdcc115c3bcdf` (E1-inventoried, CODDEX-approved).
* Review package `review-snapshot-20261029T053350Z-v1`: eleven file hashes are pinned in `capacity_evidence.py`.
* Design pin `92902bb5c04c34fe023da5c854f88bfe30a21e5b`.
* A run records the candidate **code** SHA and dirty state separately (`git.head`, `git.dirty`).

`--verify-evidence` re-hashed the eleven package files and all 75 snapshot manifest entries, and re-checked the 24 decoded
responses against `acquisition.json`. All matched. Evidence paths inside this checkout are refused, so corpus bytes cannot be
committed by accident. The outer `SHA256SUMS` must list exactly the pinned entries: a missing, duplicate or extra entry is rejected. Hashes are public;
corpus content is not.

## The independent oracle

Expected state is derived from the **pinned input bytes** and the frozen clocks and run IDs, with a separate small normalizer.
`capacity_oracle.py` imports nothing from `equitytrace` (a test enforces this) and never reads the database under test to decide
what is expected. It covers all five tables and **all columns**: `issuers`, `securities`, `filings`, `financial_facts`,
`ingestion_runs`. Rows are held per issuer and streamed through a k-way merge into digests in primary-key order, in the same
digest format the recovery harness uses, so DB and oracle digests compare byte for byte.

It fails closed. An acceptance-timestamp form it was not written for raises `OracleUnsupported`. Two source rows that share a
fact ID but differ raise `OracleAmbiguity` instead of letting an arbitrary order hide the difference.

Per operation the runner checks:

* a fresh read-only reopen whose **first data statement** is the profiled `financial_facts WHERE cik = ?` lookup, checked for an actual
  `Index Scan` (every statement is traced and the run fails if any data read precedes it; the `created_at` read comes after);
* complete-state digests of every table against the oracle (the unfiltered scan view);
* each issuer's selective `WHERE cik = ?` views against the oracle, which also proves unrelated issuers are unchanged;
* PIT boundary counts (before the first, at the first, at the last `available_at`);
* a planned rollback leaves the four publication tables identical to their pre-operation digests, including persistence
  timestamps, and adds exactly the failed candidate row;
* `reconcile_run` returns the expected terminal status **and** every table digest (all columns) is identical before and after it;
  a reconcile that returns the right status but alters data fails, including on the final operation.

If the diagnostic planner threshold is not set and no index plan is observed, the case is **INCONCLUSIVE**, never a pass.

### Frozen clocks and run IDs

Wrapper-only. `datetime` is replaced in the production modules that stamp persistence times, `uuid` is replaced in the ingestion
module, and one fact-batch boundary is replaced for the planned rollback. Source availability times are never touched. If a
production change renames any of those attributes the patch fails loudly rather than silently measuring something else.
`ingestion_runs.created_at` is stamped by the database (`CURRENT_TIMESTAMP`) and cannot be frozen. The runner requires its first
sighting to fall inside that operation's wall-clock window and then requires it never to change.

## What was verified against the frozen design (no database, no ingestion)

`--generate-manifests` builds every byte string the adapter would serve for all nine cases and derives the totals through the
oracle. All nine cases match `capacity-matrix.json` exactly: target facts and filings, initial background facts and filings, and
final live facts, filings and securities, including the joint case at **189,021 facts / 24,095 filings / 13 securities**. Two runs
produced identical manifests (deterministic). Per-file hashes of the generated bytes are in a private directory outside Git for
the independent reviewer to approve; they are not committed here.

## Offline controls

Three tiny stand-in cases run through the same runner and oracle: an authentic-shaped issuer with an archive file and a
multi-batch rollback, a `SYNTH.Q` joint case with identical repeats and `SYNTH.Q.A` retention, and a text-concentration case.
Negative controls change one value in one table at a time (issuer, security, filing provenance, fact value, fact timestamp, run
status, run count, an extra row) and a previous run's `created_at`; each is rejected. A gate breach fails, a failed operation
stops the case with zero retries, an unregistered URL and any socket connection fail, and `--execute-authorized` exits 2.

## Interpretations a reviewer must confirm

1. **Label pool order.** The recipe says "UTF-8 lexical list of all authentic `(ticker,taxonomy,concept)` items". I sort by the
   UTF-8 bytes of each tuple element, using the cohort display tickers (`BRK.B`, not `BRK-B`). The totals do not depend on it, but
   which label lands on which synthetic concept does.
2. **Historical audit rows.** `created_at` is set explicitly to the history timestamp, counts stay at the column default 0, and
   IDs are zero-padded `historical-000000`. The seed file fixes the rest but is silent on `created_at`.
3. **Rollback.** A fact batch is 2,000 rows. Rollback fires after batch 2, or after batch 1 when the issuer has a single batch
   (XOM). The failed row's expected `error_message` is the injected text.
4. **Setup verification** runs once after all setup publications, not after each, to keep the per-case time gate meaningful.
5. **Ticker map.** Only the entries a case needs are served, taken unchanged from the pinned map.
6. **Tie order.** Fact order among ties differs between runs, so nothing here compares by position. Every digest is taken in
   primary-key (`fact_id`) order and a test shuffles observations to show the oracle's rows do not change.
7. **Oracle independence** is separate code written against the pinned rules, not a proof against shared misreading. Differential
   agreement with production on every control is the evidence.

## Not done, and why

* **No capacity execution.** `--execute-authorized` refuses. E4 needs separate owner authorization.
* **Measurement scope.** The runner is single-process, so its RSS includes the oracle. The frozen gate wants worker RSS apart
  from controller/oracle memory. A worker/controller split is required before an authorized run, and the full-corpus oracle's own
  memory must be measured then. The gate arithmetic is implemented and tested; its meaning at scale is not yet qualified.
* **Guest platform** is owner-deferred. The 4-GiB guest, swap-disabled evidence and VM identity are not captured here.
* **Repair SHA.** The adapter runs the production code in the checkout it is launched from and now refuses to call a self-check
  passed unless that code is the pinned production code (`240d3c0`'s at the time of this note; `0d77ac3`'s after the 2026-12-20 re-pin). It must be re-pinned if ingestion or reconciliation changes again.
* **JPM and XOM continuity** are excluded exactly as the frozen design states. No data was reacquired or invented.
