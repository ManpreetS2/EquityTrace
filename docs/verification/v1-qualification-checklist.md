# EquityTrace v1.0 — E4 and E5 qualification checklist

Status: **not required for v1.0.0** (owner decision, 2026-12-25; see
[readiness](../releases/v1.0-readiness.md)). E4 never passed and E5 was never run. Keep this
checklist for a later run. E4 and E5 are separate owner-authorized gates.
No checkout instruction, dry probe, normal recovery control, or manifest
generation authorizes qualification or process termination.

## Common prerequisites

1. Start from the exact RC base approved for the run.
   ```bash
   git status --porcelain
   git rev-parse HEAD
   git rev-parse HEAD | grep -E '^[0-9a-f]{40}$'
   ```
   The candidate branch is `candidate/equitytrace-v1-rc-2026-12-17`. The content of
   PR #56, PR #58 and PR #64 is already in it; do not merge those PRs again. Run the
   complete release gate on the exact head and record it before any qualification
   decision.
2. Verify production pins and required offline tools.
   ```bash
   uv lock --check --offline
   uv sync --all-groups --no-editable --locked
   ```
3. Keep private evidence and all generated authorization/evidence files outside
   the checkout. Never commit credentials, private SEC payloads, databases,
   authorization JSON, or output directories.
4. Clear protected environment variables before any qualifying run.
   ```bash
   env -i PATH="$PATH" HOME="$HOME" \
     PYTHONDONTWRITEBYTECODE=1 env | sort
   ```
   Confirm no `EQUITYTRACE_*`, `FILINGEDGE_*`, `PYTHONPATH`,
   `PYTHONHOME`, `PYTHONSTARTUP`, or `PYTHONINSPECT` variables are present.

## E4 — SEC capacity qualification

### 1. Prepare and verify the guest

Use one dedicated Hyper-V Ubuntu guest, fixed at 4096 MiB RAM and 0 swap.
Windows host competition must be stopped and the guest must use an isolated
disk image. The guest platform must be independently measured; Docker, WSL,
Lima, container flags, or host memory alone are not qualification evidence.

Two kinds of evidence are required, and neither substitutes for the other:

- **Owner-supplied, host side (Hyper-V).** Guest self-measurement cannot prove
  these, and the harness does not observe them. Record them from the Hyper-V
  host before any authorization is requested: the VM name and identity
  (including its Hyper-V VM ID), the assigned startup memory of exactly
  4096 MiB, **Dynamic Memory disabled**, the guest CPU architecture
  (`x86_64` or `aarch64`), the virtual-disk path isolated from other
  workloads, and confirmation that no competing workload runs on the host
  during the run.
- **Guest-observed (inside Linux).** The commands below prove only what the
  guest itself reports: memory total, swap, machine identifier, and cgroup
  limit. A guest reading of about 4 GiB does not show that the memory is
  fixed rather than dynamic, nor which hypervisor or VM it is.

The authorization's `guest.identifier` is the guest-observed machine
identifier; the owner-supplied host-side facts are recorded alongside the run
evidence and reviewed independently, not inferred from the guest.

Verify the guest-observed facts inside Linux:

```bash
uname -s -m
cat /proc/meminfo | grep -E 'MemTotal|SwapTotal'
cat /proc/swaps
swapon --show
cat /etc/machine-id
env -i PATH="$PATH" HOME="$HOME" \
  PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -c \
  'import sys, json; sys.path.insert(0, "scripts"); from capacity_execute import read_guest_facts; print(json.dumps(read_guest_facts(), indent=2))'
```

Stop unless:

- `MemTotal` is in `[3758096384, 4294967296]`
- `swap_total_bytes` is `0`
- `swap_devices` is empty
- `supported` is `true`
- `/proc/swaps` and `swapon --show` show no swap

Record the observed machine identifier verbatim. It is not a secret.

### 2. Prepare the exact harness and private evidence

From the verified checkout:

```bash
git status --porcelain
git rev-parse HEAD
git diff --check

PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_capacity.py --plan
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_capacity.py \
  --self-check \
  --output /tmp/et-e4-selfcheck-$$
```

Generate and independently review deterministic offline manifests:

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

Do not substitute October 27 data or a newly fetched provider snapshot.

### 3. Wait for independent review and separate owner authorization

Required before execution:

- independent APPROVE for the candidate SHA and adapter
- independent review of generated manifests and oracles
- exact 4-GiB guest evidence
- frozen nine-case matrix
- a non-existent absolute output directory outside the checkout
- an owner-signed `equitytrace-capacity-authorization-v1` JSON
- a bounded authorization window of at most seven days

The owner-signed file must use the exact template in
`v1-e4-authorization-package.md`. It must not be created or signed by an
agent.

### 4. Authorized execution — owner only

```bash
env -i PATH="$PATH" HOME="$HOME" PYTHONDONTWRITEBYTECODE=1 \
  .venv/bin/python scripts/qualify_sec_capacity.py \
  --execute-authorized \
  --review /path/to/private/review \
  --snapshot /path/to/private/snapshot-20261029T053350Z \
  --output /absolute/path/outside/repo/e4-capacity-run-02 \
  --authorization /absolute/path/outside/repo/e4-authorization.json
```

Preserve `execution.json`, `SHA256SUMS`, and every generated matrix/evidence
artifact outside the checkout. A failed or inconclusive case ends the run;
no retry is authorized.

## E5 — crash and process-termination qualification

E5 is independently authorized and must not be performed merely because E4
passed.
Run it only against final production ingestion code after any capacity-related
repair is final. Its authorization remains separate from E4.

### 1. Normal-only preflight

Use a clean checkout and a new output path outside the checkout:

```bash
git status --porcelain
git rev-parse HEAD

PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_recovery.py --plan

PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_recovery.py \
  --self-check \
  --output /absolute/path/outside/repo/e5-selfcheck-$(date -u +%Y%m%dT%H%M%SZ)
```

Confirm `matrix.json` reports:

- `status: "normal_controls_only"`
- `termination_executed: false`
- six normal cases represented

Refusal check. Agents must not invoke `--execute-authorized`, even without
an authorization file. For agents, the permitted evidence is the existing
automated regression, which runs the real CLI without a token and asserts exit
`2` with the output directory not created:

```bash
uv run pytest tests/test_sec_recovery_auth.py::test_real_cli_refuses_before_creating_output -q
```

**Owner-only (optional):** the owner may additionally run the direct no-token
smoke check; it must exit `2` before output creation or worker spawn.

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_recovery.py \
  --execute-authorized \
  --output /tmp/e5-refuse-$$
echo "exit=$?"
test ! -e /tmp/e5-refuse-$$
```

### 2. Wait for separate owner authorization

Required before termination:

- independent review of all six frozen cases
- exact candidate/harness SHA
- exact harness SHA-256
- accepted production SHA and source tree
- clean checkout and live pinned-tree verification
- a new absolute output directory outside the checkout
- an owner-signed `equitytrace-recovery-authorization-v1` JSON
- timezone-aware authorization window of at most seven days
- no retry authorization

The owner-signed file must use the exact template and verbatim statement in
`v1-e5-authorization-package.md`. It must not be created or signed by an
agent. E4 authorization cannot authorize E5.

### 3. Authorized crash execution — owner only

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/qualify_sec_recovery.py \
  --execute-authorized \
  --output /absolute/path/outside/repo/e5-crash-run-01 \
  --authorization /absolute/path/outside/repo/e5-authorization.json
```

Preserve all generated markers and `synthetic.duckdb` outside the checkout.
An ACK race or missing phase coverage is **INCONCLUSIVE**, never PASS.
No automatic retry may conceal an inconclusive result.

## Release stop conditions

Do not run the authorized commands, merge protected branches, retarget PRs,
rewrite remote history, create the tag, or publish the GitHub Release without
the corresponding explicit owner decision. E4 and E5 results only become
release evidence after independent review.
