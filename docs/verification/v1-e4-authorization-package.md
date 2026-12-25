# EquityTrace v1.0 — E4 Capacity Qualification Authorization Package

**Status:** **PREPARATION TEMPLATE — NOT AUTHORIZED.** Agents must never fill in, sign, or execute this package.
**Earlier runs:** run 01 failed on 2026-12-21, run 02 was stopped by the owner, and run 03 passed on 2026-12-25 (EquityTrace #59). E4 is accepted by the owner with stated deviations; see [readiness](../releases/v1.0-readiness.md). All three authorizations are spent. A new run needs a new authorization file and a new output directory; `e4-capacity-run-01` to `e4-capacity-run-03` are already used.
**Pin Hold:** Held PRs `#49` and `#50` remain excluded until after E4 (or require explicit full re-pin per `v1-e2-e3-e4-owner-packet.md` §7).

---

## 1. Pre-Flight Checklist (Run Inside Verified 4-GiB Swap-Free Linux Guest)

1. Confirm clean checkout & untouched `PINNED_TREES`:
   ```bash
   git status --porcelain                       # must be empty
   git rev-parse HEAD                           # record exact <HARNESS_HEAD>
   uv lock --check --offline
   PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_capacity.py --plan
   PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_capacity.py --self-check --output /tmp/et-e4-selfcheck-$$
   ```
2. Generate deterministic offline manifests outside the checkout from the verified private October 29 snapshot (`snapshot-20261029T053350Z`):
   ```bash
   PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_capacity.py \
     --generate-manifests \
     --review /path/to/private/review \
     --snapshot /path/to/private/snapshot-20261029T053350Z \
     --output /path/outside/repo/e4-manifests
   PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_capacity.py \
     --verify-evidence \
     --review /path/to/private/review \
     --snapshot /path/to/private/snapshot-20261029T053350Z
   ```
3. Verify Linux guest environment facts & clear blocked env vars (`EQUITYTRACE_*`, `FILINGEDGE_*`, `PYTHONPATH`, `PYTHONHOME`, `PYTHONSTARTUP`, `PYTHONINSPECT`):
   ```bash
   env -i PATH="$PATH" HOME="$HOME" \
     PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -c \
     'import sys, json; sys.path.insert(0, "scripts"); from capacity_execute import read_guest_facts; print(json.dumps(read_guest_facts(), indent=2))'
   ```
   Confirm `"supported": true`, `"swap_total_bytes": 0`, `"swap_devices": []`, `"memory_total_bytes"` in `[3758096384, 4294967296]`, and copy `"observed_identifier"` into `guest.identifier`.

---

## 2. Owner-Written External Authorization File (`<OUTSIDE_REPO>/e4-authorization.json`)

Write this file **outside** the repository checkout, replacing only placeholder values (`<...>`) without changing `statement`, `production_sha`, `src_tree`, `evidence`, or `case_ids` order:

```json
{
  "schema": "equitytrace-capacity-authorization-v1",
  "statement": "I authorize exactly one invocation of qualify_sec_capacity.py --execute-authorized for the nine frozen capacity cases, on the stated guest, against the stated commit and evidence, writing to the stated new directory. No retry is authorized, no process termination is authorized, and a failed or inconclusive case ends the run.",
  "harness_head": "<EXACT_40_HEX_GIT_HEAD>",
  "production_sha": "5d783550aa2efa68e53c180794ee16f9ffb8516d",
  "src_tree": "4a242c2228831c2bc4e86fc064b8cd57c476ee84",
  "evidence": {
    "package_id": "review-snapshot-20261029T053350Z-v1",
    "snapshot_final_manifest_sha256": "87231b458d5fd5bd445365e7a77ac5983c029988f7d5bbfac63bdcc115c3bcdf",
    "design_pin": "92902bb5c04c34fe023da5c854f88bfe30a21e5b"
  },
  "output_directory": "/absolute/path/outside/repo/e4-capacity-run-02",
  "guest": {
    "system": "Linux",
    "machine": "<x86_64_or_aarch64_matching_uname_m>",
    "memory_total_min_bytes": 3758096384,
    "memory_total_max_bytes": 4294967296,
    "identifier": "<EXACT_OBSERVED_IDENTIFIER_FROM_DRY_PROBE>"
  },
  "case_ids": [
    "corpus-AAPL",
    "corpus-BRK-B",
    "corpus-F",
    "corpus-JNJ",
    "corpus-MSFT",
    "corpus-NVDA",
    "corpus-XOM",
    "joint-boundary",
    "text-concentration"
  ],
  "authorized_by": "<OWNER_NAME>",
  "authorized_at": "<YYYY-MM-DDTHH:MM:SS+00:00>",
  "expires_at": "<YYYY-MM-DDTHH:MM:SS+00:00>"
}
```

*(Note: `authorized_at` and `expires_at` must be timezone-aware ISO-8601 timestamps spanning at most 7 days, and `output_directory` must be an absolute path that does NOT exist beforehand. `authorized_by`, `output_directory` and the `guest` text fields are rejected as placeholders if they contain `<`, `>`, or the words `OWNER`, `TODO` or `FILL` in any letter case — write a name/ticket such as `J. Doe, release ticket 123`, not `Owner: J. Doe`. `tests/test_e4_authorization_package.py` keeps this template in step with `scripts/capacity_execute.py`.)*

---

## 3. Authorized Execution Command (Owner Only)

```bash
env -i PATH="$PATH" HOME="$HOME" PYTHONDONTWRITEBYTECODE=1 \
  .venv/bin/python scripts/qualify_sec_capacity.py \
  --execute-authorized \
  --review /path/to/private/review \
  --snapshot /path/to/private/snapshot-20261029T053350Z \
  --output /absolute/path/outside/repo/e4-capacity-run-02 \
  --authorization /absolute/path/outside/repo/e4-authorization.json
```

Preserve all generated files alongside `execution.json` and `SHA256SUMS` outside the repository checkout.
