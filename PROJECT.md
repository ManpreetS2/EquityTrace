# EquityTrace — Project Charter and Planning Index

> **Canonical in-repository planning entry point.** Read this file and its linked plans before proposing milestones, UI work, integration decisions, or changes to scope. The original Google Docs have been mirrored in full below; they remain linked for provenance, not as an excuse to rely on older conversation summaries.

## Complete source plans

1. **[EquityTrace — Portfolio, Backtesting & Quant Expansion Master Plan](docs/plans/EQUITYTRACE_MASTER_PLAN.md)** — the complete EquityTrace product roadmap, portfolio/backtest guardrails, source/license evaluations, repository-map rules, dated milestone decisions, and the **October 2026 Financial Modeling Lab scope split**. [Original Google Doc](https://docs.google.com/document/d/1nh3J0-ujhv3kTDxw7GqlP7JLMk8NUC5Iv5xv6Hb05v4).
2. **[Quant Research & Trading Platform — Architecture & Open-Source Integration Plan](docs/plans/QUANT_PLATFORM_ARCHITECTURE_PLAN.md)** — the complete separate, future trading-platform architecture: EquityTrace integration boundary, skfolio, NautilusTrader, optional Kronos, Freqtrade/Hummingbot as references, licenses, phased development, and cross-project governance. [Original Google Doc](https://docs.google.com/document/d/1sL6AGEbC-cL8rOH0ZFD3fSjqYM_Ad0OF4RPpTVpS41o).

Both files are complete Markdown conversions of the **live Google Docs as read on 2026-10-26**, not abbreviated summaries. Original text paragraph order is retained, with heading and bullet markers converted to Markdown. Each file records the Google Docs revision and source modification date. No document tables were present.

**Owner decision, 2026-12-25 (v1.0.0).** v1.0.0 is released from PR #122, not #55.

- **E4 (capacity):** accepted by the owner with stated deviations. It passed on its third attempt, on commit
  `bf14e00c` on one 4 GB Linux guest. The deviations are listed in
  [readiness](docs/releases/v1.0-readiness.md).
- **Supported size:** 189,021 facts and 24,095 filings in one database, across companies. The
  code's limits of 250,000 facts and 50,000 filings per ingestion are not qualified.
- **E5 (crash test):** not run, not required for v1.0.0, and listed as not tested. This replaces
  the E5 release requirement below for v1.0.0 only.

The owner approved this note, the merge, the tag and the publication of v1.0.0 on 2026-12-25.

## Candidate integration note — 2026-12-10

An isolated draft combines the #38 product baseline with reviewed E2/E3/E5 source tips and this approved charter. Integrated source is not automatically independently reviewed, CI-passing, capacity-qualified, crash-qualified, merged, or released. Check the exact candidate PR head and [readiness ledger](docs/releases/v1.0-readiness.md). The approved charter and its source plans retain their original scope; this note records only candidate state.

## Candidate queue update — 2026-12-15

The current release-candidate PR is #55 on `omega/v1.0-executor-and-rc`.
PRs #56 (CLI documentation drift guard), #58 (exact candidate checkout
instructions), and #64 (SEC cache TTL/refresh documentation) have independent
APPROVE reviews and passing exact-head CI. Their changed paths are limited to
one test file and two documentation files; `src/equitytrace`, `uv.lock`, and
`pyproject.toml` remain unchanged. Their reviewed commits are now included on
the isolated #55 candidate branch; none of those PRs is merged to `main`.
Targeted CLI documentation tests pass on the combined branch. Re-run complete
CI and independent review on the combined candidate SHA; individual PR checks
do not transfer.

Issue #63's multiline-command and dangling-continuation fixes are already in
PR #56 head `490cedc`; no separate cherry-pick or ticket is needed. The
remaining correctness issues #22, #23, #24, and #26 have implementations in
the candidate's open PRs #30, #32, and #31 respectively; these are not mainline
merges and must not be reimplemented. Issue #25's package-smoke pin derivation
is present in the candidate; dependency update PR #40 remains separate
maintenance and currently has a failing package-smoke check. Issue #27's
remaining SEC cache documentation is in PR #64. For issue #28, items 1 and 3
are in held PRs #49/#50, item 2 is in PR #54, item 4 is documented, and
hypothetical-result labeling is already implemented in the candidate's
report/export code. Preserve the documented E4 hold on #49/#50 and do not
duplicate that work. These maintenance items do not authorize a dependency
refresh or production-pin change in the v1.0 candidate.

The owner selected a dedicated Hyper-V Ubuntu guest fixed at 4096 MiB RAM and
zero swap. Actual guest resource/identity evidence, E4 manifest/oracle
approval, separate E4 authorization, and separate E5 process-termination
authorization are still outstanding. This platform selection authorizes no
VM provisioning or qualification execution. Protected integration, merge,
tagging, and publication remain separately owner-gated.

## Planning precedence and source of truth

- **Implemented reality:** Live source code, migrations, tests, CI, open PRs, and releases are authoritative for what **actually exists**. A dated plan or old release note is not evidence that a feature is implemented, merged, or released.
- **EquityTrace product scope:** The [EquityTrace master plan](docs/plans/EQUITYTRACE_MASTER_PLAN.md) governs through v1.0. Within that plan, later explicit scope-change and supersession decisions take precedence over older historical execution entries.
- **Future execution/trading system:** The [Quant Research & Trading Platform plan](docs/plans/QUANT_PLATFORM_ARCHITECTURE_PLAN.md) governs *that separate project*. Do not import its optional models, connectors, broker functionality, or execution stack into EquityTrace merely because they are described there.
- **Repository navigation:** [docs/PROJECT_MAP.md](docs/PROJECT_MAP.md) describes code ownership, flows, boundaries, and tests; [docs/roadmap.md](docs/roadmap.md) retains the repository's release tracking. When a map differs from the code, correct the map. If a plan conflicts with current requirements, record an explicit decision instead of silently overwriting history.

## EquityTrace v1.0 boundary

EquityTrace is a Python-first, transparent, **point-in-time historical equity research** platform:

- SEC/XBRL ingestion, security/issuer identity, fact provenance, accepted/public availability timestamps, and canonical statements.
- Interpretable fundamental, valuation, momentum, and risk research; transparent and deterministic factor rankings.
- Reproducible portfolio/backtest research, explicit assumptions, and inspectable strategy inputs/outputs.
- A truthful, usable research workflow, including typed strategies and evidence-bearing reports and exports.

**Integrity is mandatory:** Never use future-unavailable evidence, silently fill missing financial facts, collapse ambiguous share classes, conceal restatements/corporate-action limitations, publish partially replaced SEC evidence as trustworthy, or claim crash safety without tests. Unavailable with a reason is better than an invented result.

**Current UI reality (proposed v1 scope freeze, 2026-12-10):** PR #37 adds an optional, local-only Streamlit synthetic research demo; PR #38 hardens it. The CLI, typed strategy JSON, persisted results, standalone HTML, and deterministic JSON are the authoritative research interfaces. The demo is a thin presentation layer over the same Python services. It is already implemented on draft branches, not published on main. Freeze this existing product surface; no production web application, new framework, hosting, credentials, or additional UI features are required. Verify the current demo rather than rebuilding it.

**Excluded from EquityTrace v1:** Price-prediction promises, LLM stock picking, personalized trading advice, live order execution, and a large new web framework without a separately approved bounded need. Financial Modeling Lab is now a **separate project**, not a post-v1 EquityTrace feature backlog; historical financial modeling and deal simulation live in its own plan, linked in the master document.

## Delivery and change control

1. Inspect live GitHub `main`, active and stacked PRs, exact SHAs, CI, [docs/PROJECT_MAP.md](docs/PROJECT_MAP.md), and relevant source/tests **before** any implementation plan.
2. Choose **one primary core milestone at a time**. Keep changes bounded. Prefer fewer cohesive implementation prompts, explicit non-goals, and reviewable branch/PR work.
3. Require offline tests, Ruff, formatting, strict Mypy, package build/smoke, reproducibility and determinism, migration safety, provenance/PIT checks, and domain-specific failure/recovery gates.
4. Independently verify code, diff, precise head SHA, and CI; do not treat an agent's summary as proof. **Do not merge, tag, or release without explicit authorization.**
5. If architecture, module ownership, data flow, persistence, tests, or CLI entry points change, update [docs/PROJECT_MAP.md](docs/PROJECT_MAP.md) in the same PR where practical.
6. **Going forward, update these GitHub Markdown plans in a reviewable PR when project decisions change.** The original Google Docs are preserved as source references. If they are edited later, explicitly compare revisions and synchronize changes; never silently overwrite the repository's decisions.

## Engineering operating agreement — approved 2026-12-10

**Approval state: APPROVED by project owner in EquityTrace project conversation on 2026-12-10.**
Approval expressly covers this charter at commit
`0ce2714a4066f5e7c9a6e51627ab8f07ca26d731`, autonomous Cursor/T3
coordination and bounded engineering execution, and the v1.0 feature freeze.
This record commit preserves the approved scope and adds no further permissions.
Full capacity execution, deliberate crash/process-termination tests, protected-branch
merges, tags, and publication still require **separate explicit authorization**.
This charter remains in draft PR #36; owner approval of the operating plan is not
authorization to merge that PR.

### Delivery target and verified starting point

Finish the existing v1.0 product; do not expand scope. Latest published release is
reported as v0.3.2 in the candidate's release documentation (recheck release metadata
before publication); main's package version is 1.0.0.dev0. The complete candidate's
package version is 1.0.0. Snapshot verified against GitHub on 2026-12-10:

| PR / ref | Branch | Exact SHA |
| --- | --- | --- |
| main | main | `c368864f8bb9d4f5fc37c1e2731b95585a07bfd1` |
| #33 | integration/v1.0-rc | `f748fe8452400a532a7d2aae1b5c853ee9b017f5` |
| #34 | audit/v1-independent-correctness | `0f48c0a12fc10665dc8f78f840084c7765728f45` |
| #35 | fix/v1-atomic-sec-ingestion | `92902bb5c04c34fe023da5c854f88bfe30a21e5b` |
| #37 | feature/v1-complete-research-demo | `1cb863bd9e103654b6c17b3d8cef99e3e85e8e07` |
| #38 | hardening/v1-final-product-pass | `5d26ab024c936592ec4594cfa0794ce4920e5a08` |
| #36 (before this charter update) | docs/project-master-plans-2026-10-26 | `5d213a8e4ece9a53638f3c6106e7935fa8475f0c` |

The active product stack is main -> #33 -> #34 -> #35 -> #37 -> #38.
GitHub comparison places #38 43 commits ahead of main and none behind. PRs
#19/#30/#31/#32 are ancestors of #38; do not replay their changes. #36 diverges
independently with the three planning documents. All active stack PRs are draft.
Re-read actual refs before assigning work; these pins describe a checkpoint, not
a perpetual source of truth. Use [PR #36](https://github.com/ManpreetS2/EquityTrace/pull/36)
for this charter's current head, rather than embedding a self-referential SHA.

[PR #38](https://github.com/ManpreetS2/EquityTrace/pull/38) is the current engineering
baseline. [CI run 41132806342](https://github.com/ManpreetS2/EquityTrace/actions/runs/41132806342)
has five successful jobs (quality, package-smoke, determinism seeds 0/1/42).
The PR records a historical local full suite of 925 passed, zero skipped/failed,
strict Mypy, lint/format, wheel/sdist and clean install, three successful synthetic
strategies and four unavailable diagnostics. Those claims are not a fresh local
execution by the project manager and do not certify a later SHA. Refer to
[release readiness](docs/releases/v1.0-readiness.md) in #38 and
[project map](docs/PROJECT_MAP.md) for the implementation and previous checks.
The readiness file records an earlier implementation SHA deliberately; the PR head
is the final tested candidate. Do not restart already completed product work.

### Definition of done

The existing supported historical research workflow must work end-to-end from a
clean locked installation: SEC-style evidence -> PIT statements -> factors/ranks ->
typed strategy -> explicit backtest -> persistence/reopen -> report/export. The
optional synthetic demo must launch without provider credentials, use the same
engine, show correct successful/unavailable results and provenance, and avoid
unintended writes or backtests on navigation. Verify the three successful presets,
four diagnostic presets, all seven screens, CLI parity, and deterministic exports
of the same persisted run. Provider-adjusted history is not vendor-vintage PIT;
user universes can embed survivorship bias. Keep these caveats visible.

Release requires all of the following on the actual integrated tree, not merely
on its ancestors: independently accepted financial correctness/diffs; safe
additive migrations; locked build/install and CLI failure codes; Ruff, format,
strict Mypy, full offline pytest and the CI determinism selections at seeds
0/1/42; no leaked secrets, raw provider caches or generated data; truthful docs;
a defensible supported SEC input contract with a passing capacity qualification;
separately authorized, independently reviewed passing crash qualification; final
integration review; and explicit owner permission to merge, tag and publish.

When the release gates are met, stop. No additional optimizer families, AI stock
picking, price prediction, live trading, broker order flow, DCF/LBO/M&A, new
frameworks or expansion into Financial Modeling Lab / Quant Trading Platform.
A real remaining P0/P1 defect can be fixed; cosmetic or speculative work is not
a reason to delay release.

### Remaining milestones and acceptance criteria

| ID | Work / dependency | Acceptance | Size |
| --- | --- | --- | --- |
| E1 | Recover exact private evidence (start first) | Complete frozen October 29 package and corpus, sizes and hashes verified independently; authoritative recipes settle retry and SYNTH.Q.A; guest platform and resource instrumentation documented | Medium; external if absent |
| E2 | Diagnose historical memory failure (parallel read-only review and bounded diagnostics after approval) | Reproduce/attribute the observed memory issue with bounded offline evidence, identify smallest justified repair, regression and unchanged financial/provenance semantics; no unsupported claim of causation | Large |
| E3 | Pinned capacity adapter + manifest review (depends on E1; coordinate with E2) | Nine frozen cases, exact inputs/transforms, independent full-state oracles, deterministic generated hashes, normal/rollback checks, resource accounting and non-destructive controls; independent APPROVE or REVISE before execution | Large |
| E4 | Capacity qualification (E1-E3, separate owner authorization) | Every required case passes all frozen resource and data-integrity gates; evidence tied to exact code/runtime/data/guest; supported input contract explicitly justified | Large |
| E5 | Crash readiness (parallel read-only work); actual qualification after capacity repair is final and separately authorized | Six reviewed normal controls and termination cases as specified in readiness doc; actual phase coverage, old/new complete-state proof, indexed/scan agreement and fail-closed reconciliation; INCONCLUSIVE is not PASS | Medium/Large |
| E6 | Final candidate integration (prepare in parallel, certify after E4/E5) | Reconcile accepted changes and #36 in isolated candidate; review complete diff vs current main; end-to-end demo, migration, lock/build/smoke, full suite and exact-head CI pass; docs agree | Medium |
| E7 | Release decision (E4-E6) | Owner reviews exact candidate SHA, qualification manifests and final release evidence, explicitly authorizes protected-branch integration and subsequent tag/release; verify resulting main and published artifacts | Small |

Only one primary core architecture writer at a time. Evidence recovery, independent
review, harness work with disjoint ownership, and documentation/integration planning
may proceed in parallel. A blocked lane does not block independent eligible lanes.
Avoid speculative implementations if a task is blocked by missing recipes.

### SEC capacity and evidence contract

Read [v1 finishing sprint audit](docs/audits/v1-finishing-sprint.md),
[geometry inventory](docs/audits/v1-sec-geometry-inventory.md), the historical
[development handoff](docs/DEVELOPMENT_HANDOFF.md), and the #38 readiness document.
The handoff points to the older #35 checkpoint; do not use it as the latest product
base. Historical results on an unconstrained ~63-GiB host: baseline 655.18 MiB,
diverse 784.05 MiB, large-text 1,032.27 MiB (stopped during initial insertion).
The failing result is real historical evidence, not proof of a specific DuckDB
defect or proof that a constrained guest can pass. Current admission checks
(250,000 observations, 50,000 filings, 128 MiB traversed text) are not a qualified
capacity envelope. Earlier JPM geometry exceeded 50,000 filings; the missing
October 29 JPM payload must not be fabricated or substituted.

Frozen gates: dedicated 4-GiB guest, swap disabled, worker peak RSS <= 1 GiB,
<= 300 s per operation, <= 3,600 s per case. Do not raise thresholds, truncate
history, drop provenance, hide resource peaks, or lower admissions to force success.
Use measured attribution, not open-ended settings searches. Consider materialized
decoded JSON, normalization intermediates, string expansion, native transaction
memory and oracle overhead as hypotheses, not established causes. Any new
supported-input contract or admission behavior requires explicit review; matrix
pass alone does not prove arbitrary workloads at the existing admission limits.

Recover original `snapshot-20261029T053350Z` and review ZIP privately from the
owner's Mac or authorized backup. Frozen design source SHA is #35
`92902bb5c04c34fe023da5c854f88bfe30a21e5b`. Three checksum-listed files were
previously verified; eight are missing: coverage.json, deterministic-seeds.json,
finalize_review.py, integrity-verification.json, normalization-rules.json,
prepare_review.py, review-flow.html, snapshot-lock.json. The manifest describes
76 corpus files, including 24 raw/decoded pairs and 21 fixtures. Do not replace the
October 29 corpus with October 27 data or freshly fetched data. Resolve retry
value transform, the operation introducing/omitting SYNTH.Q.A, and approved guest
OS/architecture/hypervisor from authoritative evidence or explicit owner decisions.
If irrecoverable, present a new separately reviewed evidence-acquisition plan;
do not silently abandon or impersonate the frozen design.

Frozen matrix: nine fresh-worker cases, 55 target operations, 56 setup publications,
5,000 historical failed audit rows per case. Authentic totals seven issuers,
11 securities, 155,969 facts, 19,559 filings; joint 189,021 facts, 24,095 filings,
13 securities, including ten extra identical replacements. Preserve BRK-B/BRK-A,
Ford's classes, MSFT name variation, XOM's CIK and single-batch exception, JPM
exclusion, and retained synthetic security membership. Adapter is not delivered.
Use actual offline SEC transport/decoding/normalization/insertion paths and
independent complete five-table/all-column oracles, PIT boundaries, retention,
index-first profiled plans and independent scan agreement. Do not guess recipe
details. Pin the immutable fixtures and separately identify the repaired code SHA,
runtime and lockfile used for qualification. Save raw evidence privately outside Git.

### Crash recovery contract

Use existing `scripts/qualify_sec_recovery.py`, `scripts/sec_recovery_checks.py`
and tests. `--plan` and `--self-check --output <new-directory>` are normal-only
preparations. Prior six normal controls passed; termination was false and phase
coverage false. No claim of crash safety follows. Review pre-COMMIT, ambiguous
pre/during-COMMIT and post-ACK cases and both open sequences; preserve distinct
markers, actual index plans, old/new complete-state proof, original errors and
failure evidence. ACK races/missing coverage are INCONCLUSIVE. Never retry
automatically to hide a failed phase. Do not use `--execute-authorized` or
deliberately terminate processes until a separately scoped owner approval is
recorded. Use disposable databases only. Qualification must apply to the final
production ingestion code/runtime, not a superseded implementation.

### Team operating model (owner-approved 2026-12-10)

Cursor is the central coordinator using the existing T3 threads and notifications.
No new agent orchestration tool or service. ChatGPT owns project management,
strategic scope decisions and independent release review; Manpreet owns final
approval and spending/resource decisions. Use the six engineering threads
flexibly, not as permanent file ownership assignments.

| Thread | Initial assignment | Deliverable |
| --- | --- | --- |
| Cursor | Pin refs; coordinate; assign non-overlapping worktrees; maintain task/dependency ledger and integrate reviewed fixes | exact SHAs, reviewed PRs, blocked/ready queue, integrated evidence |
| Claude 1 | E2 capacity diagnosis and sole production SEC memory-repair lane | measured attribution, minimal patch, regression, no changed admission/provenance without review |
| Claude 2 | E3 qualification adapter and E5 safe harness readiness, with separate ownership from production code | verified manifest adapter and normal-only controls; wait for E1 if recipes missing |
| CODDEX | Independent adversarial review of financial correctness, data identity, atomicity and proposed patches/oracles | APPROVE/REVISE with concrete evidence and regressions; no self-review |
| CODEX | E1 private evidence inventory/verification on authorized host; E6 ancestry/documentation reconciliation and release-smoke audit | checksum inventory or precise missing inputs; candidate comparison and doc reconciliation |
| Antigravity | Optional independent bounded support, only if quota and actual host access verified | assign disjoint testing/review task when legitimate work exists; otherwise idle |

All agents receive exact base SHA, branch/worktree, allowed files, acceptance
criteria, tests and non-goals. Cursor records file ownership before dispatch; never
allow two agents to write overlapping core files. Each implementer owns its
branch; independent reviewers examine actual diff, evidence and exact head, not
just summaries. Review rejection returns to the implementer; review the corrected
SHA. Reserve an independent review thread instead of filling all slots with
implementation. Reassign on quota exhaustion only after checkpointing cleanly.
An agent may take a different role when capability/context justify it, but cannot
approve its own changes.

Use focused tests while implementing and full checks at coherent integration
checkpoints; do not repeat unchanged full suites merely to burn time. Use existing
included subscription allowances only. Check actual model labels, quota, availability
and host settings; never assume a reported model is active. Preferred routing:
Claude Haiku routine/research, Sonnet primary engineering, Opus exceptional difficult
work. Codex Luna Low routine, Terra Low normal, Terra Medium difficult correctness,
Sol exceptional; no Astra or paid fast mode. Cursor Composer 2.5 Medium for
normal work, Grok 4.5 Medium for coordination/reasoning, higher effort only with
justification. Antigravity was reported quota-exhausted; verify before assigning.
No additional spending, paid API usage or unauthorized expensive substitution.

### Execution loop and gate authority

Under the 2026-12-10 owner approval, Cursor repeatedly selects eligible tasks,
delegates, receives commit/test/evidence reports, assigns independent review,
returns rejected work for correction, integrates accepted changes in an isolated
candidate, verifies the combined result and dispatches the next eligible task.
Use existing T3 cross-thread communication and completion notifications. Do not
ask the owner to relay every small task or routine engineering choice. Keep a
short task ledger (ID, status, dependency, owner, reviewer, base/head SHA, paths,
acceptance and next action). Report meaningful checkpoints, not repeated handoffs.

Authorized after charter approval: bounded offline inspection, safe fixture tests,
measured non-destructive diagnostic work, minimal reproducible defect fixes,
focused PR branches/worktrees, documented independent reviews, draft PRs, isolated
candidate integration, and quality checks using included allowances. Use no
production database or private data in public Git. Do not assume that the
approval grants permission for full resource matrix execution or process termination.

Restricted: full capacity execution until verified matrix, generated manifests and
guest evidence receive independent approval and separate owner authorization;
deliberate termination only after separately scoped owner authorization; new paid
resources, live reacquisition/substitute evidence, material scope/admission/financial
semantics changes, protected-branch merge, remote history rewrites, closing or
retargeting existing PRs, tag or release require explicit approval. Never fabricate
data, hashes, timestamps or results, weaken tests, hide failures, or turn
UNAVAILABLE into zero. If a prerequisite is missing, continue independent work.

Integration preference: after accepted fixes, prepare a single isolated full
candidate based on the current #38 tree, reconcile #36 docs and any accepted
qualification/repair changes without replaying ancestor PRs. Compare exact
ancestry and complete diff to current main. Cursor proposes the least risky
protected-branch integration method and obtains owner approval before performing
it. Reassess diffs/CI after base changes; do not use stale CI. Preserve historical
branches. Update roadmap's stale CLI-only interface statement, project-map
branch/merge-status language, handoff's obsolete primary checkout, release notes
and readiness evidence in the appropriate reviewed integration change; do not
rewrite historical audit measurements.

Standard gates (use current CI definitions):
`uv lock --check`, `uv sync --all-groups --no-editable --locked`,
`uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src`,
`uv run pytest`, `uv build`, `uv run --no-project python scripts/package_smoke.py`,
`git diff --check`; exact CI determinism selections for PYTHONHASHSEED 0/1/42.
Use the documented `uv run python scripts/demo_research.py` and
`uv run --extra demo python scripts/launch_demo.py` on a disposable demo path.
Verify normal failures and CLI exit codes; full demo smoke including browser
where available; disclose platform gaps. Report exact commands/results and
candidate SHA, not unverifiable statements.

Completion/stopping rule: stop feature work now, continue only legitimate release
blockers. Once all independently actionable tasks are accepted, send one
consolidated gate report identifying exact SHA, PR/CI, evidence, all remaining
owner decisions and blocked reasons. Continue automatically after relevant
approvals. Stop permanently for v1 when the agreed release is verified and
published with owner authorization; do not manufacture a v1.1 backlog.

## Source synchronization record

| Canonical Markdown file | Source | Source last modified (UTC) | Imported text paragraphs |
| --- | --- | --- | ---: |
| [EquityTrace master plan](docs/plans/EQUITYTRACE_MASTER_PLAN.md) | [Google Doc](https://docs.google.com/document/d/1nh3J0-ujhv3kTDxw7GqlP7JLMk8NUC5Iv5xv6Hb05v4) | 2026-10-25 06:37 | 185 |
| [Quant platform architecture plan](docs/plans/QUANT_PLATFORM_ARCHITECTURE_PLAN.md) | [Google Doc](https://docs.google.com/document/d/1sL6AGEbC-cL8rOH0ZFD3fSjqYM_Ad0OF4RPpTVpS41o) | 2026-09-15 18:19 | 176 |

The plans contain historical dated statements by design. Use live GitHub evidence for current release status.
