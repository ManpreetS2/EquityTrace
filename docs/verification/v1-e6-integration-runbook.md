# EquityTrace v1.0 — E6 integration runbook (issue #61 preparation)

**Status: PREPARATION ONLY. This document authorizes nothing.** It does not
authorize E4, E5, `--execute-authorized`, any merge, tag or release, any live
SEC/provider fetch, any paid resource, or starting any VM. Every step marked
**STOP** needs a person (the owner) to say yes first. Agents must not cross a
STOP line, and an earlier "yes" never covers a later STOP.

Every command below was checked against the repository at the time of writing:
script paths and flags exist in the files named, and command text comes from
`docs/releases/v1.0-completion-spec.md`, `.github/workflows/ci.yml`,
`docs/verification/v1-qualification-checklist.md` and the two authorization
package documents. Re-read the PRs and heads named here before using this; none
of it carries over to a different SHA.

## 0. What is true right now (verified 2026-12-21)

| Item | State | How to re-check |
| --- | --- | --- |
| Candidate branch | `origin/candidate/equitytrace-v1-rc-2026-12-17` at `d3a7d0161b7f942477110925ce937dfa81ce34e2`, tree `75bb04de1802a1a5ca5a2d61642ade38eb10eccb` | `git rev-parse origin/candidate/equitytrace-v1-rc-2026-12-17{,^{tree}}` |
| #55 head | `e72b29f` on `omega/v1.0-executor-and-rc`; **same tree as the candidate** | `git rev-parse origin/omega/v1.0-executor-and-rc^{tree}` (must print `75bb04de…`) |
| #56, #58, #64 | Their content is already inside #55 head, and so inside the candidate. See the note below | section 2 |
| #92 | Open draft, head `22ca002`, based directly on the candidate (3 commits ahead, 0 behind) | `git log --oneline origin/candidate/equitytrace-v1-rc-2026-12-17..origin/fix/e4-filings-column-insert` |
| Pin on the candidate | `PRODUCTION_SHA 240d3c0f…`, `src/equitytrace` tree `6d43cdbd…` | `scripts/capacity_code_pin.py` |
| Pin on #92 | `PRODUCTION_SHA 0d77ac3b23e89af010eacf56a890edf40761676a`, `src/equitytrace` tree `a2bb5a618064d93d57acd1efd527e26f931dfbbb`; `uv.lock` `436ef02a…` and `pyproject.toml` `41beabe6…` unchanged | same file at the #92 head |

**Important note on #56 / #58 / #64.** The candidate is a single bot-built
merge commit (parents `229de42…` and `623fb1e…`), and `229de42` is not present
in a normal clone. The PR head SHAs `490cedc` (#56), `c3cc244` (#58) and
`623fb1e` (#64) are therefore **not ancestors** of the candidate or of #55's
head, even though their content is in both. Do not "merge #56/#58/#64 into the
candidate": nothing is left to merge, and merging their heads (whose base is
`omega/v1.0-executor-and-rc`, not the candidate) would pull in a second history
for the same files. The job for these three is to **prove their content is
present** (section 2), not to merge them.

**Important note on #92 and the pin.** `PRODUCTION_SHA` in #92 names commit
`0d77ac3` ("Insert bounded filing batches with typed UNNEST arrays"). The E4
and E5 gates compare against that SHA and its tree ids. A squash merge or a
rebase merge creates a new commit and would leave `PRODUCTION_SHA` pointing at a
commit that is not in the final history. Use a **merge commit** (or a
fast-forward, which also keeps `0d77ac3`).

## 1. Setup (read-only; no network beyond git, no providers)

```bash
git clone https://github.com/ManpreetS2/EquityTrace.git et-e6 && cd et-e6
git fetch origin \
  '+refs/heads/candidate/equitytrace-v1-rc-2026-12-17:refs/remotes/origin/candidate/equitytrace-v1-rc-2026-12-17' \
  '+refs/heads/fix/e4-filings-column-insert:refs/remotes/origin/fix/e4-filings-column-insert' \
  '+refs/heads/omega/v1.0-executor-and-rc:refs/remotes/origin/omega/v1.0-executor-and-rc'
export CAND=origin/candidate/equitytrace-v1-rc-2026-12-17
export P92=origin/fix/e4-filings-column-insert
git rev-parse $CAND $P92          # record both exact SHAs in the E6 log
```

Never use `main` as the base. Make an isolated working branch from the
candidate; do not push to, retarget, or rewrite any existing PR branch.

```bash
git switch -c e6/combined-candidate $CAND
```

## 2. Prove #55, #56, #58 and #64 are already in the candidate

Run from the repo root. Each line must print what is shown.

```bash
# Candidate tree equals #55 head tree (which already carries #56, #58, #64 content)
test "$(git rev-parse $CAND^{tree})" = "$(git rev-parse origin/omega/v1.0-executor-and-rc^{tree})" && echo "tree == #55 head"
git diff --quiet $CAND origin/omega/v1.0-executor-and-rc && echo "no file differences"

# #56 (CLI-doc drift guard): the guard test exists on the candidate
git cat-file -e $CAND:tests/test_docs_cli_commands.py && echo "#56 guard present"

# #58 / #64: the commits that carry them are in #55 history
git log --oneline origin/omega/v1.0-executor-and-rc | grep -E '#57|#27|drift|multi-line'
```

If the tree comparison fails, **stop and report**: the candidate no longer
equals #55 and the dependency order in the spec needs re-reading.

Held PRs #49, #50, #54 stay out (`docs/releases/v1.0-completion-spec.md`,
"candidate PRs" table and `v1-e4-authorization-package.md` Pin Hold).
Do not add them: #49 and #50 change files under the pin.

