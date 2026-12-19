# Preparation evidence — Windows host, 2026-12-18

Non-executing self-checks run against candidate commit
`d3a7d0161b7f942477110925ce937dfa81ce34e2`, in a fresh clone of
`ManpreetS2/EquityTrace`, detached at that commit and clean
(`git status --porcelain --untracked-files=all` empty before and after every
check). No E4 or E5 qualification was run. `--execute-authorized` was not
invoked by any command. No process was terminated, no VM was created or
started, no live provider was contacted, and nothing was spent.

Host: Windows 11 Pro 10.0.26300 x64; CPython 3.12.14; uv 0.13.6; Git
2.49.0.windows.1. No `EQUITYTRACE_*`, `FILINGEDGE_*`, `PYTHONPATH`,
`PYTHONHOME`, `PYTHONSTARTUP` or `PYTHONINSPECT` variable was set. Every
Python command used `PYTHONDONTWRITEBYTECODE=1`. Local paths are shown as
`<SCRATCH>`, `<UV_CACHE>` and `<CHECKOUT>`; output directories were new and
outside the checkout.

**Line endings.** The clone was first made with the host default
`core.autocrlf=true`, and `10-…` records `--plan` from that checkout. The clone
was then re-checked-out with `core.autocrlf=false`, so that working files equal
the Git blobs (LF), and every other check ran on the LF checkout.