## 3. Bring in #92 (the E4 memory fix and re-pin)

### 3.1 Exact-head review before anything lands

```bash
git log --format='%h %p %s' $CAND..$P92     # expect exactly: 22ca002, 9f66f21, 0d77ac3
git diff --stat $CAND $P92                  # expect the 12 files listed in PR #92
git diff --check $CAND $P92
git rev-parse $P92:src/equitytrace          # must be a2bb5a618064d93d57acd1efd527e26f931dfbbb
git rev-parse $P92:uv.lock                  # must be 436ef02aeccf86a68375085bf03aae5fad4bf86b
git rev-parse $P92:pyproject.toml           # must be 41beabe668ca6aee10870429e0f8d78cf2275cfd
git show $P92:scripts/capacity_code_pin.py | grep -n 'PRODUCTION_SHA ='   # 0d77ac3b23e8…
git merge-base --is-ancestor 0d77ac3b23e89af010eacf56a890edf40761676a $P92 && echo "0d77ac3 is in #92 history"
```

An independent reviewer must APPROVE the exact `$P92` head, and exact-head CI
must be green (see PR #92 checks). #92's own description lists one item as
still pending: the Linux full `pytest` run at `9f66f21` and the
`joint-boundary` / `text-concentration` memory cells. Do not accept #92 until
those are posted on the PR.

### 3.2 **STOP 1 — owner approval to land #92**

The owner must approve landing #92 (it changes `src/equitytrace`, the pinned
production code, with an approved change record in PR #92 / issue #59). Agents
do not merge it. The owner (or the person they name) lands it as follows.

**Option A — in GitHub:** mark #92 ready and press **Create a merge commit**.
Do **not** use "Squash and merge" or "Rebase and merge". The base of #92 is the
candidate branch, so this updates the candidate itself.

**Option B — locally, producing the combined head on a separate branch:**

```bash
git switch e6/combined-candidate
git merge --no-ff $P92 -m "Integrate #92 (E4 filings batch insert and re-pin) into the E6 candidate"
```

Because #92 is a straight descendant of the candidate, `--no-ff` creates a real
merge commit and keeps `0d77ac3`, `9f66f21` and `22ca002` as ancestors. Plain
`git merge` would fast-forward, which is also fine. A squash is not.

### 3.3 Verify the pin on the landed head

```bash
export HEAD_SHA=$(git rev-parse HEAD); echo $HEAD_SHA        # record as <HARNESS_HEAD>
git merge-base --is-ancestor 0d77ac3b23e89af010eacf56a890edf40761676a HEAD && echo "0d77ac3 in history"
test "$(git rev-parse HEAD:src/equitytrace)" = a2bb5a618064d93d57acd1efd527e26f931dfbbb && echo "src pin ok"
test "$(git rev-parse HEAD:uv.lock)" = 436ef02aeccf86a68375085bf03aae5fad4bf86b && echo "lock pin ok"
test "$(git rev-parse HEAD:pyproject.toml)" = 41beabe668ca6aee10870429e0f8d78cf2275cfd && echo "pyproject pin ok"
git status --porcelain                                       # must be empty
```

## 4. Offline release gate on the exact combined head

This is the list in `docs/releases/v1.0-completion-spec.md` (E6, item 4); the
CI steps are in `.github/workflows/ci.yml`. Offline only: no `EQUITYTRACE_SEC_EMAIL`
to a real address is needed, and no provider is contacted. Individual PR
checks do not transfer to the combined head, so run all of it.

```bash
uv lock --check
uv sync --all-groups --no-editable --locked
uv run ruff check .
uv run ruff format --check .
uv run mypy src
EQUITYTRACE_SEC_EMAIL=ci@example.com uv run pytest      # full suite; long (about 19 minutes on a developer laptop)
uv build
uv run --no-project python scripts/package_smoke.py
git diff --check
```

Determinism, at hash seeds 0, 1 and 42 (the exact test selection CI uses; copy
it from the `determinism` job in `.github/workflows/ci.yml` so it stays in step):

```bash
for seed in 0 1 42; do
  PYTHONHASHSEED=$seed EQUITYTRACE_SEC_EMAIL=ci@example.com uv run pytest \
    tests/test_factors.py::test_ranking_direction_and_exclusions \
    tests/test_audit_v02.py::test_tied_ranking_and_all_invalid \
    tests/test_valuation_factors.py::test_valuation_ranking_deterministic \
    tests/test_market_analytics.py::test_ranking_reversed_ties_unavailable_and_beta_refusal \
    tests/test_v031_adversarial.py::test_factor_rank_deduplicates_mixed_case_and_repeats \
    tests/test_v031_adversarial.py::test_market_rank_deduplicates_input_tickers \
    tests/test_v031_adversarial.py::test_three_way_tie_competition_rank_is_deterministic \
    tests/test_portfolio_backtest.py::test_weights_drift_before_next_rebalance \
    tests/test_portfolio_backtest.py::test_cash_drift_without_rebalance \
    tests/test_portfolio_backtest.py::test_universe_order_and_mixed_case_duplicates_are_deterministic \
    tests/test_portfolio_backtest.py::test_top_n_cutoff_does_not_include_extra_ties \
    tests/test_top_n_ties.py::test_selection_and_tie_detail_independent_of_universe_order_and_hash_seed \
    tests/test_portfolio_backtest.py::test_min_variance_deterministic_under_hash_seed \
    tests/test_portfolio_schedules.py::test_monthly_backtest_is_deterministic_under_hash_seed \
    tests/test_portfolio_schedules.py::test_scheduled_backtest_is_deterministic \
    tests/test_strategy.py::test_fingerprint_deterministic_under_hash_seed \
    tests/test_research_reporting.py::test_report_determinism_under_hash_seed \
    tests/test_demo_data.py::test_digest_is_deterministic_and_pinned \
    tests/test_demo_service.py::test_valid_strategy_has_stable_canonical_json_and_economic_fingerprint \
  || break
done
```

Disposable demo checks (synthetic data only; use new directories outside the
checkout; both scripts and their flags exist):

```bash
uv run python scripts/demo_research.py --output-dir "$(mktemp -d)/demo-out"
uv run equitytrace --help
uv run --extra demo python scripts/launch_demo.py --prepare-only --directory "$(mktemp -d)/demo-db"
```

State plainly in the E6 record what was **not** run (real-browser and
cross-platform checks, GitHub CI for the final SHA until it exists).

Offline refusal evidence for E5 (permitted for agents; no process is killed):

```bash
uv run pytest tests/test_sec_recovery_auth.py::test_real_cli_refuses_before_creating_output -q
```

Pass criteria: every command exits 0, `git status --porcelain` is empty
afterwards, and no new file under `src/equitytrace`, `uv.lock` or
`pyproject.toml` exists untracked. Record the exact head SHA next to the result.

If any step fails, stop and report the failing command and its output; do not
edit pinned files to make it pass.

## 5. Complete-diff re-review (spec E6 item 6)

```bash
git diff origin/main...HEAD --stat | tail -5
git diff origin/main...HEAD | grep -nEi '(api[_-]?key|secret|token|password|BEGIN (RSA|OPENSSH))' | head   # review each hit by hand
git ls-files | grep -E '\.(duckdb|db|sqlite|json)$' | grep -vE '^(examples|tests|docs)/' || true         # no generated data or private evidence
git ls-files '*.pyc' '__pycache__'                                                                      # must print nothing
```

Also reconcile, against the exact combined head SHA recorded in step 3.3,
the documents the spec names: `PROJECT.md`, `docs/releases/v1.0-readiness.md`,
`docs/releases/v1.0.0.md`, `docs/roadmap.md`, `docs/PROJECT_MAP.md`,
`docs/DEVELOPMENT_HANDOFF.md`. `docs/releases/v1.0-readiness.md` still says
`PINNED_TREES` preserved at `240d3c0`; after #92 it must say `0d77ac3`.
(`PROJECT.md` and `AGENTS.md` are owner-managed: propose edits to the owner, do
not make them.)

## 6. Regenerate the E4 / E5 authorization packages after #92 lands

What #92 already did: `docs/verification/v1-e4-authorization-package.md` and
`docs/verification/v1-e5-authorization-package.md` templates now show
`production_sha` `0d77ac3b…` and `src_tree` `a2bb5a61…`. Confirm on the landed head:

```bash
grep -n 'production_sha\|src_tree' docs/verification/v1-e4-authorization-package.md docs/verification/v1-e5-authorization-package.md
uv run pytest tests/test_e4_authorization_package.py -q     # keeps the E4 template in step with scripts/capacity_execute.py
```

What still needs regenerating (all bind to the old `d3a7d01` / `240d3c0` and are
stale once #92 lands):

1. **The qualification package (PR #72, branch `qual/e4-e5-packages-2026-12-18`,
   directory `docs/qualification/v1-rc-2026-12-17/`).** Its
   `candidate-identity.json`, `e4-package.md`, `e5-package.md`, both
   authorization-request drafts and `SHA256SUMS` name candidate `d3a7d01`, pin
   `240d3c0f…` and `src/equitytrace` `6d43cdbd…`. Re-issue it against the new
   head (new directory name, new identity file, new digests). Its README holds
   the stdlib-only identity check; run it with the new head and expect
   `mismatches: 0`. Review it independently; do not reuse PR #72's reviews.
2. **Harness digests.** `scripts/qualify_sec_capacity.py` changed in #92, so any
   recorded E4 digest must be recomputed. `scripts/qualify_sec_recovery.py` did
   not change in #92 (verified), so the E5 `harness_sha256` should still be
   `5e1f071a0427011fca0285b014cc1fec1387b3dc0d74d9f4f9fbe189cef0da62`; confirm
   rather than assume:
   ```bash
   git show HEAD:scripts/qualify_sec_recovery.py | sha256sum      # LF content, not a Windows autocrlf checkout
   PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_recovery.py --plan   # prints authorization.harness_sha256
   ```
   Use an LF checkout in the guest (`git -c core.autocrlf=false clone ...`);
   with autocrlf the E5 preflight hashes a different file and refuses.
3. **E4 manifests.** Regenerate and independently review, outside the checkout,
   from the private October 29 snapshot (commands from the package/checklist):
   ```bash
   PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_capacity.py --plan
   PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_capacity.py --self-check --output /tmp/et-e4-selfcheck-$$
   PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_capacity.py \
     --generate-manifests --review /path/to/private/review \
     --snapshot /path/to/private/snapshot-20261029T053350Z --output /path/outside/repo/e4-manifests
   PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_capacity.py \
     --verify-evidence --review /path/to/private/review \
     --snapshot /path/to/private/snapshot-20261029T053350Z
   PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_recovery.py --plan
   PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_recovery.py --self-check --output /absolute/path/outside/repo/e5-selfcheck-$(date -u +%Y%m%dT%H%M%SZ)
   ```
   Generate twice; the two outputs must be byte-identical except the recorded
   code identity (owner packet section 3). Expected difference from the older
   reviewed manifests: only the recorded code head/pin fields. These commands
   read the private snapshot; they do not fetch anything.
4. **The two owner JSON files** (`e4-authorization.json`, `e5-authorization.json`)
   are **written and signed by the owner only**, outside the checkout, from the
   templates in `v1-e4-authorization-package.md` and
   `v1-e5-authorization-package.md`. An agent prepares the *fill-in values* list
   (`harness_head` = the section 3.3 head; `production_sha`, `src_tree` as above;
   `guest.identifier` from `read_guest_facts()` inside the guest; E5
   `harness_sha256` from `--plan`) and nothing else. An E4 file can never
   authorize E5 (different schema and statement).

Commit regenerated package documents **before** recording `harness_head`: the
authorization pins `git rev-parse HEAD` of a clean checkout, so any later commit
(for example adding the package files) changes the head and invalidates the file.

## 7. Stop points (summary)

| # | Gate | Who | What is blocked until yes |
| --- | --- | --- | --- |
| STOP 1 | Land #92 (merge commit) | Owner | Everything after section 3.2. No agent merges. |
| STOP 2 | Independent APPROVE of the exact combined head, with exact-head CI green and the section 4 results recorded | Independent reviewer, then owner accepts E6 | Starting the guest-side qualification prep |
| STOP 3 | Start or use the Hyper-V guest (`et-e4-qual-01`) | Owner | Any VM start by an agent is out of scope; guest measurements in section 6 step 3 need it |
| STOP 4 | Independent review of the regenerated manifests/oracles and the guest evidence (4096 MiB fixed, Dynamic Memory off, zero swap, isolated disk) | Independent reviewer | Asking the owner for E4 authorization |
| STOP 5 | E4 authorization: owner writes the external `equitytrace-capacity-authorization-v1` file and runs `--execute-authorized` once (`v1-e4-authorization-package.md` section 3) | Owner only | The nine-case matrix. Agents never run `--execute-authorized`, never retry. |
| STOP 6 | E5 authorization: separate `equitytrace-recovery-authorization-v1` file, one run (`v1-e5-authorization-package.md` section 3) | Owner only | Process termination. E4 approval does not cover it. |
| STOP 7 | E7: protected-branch integration, merge, annotated `v1.0.0` tag, GitHub Release, any paid or live-provider use | Owner only | Release. Blocked until E4, E5 and E6 are independently approved. |

Things an agent never does in this runbook: run E4, E5, any capacity matrix or
`--execute-authorized`; fetch live SEC/provider data; start a VM; merge, retarget,
close or force-push any PR; change research results (#22, #23, #26); touch
`.github/`, `.env*`, `AGENTS.md`, `PROJECT.md`; or commit authorization JSON,
private snapshot data, databases or output directories.

## 8. Open items to settle before STOP 1

- **#92 pending evidence.** The PR text says the `joint-boundary` and
  `text-concentration` memory cells and the Linux run at `9f66f21` were pending
  because the host restarted. Ask for them on the PR.
- **#71** (`fix/windows-posix-path-in-pin-test`, based on the candidate, 3 files:
  `scripts/capacity_split.py`, two test files) fixes Windows-only test failures
  in the pin test and the split-worker PID. It touches only harness and tests,
  not the pinned paths. It needs its own review and an owner decision on whether
  it joins the combined candidate; this runbook does not assume it does.
- **#72** (qualification packages) is stale after #92 (section 6 item 1).
- **Ancestry.** The candidate does not contain the PR head SHAs of #56, #58 and
  #64 as ancestors (section 0). The E6 record should say "content verified by
  identical tree to #55 head", not "merged".