| File | Check | Result |
|---|---|---|
| `01-uv-lock-check.txt` | `uv lock --check --offline` | exit 0, 81 packages |
| `02-uv-sync.txt` | `uv sync --all-groups --no-editable --locked` | exit 0 |
| `10-e5-plan-autocrlf-true-checkout.txt` | E5 `--plan` on the CRLF checkout | exit 0; `harness_sha256` `58dcae38…`, **not** the canonical `5e1f071a…`. A CRLF checkout would be refused by the E5 preflight |
| `20-e4-plan.txt` | `qualify_sec_capacity.py --plan` | exit 0; `NOT_AUTHORIZED`; `guest_platform` `SELECTED, UNVERIFIED: dedicated Hyper-V Ubuntu guest, fixed 4096 MiB, zero swap; …` |
| `21-e4-help.txt` | `qualify_sec_capacity.py --help` | exit 0 |
| `22-e5-plan.txt` | `qualify_sec_recovery.py --plan` | exit 0; `termination_authorized: false`; `harness_sha256` `5e1f071a…cef0da62` |
| `23-e5-help.txt` | `qualify_sec_recovery.py --help` | exit 0 |
| `24-vfe-help.txt` | `verify_fresh_environment.py --help` | exit 0 |
| `25-vfe-validate-only-after-sync-refused.txt` | `--validate-only` after `uv sync` | exit 2, `REFUSED: ignored additions or artifacts exist under src` (the sync's `src/equitytrace.egg-info`); correct fail-closed result. That directory does not affect the production pin (checked: `pin_matches` stays true) |
| `26-vfe-validate-only.txt` | `--validate-only`, expected SHA `d3a7d01…`, after removing ignored build output under `src/` | exit 0, `preflight accepted; no environment created`; output directory not created |
| `27-vfe-validate-only-wrong-sha.txt` | `--validate-only` with an all-zero SHA (negative control) | exit 2, `checkout HEAD does not match expected SHA` |
| `28-e4-self-check.txt`, `e4-self-check.json` | `qualify_sec_capacity.py --self-check` (tiny offline stand-ins; not capacity evidence) | exit 0, `controls_passed`; `pin_matches: true`; head `d3a7d01…`, clean; `process_termination_executed: false` |
| `29-e5-self-check.txt`, `e5-self-check-matrix.json`, `e5-self-check-environment.json` | `qualify_sec_recovery.py --self-check` (normal exit controls only) | exit 0; `normal_controls_only`; `termination_executed: false` for the run and all six cases; no `termination.json` written; `environment.json` `harness_sha256` `5e1f071a…`, head `d3a7d01…`, clean, `termination_authorized: false` |
| `30-self-check-summary.txt` | summary of the two self-check outputs | — |
| `31-guest-facts-windows-host.txt` | `read_guest_facts()` | `supported: false` (Windows), as designed; this host is not qualification evidence |
| `32-e5-refusal-regression.txt` | `test_sec_recovery_auth.py::test_real_cli_refuses_before_creating_output` | passed |
| `33-e5-authorization-flag-rejected-outside-execute.txt` | `qualify_sec_recovery.py --plan --authorization does-not-exist.json` | exit 2, `--authorization applies only to --execute-authorized` |
| `34-targeted-tests.txt` | `test_sec_recovery_harness.py`, `test_sec_recovery_auth.py`, `test_e4_authorization_package.py` | 88 passed |
| `35-e4-authorization-unit-tests.txt` | `test_capacity_split.py::test_validate_authorization_and_evaluate_guest_matrix`, `::test_run_authorized_refuses_inprocess_and_runs_stub_with_checksums` (stub executor and injected guest probe) | 2 passed |
| `36-capacity-split-tests-windows.txt` | `tests/test_capacity_split.py` | 9 passed, 3 failed. Known Windows-only failures (#66, #69): the venv launcher starts the interpreter as a child, so the worker's reported pid differs and the identity check fails closed by design |
| `37-partial-review-package-digests.txt` | digests of the partial review archive on this host compared with `scripts/capacity_evidence.py` | 3 of 11 files present, all match; `SHA256SUMS` lists exactly the 11 pinned entries; matrix case ids equal `FROZEN_CASE_IDS` (9 / 55 / 56) |
| `38-bytecode-caches-in-preparation-clone.txt` | listing of `__pycache__`/`.pyc` in the preparation clone after the checks above (added after review) | 32 entries under `src`/`scripts`/`tests` and 627 under `.venv`. The earliest surviving modification time is 21:54:14Z, after the self-checks finished (21:48:56Z and 21:49:30Z). The caches came from test-collection runs made without `PYTHONDONTWRITEBYTECODE` and from helper scripts run with `python -I`, which ignores it |
| `SHA256SUMS` | sha256 of every file above | `sha256sum -c SHA256SUMS` |

**Bytecode caveat.** These checks used `PYTHONDONTWRITEBYTECODE=1` but not a
private `PYTHONPYCACHEPREFIX`. A modification time shows only the last write,
so `38-…` does not prove that no cache existed while earlier checks ran. That
is acceptable for preparation evidence, which this is. The qualifying runs
must follow the bytecode control in `e4-package.md` §1.1 and `e5-package.md`
§1.1.

## Checks that only the Linux guest can perform

These checks cannot produce qualifying evidence on this Windows host and were
not attempted, except where a row above records a designed refusal:

- `read_guest_facts()` with `supported: true`, `/proc/meminfo`, `/proc/swaps`,
  `swapon --show`, `/etc/machine-id`, `systemd-detect-virt`, SMBIOS UUID: all
  guest-observed E4 evidence.
- Hyper-V host evidence (`Get-VM`, `Get-VMMemory`, …): this needs the guest
  to exist and an elevated session. The Hyper-V role has since been installed
  and its services are running (see `../guest-provisioning-2026-12-18/`). The
  owner captures this evidence per `e4-package.md` §3.2.
- The worker/controller split (`tests/test_capacity_split.py` worker tests and
  E4 execution itself): fails closed on Windows by design.
- `--verify-evidence` and `--generate-manifests`: they need the full private
  review package and the snapshot, which are not on this host. They are
  platform-independent and can also run on the owner's machine that holds the
  snapshot, but the E4 run uses them from the guest.
- `verify_fresh_environment.py` without `--validate-only` (creates an
  environment) and the owner-only direct no-token E5 smoke check.
- `qualify_sec_capacity.py --execute-authorized` and
  `qualify_sec_recovery.py --execute-authorized`: owner-only, after separate
  authorization.
