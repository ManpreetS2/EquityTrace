# E4 — SEC capacity qualification package

**Status: PREPARATION ONLY — NOT AUTHORIZED, NOT RUN.**
Binds to candidate commit `d3a7d0161b7f942477110925ce937dfa81ce34e2`
(tree `75bb04de1802a1a5ca5a2d61642ade38eb10eccb`). Digests:
[`candidate-identity.json`](candidate-identity.json). Execution needs, in this
order: independent review of this package, the host and guest evidence in §3,
independent approval of the generated manifest at this commit (§4), and a
separate owner-signed `equitytrace-capacity-authorization-v1` document (see
[`e4-authorization-request-draft.md`](e4-authorization-request-draft.md)).

**Pending artifacts are not accepted by reviewing this package.** The
artifacts listed in §4.2 do not exist yet or were not available to re-hash
here. A review or approval of this package is not their acceptance. The stop
conditions in §4, §6 and §7 stay in force until each of them has been obtained
and independently verified.

Governing documents at the candidate (unchanged by this package):
`docs/releases/v1.0-completion-spec.md`,
`docs/verification/v1-e4-authorization-package.md`,
`docs/verification/v1-qualification-checklist.md`. Where this package and
those documents differ, the candidate documents and the code win, and the
difference is a review finding.

## 1. Candidate identity

| Item | Value | How it is checked at run time |
|---|---|---|
| `harness_head` | `d3a7d0161b7f942477110925ce937dfa81ce34e2` | `capacity_execute.validate_authorization` requires it to equal `git rev-parse HEAD` on a clean tree (`git status --porcelain --untracked-files=all` empty) |
| `production_sha` | `240d3c0f8b4d04b9f1d667e73b16b15b445820ac` | must equal `capacity_code_pin.PRODUCTION_SHA` |
| `src_tree` | `6d43cdbd5bd21d872a84a1bc7a3de5bf5a41f876` | must equal `PINNED_TREES["src/equitytrace"]`; `require_pin` also checks `uv.lock` `436ef02a…` and `pyproject.toml` `41beabe6…` live and refuses untracked importable files under the pinned paths, but deliberately exempts ignored `__pycache__/*.pyc` (see §1.1) |
| `uv.lock` sha256 | `9bcf8f65921787494e5d5fc9dd7454595310acc92b22cacde4241c0336f8a889` | `uv lock --check --offline`, plus the pinned blob id |
| `scripts/qualify_sec_capacity.py` sha256 | `7844d94d3c024b4a0e2c56cad02ef6007bb8abfd9caecf14c3bdd926e0893183` | informational; covered by `harness_head` |
| Python | CPython 3.12 (`.python-version`); 3.12.14 was used for the Windows preparation evidence | recorded in `execution.json` via the guest facts |

The E4 template has no `harness_sha256` field; the harness is bound by
`harness_head` together with the clean-tree check.

### 1.1 Bytecode and runtime identity

A clean tree and matching pins do not by themselves prove that every imported
module was compiled from the pinned source bytes:

- `.gitignore` ignores `__pycache__/` and `*.py[cod]`, so `git status` does not
  show them, and `capacity_code_pin.untracked_production_files` deliberately
  exempts `__pycache__/*.pyc|.pyo` (`scripts/capacity_code_pin.py:45-67`).
- `PYTHONDONTWRITEBYTECODE=1` stops writes, not reads. Python loads an
  existing cached `.pyc` whose recorded source metadata matches.
- Ordinary commands create caches. On the preparation host they were created
  in the clone by test-collection runs made without `PYTHONDONTWRITEBYTECODE`,
  and by helper scripts run with `python -I`, which ignores that variable (see
  the evidence README).

**Control: required for every Python invocation in this package**, including
probes, the installation control and regression tests. Define the two
functions below once per `bash` shell. Every dependent command is chained to
them with `&&` (or placed inside an `if`), so a failed check stops the chain.
Do not separate them with newlines or `;`. A function that returns non-zero
means **stop**: record its output and do not run the dependent command.

```bash
fresh_pycache() {     # new private prefix that does not exist yet, plus no bytecode writes
  local parent
  parent="$(mktemp -d "${TMPDIR:-/tmp}/et-pyc.XXXXXXXX")" || { echo "PYCACHE-FAILED: mktemp"; return 2; }
  export PYTHONPYCACHEPREFIX="$parent/prefix"
  export PYTHONDONTWRITEBYTECODE=1
  unset UV_COMPILE_BYTECODE
  if [ -e "$PYTHONPYCACHEPREFIX" ]; then echo "PYCACHE-FAILED: prefix exists"; return 2; fi
  echo "PYCACHE-OK: $PYTHONPYCACHEPREFIX (absent)"
}
check_no_bytecode() { # usage: check_no_bytecode DIR...; run from the checkout root
  # Exit 0 only after a complete scan of every named directory found nothing.
  # Exit 1: bytecode found. Exit 2: scan incomplete (missing directory, traversal error).
  local d err out rc
  [ "$#" -gt 0 ] || { echo "SCAN-FAILED: no directories named"; return 2; }
  for d in "$@"; do
    [ -d "$d" ] || { echo "SCAN-FAILED: missing directory $d"; return 2; }
  done
  err="$(mktemp)" || { echo "SCAN-FAILED: mktemp"; return 2; }
  out="$(find "$@" \( -type d -name __pycache__ -o -type f -name '*.py[co]' \) -print 2>"$err")"
  rc=$?
  if [ "$rc" -ne 0 ] || [ -s "$err" ]; then
    echo "SCAN-FAILED: find reported errors (exit $rc)"; cat "$err"; rm -f "$err"; return 2
  fi
  rm -f "$err"
  if [ -n "$out" ]; then printf 'BYTECODE-PRESENT:\n%s\n' "$out"; return 1; fi
  echo "NO-BYTECODE: complete scan of $*"
}
```

**Directories required at each stage.** The check names its directories
explicitly, and every named directory must exist:

- before `uv sync` (fresh clone): `check_no_bytecode src scripts tests`;
- after `uv sync` and before and after every qualification invocation:
  `check_no_bytecode src scripts tests .venv`.

A missing directory, an unreadable subtree, or any `find` error output is an
incomplete scan (exit 2), never success. The error output is printed and must
be kept with the transcript.

`PYTHONPYCACHEPREFIX` is not on the forbidden-environment list of either
preflight, so setting it does not cause a refusal. Commands that start with
`env -i` must pass it through explicitly, as §3.3 and §5 do.

**What this covers.** With `PYTHONPYCACHEPREFIX` set, CPython looks for and
writes cached bytecode only under that prefix, never in `__pycache__` beside
the sources. The prefix does not exist and nothing may be written, so every
non-frozen module the process imports (checkout code, installed
dependencies, standard library) is compiled from its source file in memory.
This applies to the E4 controller (`--plan`, `--self-check`,
`--verify-evidence`, `--generate-manifests` and the controller of
`--execute-authorized`), to the guest-facts probe, to
`verify_fresh_environment.py` and to pytest.

**What it does not cover, and how the gap is handled:**

1. **The capacity worker.** It is started as `python -I -B worker`
   (`scripts/capacity_split.py:126-134`). `-I` makes Python ignore every
   `PYTHON*` environment variable, `PYTHONPYCACHEPREFIX` included, and `-B`
   only stops writes. The worker therefore reads any existing `__pycache__`
   beside the sources it imports. For the checkout and `.venv`, this is closed
   procedurally: `check_no_bytecode` must pass immediately before step 5, and
   nothing writes bytecode during the run (the controller runs with
   `PYTHONDONTWRITEBYTECODE=1`, the worker with `-B`). `check_no_bytecode`
   must pass again after the run.
2. **The interpreter's own standard library.** It ships precompiled, lives
   outside `.venv`, and the worker reads those caches. It is trusted as part
   of the interpreter distribution. Record `readlink -f .venv/bin/python`,
   `sha256sum "$(readlink -f .venv/bin/python)"` and `.venv/bin/python -VV`
   with the run evidence. Frozen modules compiled into the interpreter binary
   are covered by the same record.
3. **Installed dependencies.** `uv sync --locked` checks the lockfile hashes
   when it installs into `.venv`. The installed files are not re-hashed at run
   time. Use a `.venv` created fresh for this checkout and used only by the
   commands in §5. `uv` does not compile bytecode unless asked
   (`UV_COMPILE_BYTECODE` is unset above), so after a fresh sync
   `check_no_bytecode` is expected to pass for `.venv` too. If it does not,
   stop and report; do not delete files by hand.

Closing gap 1 or 2 technically, for example by giving the worker an explicit
`-X pycache_prefix=…`, would be a candidate code change. It would need its own
review and refreshed exact-SHA evidence, and it is not proposed here.

**Ordering.** The qualification checkout (`~/et-e4-run`) is used only for §5
steps 1–5. Regression tests run in a separate clone (`~/et-e4-regress`) with
its own `.venv`, so no command outside the qualification sequence runs in the
qualification checkout. The Windows preparation evidence was produced with
`PYTHONDONTWRITEBYTECODE=1` but without this control. It is preparation
evidence only.

## 2. Oracles and corpus manifests

The run uses only the private October 29 snapshot and its review package.
Public Git carries their digests, never their bytes.

| Identity | Value | Source of the pin |
|---|---|---|
| `package_id` | `review-snapshot-20261029T053350Z-v1` | `scripts/capacity_evidence.py` `PACKAGE_ID` |
| Snapshot `FINAL-SHA256SUMS.json` sha256 | `87231b458d5fd5bd445365e7a77ac5983c029988f7d5bbfac63bdcc115c3bcdf` | `SNAPSHOT_FINAL_MANIFEST_SHA256` |
| `design_pin` | `92902bb5c04c34fe023da5c854f88bfe30a21e5b` | `DESIGN_PIN` |
| Snapshot contents | 75 manifest entries; 24 recorded responses, each decoded body re-hashed | `verify_snapshot` |

Review package (all 11 files must match; `SHA256SUMS` must list exactly these):

| File | sha256 | Role |
|---|---|---|
| `capacity-matrix.json` | `c0de1241da6718c1540d803ea83824a2bc3acff2678e3da1b64a9ebe56387ce7` | frozen nine-case matrix (9 cases, 55 target operations, 56 setup publications) |
| `deterministic-seeds.json` | `e643fcd5527cda04561a0a442b31ad6d56cb7dbf2b2b5c1ce4c5b441a974f3b8` | frozen clocks / run IDs for the oracle |
| `coverage.json` | `6bbe772fd16b48a30548e67189f782375c87be8f91fc006d15176db11f1dd30e` | corpus coverage used to build cases |
| `normalization-rules.json` | `f033da0843fa0d606b33d2f75785a3569678ba55b121cf92341f9cb5a43cf2e6` | normalization rules |
| `snapshot-lock.json` | `c84675cf0db446e97cedede581b0e8a1ecdb423ebca40bd57f8b846d50fcd6d0` | snapshot lock |
| `integrity-verification.json` | `92f12c3ffe8e9759fe113ba4dcafbc9b7e8307cad8c85d60e858994cde186c2d` | integrity record |
| `manifest.json` | `d2ade112c742d305608f70a036e07c446f6763b7695e2f7c5d40ee4007996c7b` | package manifest |
| `REVIEW.md` | `4b0cb364a6672dc5d59a23ac0a47d6b299e15a1f36cd2fe613d25af7c7743523` | review record |
| `prepare_review.py` | `5d272ab550c1feb352155e44a30aa161ae39afd35143d65162e40fc1e3e9e312` | preparation script |
| `finalize_review.py` | `18cd84ac440e2f71ca95e21aad12d72a778bdfb7668a385cdbd7a0f85132d493` | finalization script |
| `review-flow.html` | `be151d3a9a940c7a1e8b041573f9e0fa110a8828dd89a6de0c5444685478e93e` | review flow |

Frozen case order (`capacity_execute.FROZEN_CASE_IDS`, also the order in
`capacity-matrix.json`): `corpus-AAPL`, `corpus-BRK-B`, `corpus-F`,
`corpus-JNJ`, `corpus-MSFT`, `corpus-NVDA`, `corpus-XOM`, `joint-boundary`,
`text-concentration`.

**Oracle.** `scripts/capacity_oracle.py` (sha256 `d1da4c67…a3f9f`) derives
expected results from the pinned input bytes and the frozen seeds,
independently of the ingestion code. `--generate-manifests` checks for each
case that the oracle's totals equal the frozen matrix
(`oracle_totals_match_frozen_matrix`) and hashes every byte string the offline
transport will serve.

**Verified on the Windows preparation host** (offline, read-only;
[`evidence/…/37-partial-review-package-digests.txt`](evidence/windows-host-2026-12-18/37-partial-review-package-digests.txt)):
the partial archive on this host holds 4 of the package files.
`REVIEW.md`, `capacity-matrix.json` and `manifest.json` match their pins. Its
`SHA256SUMS` (sha256 `76a6be615b2cc57358f76e2c7d8d763a567217de2fcb0d8fabec16490105ef17`)
lists exactly the 11 pinned entries. The matrix case ids equal
`FROZEN_CASE_IDS`, with 9 cases, 55 target operations and 56 setup
publications. The other 8 package files and the snapshot exist only in the
owner's private archive, so `--verify-evidence` and `--generate-manifests`
cannot run on this host.

**Generated manifest at this commit — still to be produced.** The last
reviewed manifest was generated at `e72b29f8…` (sha256
`add291cbda6a1f0593ad0f81474791f185151fc1cba8139b0db17daaf02ef266`, reported on
#61). The tree is identical, so a manifest regenerated at `d3a7d01…` should
differ from it **only** at JSON pointers `/code/head` and
`/code/production/head`. Its sha256 cannot be known in advance; it is recorded
when it is generated (§5 step 4) and must then be approved independently.

## 3. Guest specification and identity evidence

Per the owner decision of 2026-12-18 (#66): one dedicated, disposable local
Hyper-V Ubuntu guest; fixed 4096 MiB; Dynamic Memory off; zero swap; no paid
or cloud resources.

**Current state (2026-12-18).** The Hyper-V role is installed on the host,
and its services (`vmms`, `vmcompute`, `hvhost`) are running
([`evidence/guest-provisioning-2026-12-18/04-…`](evidence/guest-provisioning-2026-12-18/04-hyperv-services.txt)).
The guest exists: `et-e4-qual-01`, VM ID `f38bee3f-269c-4a43-8e89-41a9f8042555`,
BIOSGUID `DE4491D2-C155-45C3-8918-678937D35DE9`, matching the guest SMBIOS
UUID, and machine-id `afe8605a94fd4b099f817d09dccf55fb`. The creation-time
host record `C:\Users\sh1ft\.t3\ops\et-guest\host-evidence-20261218-153720.txt`
shows fixed 4294967296-byte memory, Dynamic Memory off, Gen 2 and a parentless
VHDX. It also shows `OpenUltron-Eval` running at that earlier time. Guest preparation transcripts under
`C:\Users\sh1ft\.t3\ops\et-verify\guest\2026-12-18-preparation\et-verify-transcripts`
record Ubuntu 24.04.5 x86-64, 4104736768 bytes observed memory, zero swap,
UID 1000 and normal controls. The subsequent pre-authorization baseline below
records that no competing VM was running. Full checklist evidence and the
recaptures below remain required; guest regression runs remain pending. Neither authorized
qualification has been run.

**Reviewed pre-authorization baseline (2026-12-18).** At 16:46:03–04
Pacific (UTC−08:00), the host recheck recorded `et-e4-qual-01` running and
`OpenUltron-Eval` off, with no competing running VMs. The handoff records that
the latter was checkpointed and shut down gracefully; that checkpoint belongs
to the other VM, not the qualification VM. M4's no-other-running-VM condition
was satisfied **at this baseline time only**. The qualification VM had no
snapshots in the recheck. The 16:29:48 Pacific guest record reports the same
machine-id and SMBIOS UUID, zero swap and user `etqual`. The baseline sources
and their SHA-256 hashes are:

| Source in `C:\Users\sh1ft\.t3\ops\et-guest` | SHA-256 |
|---|---|
| `handoff-20261218-164540.log` | `3d763bb87bd117248880b77132d606641ed5ef4fe368bd39a25706e8ae8e52b6` |
| `host-evidence-recheck-20261218-164540.txt` | `eb5e5d943aa58286094672785127005e6f3b539b2fe5688d1e512328d4812804` |
| `guest-recheck-20261218-162933.txt` | `dc83972673a1c16f57fabbd957fcd0a78d39cf947391da93b4b79f5906a655c3` |

These records do not include all §3.2–§3.3 checklist outputs (including WSL
and Docker status). They do not replace the full baseline checks, the owner's
immediate pre-run host and guest recaptures, or the post-run host capture.

### 3.1 Expected configuration

| Property | Required | Notes |
|---|---|---|
| Host | Windows 11 Pro 10.0.26300 x64, AMD Ryzen 7 7800X3D, 63.1 GiB RAM (recorded on #66) | host facts are recorded again on the day of the run |
| Hypervisor | Hyper-V role, installed; `vmms`, `vmcompute`, `hvhost` running | WSL2, Docker Desktop and container limits are **not** acceptable evidence |
| VM | dedicated, Generation 2, named `et-e4-qual-01`, created by `create-et-guest.ps1` | existing VM ID above; do not rerun the creation script |
| Startup memory | exactly 4096 MiB = 4294967296 bytes | `Set-VMMemory -StartupBytes 4096MB` (in the script) |
| Dynamic Memory | **disabled** | `Set-VMMemory -DynamicMemoryEnabled $false` (in the script) |
| Virtual processors | 4 | not a gate; recorded |
| Disk | its own dynamic VHDX (64 GiB virtual), a copy of the verified converted image under `C:\Hyper-V\et-e4-qual-01\`, no differencing parent | recorded with `Get-VHD` |
| Checkpoints | disabled (`CheckpointType Disabled`, automatic checkpoints off) | recorded with `Get-VMSnapshot`; none may exist |
| Secure Boot | on, template `MicrosoftUEFICertificateAuthority` (needed for Ubuntu) | recorded |
| Start/stop actions | `AutomaticStartAction Nothing`, `AutomaticStopAction ShutDown` | the VM does not start with the host |
| Network | `Default Switch`, used for setup (package install, clone, `uv` downloads); recommended disconnected during the run | the harness also blocks the network in-process |
| Guest OS | Ubuntu Server 24.04 LTS (noble), amd64 (`uname -m` = `x86_64`), from the official cloud image (§3.1.1) | the cloud image is the same Ubuntu Server release, prebuilt rather than installed interactively |
| Swap | none: the seed runs `swapoff -a`, removes swap lines from `/etc/fstab`, deletes `/swap.img` and masks `swap.target`; no zram | gate: still verified by the guest-observed checks in §3.3, never assumed from the seed |
| Unattended changes | the seed disables `unattended-upgrades.service`, `apt-daily.timer` and `apt-daily-upgrade.timer` | so packages do not change during a run |
| Software in the guest | from the seed: `git`, `ca-certificates`, `curl`, `python3` (CPython 3.12), `python3-venv`, `auditd`. **`uv` is not in the seed**: install it as `etqual` (0.13.6 was used for the preparation evidence), e.g. `curl -LsSf https://astral.sh/uv/0.13.6/install.sh \| sh`, and record `uv --version` | versions recorded |
| Run user | `etqual` (non-root, §3.1.2); no `sudo` for any qualification command | `id -u` ≠ 0 checked under §4.1 M3 |
| Competing load | no other VM running, WSL stopped (`wsl --shutdown`), Docker Desktop stopped, host set not to sleep or hibernate during the run | recorded before and after |

#### 3.1.1 Provisioning (completed by the owner)

The guest is not installed from an ISO. It boots the official Ubuntu Server
24.04 LTS cloud image and is configured on first boot by a cloud-init NoCloud
seed. All artifacts are on the host, and their digests were re-verified
independently
([`evidence/guest-provisioning-2026-12-18/`](evidence/guest-provisioning-2026-12-18/README.md)):

| Artifact | Identity | How it was verified |
|---|---|---|
| Cloud image `noble-server-cloudimg-amd64.img` | sha256 `8b30889c4dd7210ebb9a875fb57ea0a678064afcbeea2c73fc921352dacf8757` | equals its entry in Ubuntu's `SHA256SUMS`, whose detached signature verifies with key `D2EB 4462 6FDD C30B 513D 5BB7 1A5D 6C4C 7DB8 7C81` (UEC Image Automatic Signing Key) |
| Converted disk `et-e4-qual-01.vhdx` (source copy) | sha256 `e4a69626c634e38c1547c11b96e0e9835b20727c88138d5207194571d3317a21` | converted from the image with `qemu-img` (`resize 64G`, then `convert -O vhdx -o subformat=dynamic`; script `mkvhdx.sh`, sha256 `433553d6…0798`). The VHDX carries generated identifiers, so the digest identifies this file and is not reproducible from the image; contents can be compared with `qemu-img compare` |
| Seed `seed.iso` (volume label `CIDATA`) | sha256 `76c03d12d290022ff95823f9afb60aeb8a970022ad4178183609b82dacd2029c` | built by `build-seed.py` (sha256 `0d8f007f…4199`); contents checked (`03-seed-content-check.txt`) |
| `create-et-guest.ps1` | sha256 `92aac3d6c73e3414f2d1071e2825bcd90d33f426bf59d6325963be7839a1548a` | read in full; creates only `et-e4-qual-01`; changes no host setting, firewall or network configuration; does not reboot |
| `remove-et-guest.ps1` | sha256 `63626053380ed01507b84735b1e3e38d2968cf9cb915bf922bcf0442ee2dd267` | owner-run, only after the evidence has been accepted; removes only this VM and its own disk |

What `create-et-guest.ps1` did when run by the owner from an elevated
PowerShell. It refuses to run if it is not elevated, if `et-e4-qual-01`
already exists, if `Default Switch` is missing, or if an artifact is missing.

1. Copies the converted VHDX to `C:\Hyper-V\et-e4-qual-01\et-e4-qual-01.vhdx`.
2. Runs `New-VM` with Generation 2, 4096 MiB, that VHDX and `Default Switch`,
   then sets Dynamic Memory off, 4 vCPU, Secure Boot on
   (`MicrosoftUEFICertificateAuthority`), checkpoints disabled, automatic
   start `Nothing` and automatic stop `ShutDown`.
3. Attaches `seed.iso` as a DVD drive, sets the hard disk as first boot
   device, and starts the VM. On first boot cloud-init applies the seed:
   creates `etqual`, installs the packages above, removes swap, disables the
   apt timers, and writes `/var/lib/cloud/et-guest-ready`.
4. Writes a host-evidence file next to the artifacts. It contains `Get-VM`
   (Name, Id, Generation, Version, State, ProcessorCount, MemoryStartup,
   MemoryAssigned, DynamicMemoryEnabled, AutomaticCheckpointsEnabled, Path),
   `Get-VMMemory`, `Get-VMFirmware`, `Get-VHD`, `Get-VMSnapshot`, the
   BIOSGUID and the VM list. This is creation-time evidence only. §3.2 must
   still be captured for the baseline and immediately before and after the run.

**Resume without reprovisioning.** The prepared checkouts are `/home/etqual/et-e4`
and `/home/etqual/et-e5` at the candidate. They were used for preparation;
the commands below use separately named fresh run checkouts. Reconnect as `etqual` using the
existing SSH key. If the VM is stopped, the owner may start this existing VM;
do not recreate it, overwrite its disk, or change any other VM. Verify the VM
ID and guest identities above, checkout SHA, cleanliness, bytecode controls and
all §3.2–§3.3 criteria. If an existing checkout cannot satisfy the fresh-checkout
or bytecode requirements, stop and use a separately named fresh checkout; do
not clean or reset the existing one. Complete the required guest regressions
and private-artifact checks before requesting authorization.

#### 3.1.2 Guest access and run user

- Access is SSH public-key authentication only, as the user `etqual`.
  Password login is disabled (`ssh_pwauth: false`, `lock_passwd: true`) and
  root login is disabled (`disable_root: true`). The single authorized key is
  [`evidence/guest-provisioning-2026-12-18/et_guest_ed25519.pub`](evidence/guest-provisioning-2026-12-18/et_guest_ed25519.pub)
  (sha256 `74acf809bbbd3d08a770e130a19b1b104fae93042d4ac6ef38fd45673f134c88`).
  The private key stays on the host and is not part of this package.
- The harness, every qualification command and every regression command run
  as `etqual` (`id -u` ≠ 0), never through `sudo` (§4.1 M3).
- **Disclosed:** the seed gives `etqual` passwordless `sudo`. It is needed for
  setup steps (reading the SMBIOS UUID in §3.3). The harness code contains no `sudo` invocation (a
  search of `scripts/` and `src/` at `d3a7d01…` finds none), and M3 requires
  that no qualification command is started through `sudo`. The kernel bound
  described in `e5-package.md` §3 therefore depends on the harness itself
  running as `etqual`, which is what M3 checks. The owner may optionally
  remove the `sudo` grant after setup and before the run (for example the
  cloud-init file under `/etc/sudoers.d/`). Doing so is not a precondition.

### 3.2 Host-side evidence (owner-supplied; the harness cannot observe it)

`create-et-guest.ps1` records a subset of this when it creates the VM
(§3.1.1 step 4). That file is creation-time evidence and does not replace the
capture below. The owner collects the full set from an elevated session with
the VM running for independent review before the authorization decision,
recaptures it immediately before the run, and captures it immediately after
the run for acceptance. The post-run capture cannot precede authorization.
Read-only commands:

```powershell
$vm = 'et-e4-qual-01'
Get-VM -Name $vm | Format-List Name, Id, Generation, Version, State, ProcessorCount, MemoryStartup, MemoryAssigned, DynamicMemoryEnabled, AutomaticCheckpointsEnabled, Path
Get-VMMemory    -VMName $vm | Format-List DynamicMemoryEnabled, Startup, Minimum, Maximum
Get-VMProcessor -VMName $vm | Format-List Count
Get-VMFirmware  -VMName $vm | Format-List SecureBoot, SecureBootTemplate
Get-VMHardDiskDrive -VMName $vm | ForEach-Object { Get-VHD -Path $_.Path } | Format-List Path, VhdType, Size, FileSize, ParentPath
Get-VMNetworkAdapter -VMName $vm | Format-List SwitchName, Connected
Get-VMSnapshot -VMName $vm | Format-Table Name, CreationTime, SnapshotType
Get-VM | Format-Table Name, State, MemoryAssigned
(Get-CimInstance -Namespace root\virtualization\v2 -ClassName Msvm_VirtualSystemSettingData -Filter "ElementName='$vm' AND VirtualSystemType='Microsoft:Hyper-V:System:Realized'").BIOSGUID
Get-CimInstance Win32_OperatingSystem | Format-List Caption, Version, BuildNumber
Get-CimInstance Win32_Processor | Format-List Name, NumberOfCores, NumberOfLogicalProcessors
wsl --list --running
```

Pass criteria (each must hold for the independently reviewed baseline and
immediately before **and** after the run):

- `Generation` 2; `MemoryStartup` = 4294967296; `DynamicMemoryEnabled` = `False`
  (from both `Get-VM` and `Get-VMMemory`); `MemoryAssigned` = 4294967296 while running.
- Exactly one VHDX, `ParentPath` empty, not attached to any other VM.
- `AutomaticCheckpointsEnabled` = `False`; no checkpoint with a `CreationTime` inside the run window.
- No other VM in state `Running`; `wsl --list --running` reports none.
- `Id` (VM ID) and `BIOSGUID` recorded verbatim. The BIOSGUID is expected to
  correspond to the guest's SMBIOS UUID (§3.3); record both verbatim and let
  the reviewer confirm the correspondence. This is a cross-check for the
  reviewer, not a harness gate.

### 3.3 Guest-observed evidence (inside Linux)

Collected as the run user for the independently reviewed pre-authorization
baseline and again immediately before the run on the same boot as the run
(`sudo` is used only to read the SMBIOS UUID, before the run):

```bash
uname -s -m; uname -r
cat /etc/os-release
systemd-detect-virt                                   # expected: microsoft
cat /sys/class/dmi/id/sys_vendor /sys/class/dmi/id/product_name   # Microsoft Corporation / Virtual Machine
sudo cat /sys/class/dmi/id/product_uuid               # compare with the host BIOSGUID
nproc
grep -E 'MemTotal|SwapTotal' /proc/meminfo
cat /proc/swaps
swapon --show
zramctl || true
systemctl list-units --type=swap --all --no-pager
cat /etc/machine-id
id -u                                                  # must not be 0
git --version; uv --version; python3 --version
```

and, from the qualification checkout after §5 step 2, the probe the harness
itself uses (with the §1.1 control):

```bash
check_no_bytecode src scripts tests .venv && fresh_pycache && \
env -i PATH="$PATH" HOME="$HOME" PYTHONDONTWRITEBYTECODE=1 PYTHONPYCACHEPREFIX="$PYTHONPYCACHEPREFIX" .venv/bin/python -c \
  'import sys, json; sys.path.insert(0, "scripts"); from capacity_execute import read_guest_facts; print(json.dumps(read_guest_facts(), indent=2))'
```

Pass criteria:

- `system` = `Linux`; `machine` = `x86_64` (this value goes into `guest.machine`).
- `supported` = `true`; `swap_total_bytes` = 0; `swap_devices` = `[]`;
  `/proc/swaps` has only its header line; `swapon --show`, `zramctl` and the
  swap-unit listing show nothing active.
- `memory_total_bytes` within [3758096384, 4294967296]. If
  `cgroup_memory_limit_bytes` is present, the smaller of the two must also be
  within that range (`evaluate_guest` uses it).
- `observed_identifier` equals `/etc/machine-id` (32 hex characters). This
  value goes into `guest.identifier` verbatim.
- `systemd-detect-virt` = `microsoft`.

A guest reading of about 4 GiB does not show that memory is fixed rather than
dynamic, or which VM it is. That is why §3.2 is required as well.

## 4. Approvals required before the authorization request is signed

1. Independent APPROVE of this package and of the candidate at `d3a7d01…`
   (a reviewer who did not author the adapter/harness).
2. Host and guest baseline evidence (§3.2–§3.3) collected and independently
   reviewed before authorization. Recapture immediately before execution;
   host evidence immediately after execution is required for acceptance.
3. Manifest regenerated at `d3a7d01…` (§5 step 4) with `all_totals_match: true`,
   diff against the `e72b29f8…` manifest limited to `/code/head` and
   `/code/production/head`, and the independent manifest checker reporting
   `0 failed` with `--expect-head d3a7d0161b7f942477110925ce937dfa81ce34e2
   --expect-production-sha 240d3c0f8b4d04b9f1d667e73b16b15b445820ac`. The
   checker (`independent_manifest_check.py`) is kept in the private review
   workspace, not in this repository, so the reviewer records its sha256 next
   to its output.
4. Independent approval of that generated manifest and of the oracles at `d3a7d01…`.
5. The owner signs the authorization document (draft:
   [`e4-authorization-request-draft.md`](e4-authorization-request-draft.md)).

### 4.1 Manual conditions (not enforced by the validators)

**Terminology.** In these documents, "signed" means that the owner personally
wrote the authorization file and recorded the decision. The file has no
cryptographic signature. The JSON validator checks the document's fields
against the live checkout, evidence and guest facts. It does **not**
authenticate who wrote it, verify any signature, or enforce isolation. The
conditions below are therefore procedural. Each has an explicit checklist
step, and the run must not start until every step is done and recorded.

| # | Condition | What the code does and does not check | Checklist step (who, when) | Record |
|---|---|---|---|---|
| M1 | Owner authentication and decision | `authorized_by` only has to be non-empty and not a placeholder (`scripts/capacity_execute.py:226-227`) | **Owner**, before the run: personally records the E4 decision on #59, naming the candidate commit and the sha256 of the authorization file. **Operator**, immediately before step 5: `sha256sum <authorization>` must equal the recorded value; otherwise abort | decision link and sha256 in the run notes; after the run, `sha256sum <output>/authorization.json` equals it |
| M2 | Observed guest identity | `guest.identifier` is compared only when an identifier was observed (`:156-163`). Otherwise the run records `owner_attested` (`:402-404`), and the probe falls back to the hostname if `/etc/machine-id` is missing (`:105-111`). Hyper-V configuration is not visible to it at all | **Operator**, immediately before step 5: `/etc/machine-id` exists; `read_guest_facts()` `observed_identifier` equals it and equals `guest.identifier`; host evidence (§3.2) from the same session shows the same VM ID, and its BIOSGUID corresponds to the guest SMBIOS UUID. A missing or different observed identifier aborts the run. An `owner_attested` result is never acceptable | §3.2 and §3.3 transcripts; `execution.json` `identifier_verification` = `observed` |
| M3 | Unprivileged execution inside the dedicated guest | no check of the effective user or of the VM | **Operator**, immediately before step 5: `id -u` ≠ 0; `test -z "${SUDO_USER:-}"`; `systemd-detect-virt` = `microsoft` | transcript |
| M4 | Fixed 4096 MiB, Dynamic Memory off, no competing load | the harness sees only guest memory and swap | **Owner**, baseline and immediately before and after the run: §3.2. At 16:46:03–04 Pacific the no-other-running-VM condition was met; recheck immediately before and after the run. The required record must show **no other VM running**; if any is running, abort, and accounting for it alone is insufficient | §3.2 transcripts and owner record |
| M5 | Single use | the preflight refuses an output path that already exists (`:296`), but cannot detect a second run if that path was removed | **Operator**: never delete, rename or reuse an output directory. After the run, archive the output directory and the authorization file outside the guest, with their sha256. A second run always needs a new authorization naming a new directory. **Reviewer**: confirms there is exactly one output directory for that authorization sha256 | archive listing with sha256 |

Stronger technical enforcement would be a candidate code change needing
separate review and refreshed exact-SHA evidence. Examples are checking
the effective user or VM identity in the preflight, authenticating the
document, or keeping a persistent single-use ledger. None is proposed here.

### 4.2 Pending artifacts (not accepted by this package review)

None of the following is accepted by a review of this package. The baseline
and private artifacts must be obtained and independently verified before the
E4 authorization decision; the immediately pre-run recapture is required
before execution and the post-run host record is required for acceptance.
Until the applicable condition is met, the stop conditions in §4, §6 and §7
apply unchanged.

| Artifact | State at this package head | What is needed |
|---|---|---|
| Full private review package (11 files) | Located and hash-verified on the owner machine on 2026-12-18: 11 of 11 checks passed, as reported by the independent inventory | transfer privately to the guest; verify all 11 again, then run `--verify-evidence` (§5 step 4) before the E4 authorization decision |
| Snapshot `snapshot-20261029T053350Z` | Located and hash-verified on the owner machine on 2026-12-18: pinned final-manifest digest matches; 75 matched, none missing, mismatched or extra; 24 raw responses | transfer privately to the guest and run `--verify-evidence` there reporting 75 / 24 against the pinned manifest digest before the E4 authorization decision |
| Historical generated manifest at `e72b29f8…` (`add291cb…`) | Digest as reported on #61; the file was not available to re-hash | the reviewer obtains and re-hashes it before using it as the comparison base |
| Generated manifest at `d3a7d01…` | Not produced | §5 step 4; diff limited to `/code/head` and `/code/production/head` |
| Independent manifest checker output and its sha256 | Checker located in the private review workspace on the owner machine; SHA-256 `304d7dfae8faa225102974b3c57aa5b9461a19ddc6ce63679dd1d1bd25945990`. Its earlier E3 result is not an E4 run | Transfer privately and verify its original inventory and digest; an independent reviewer must confirm E4 manifest compatibility and head/production-pin coverage, run it against fresh E4 evidence, and record its hash and output (§4 item 3). Any incompatibility is a finding, not a silent change |
| Independent acceptance of the manifests and oracles at `d3a7d01…` | Not given | §4 item 4 |
| Hyper-V host evidence | Reviewed baseline at 16:46:03–04 Pacific shows no other VM running; it does not contain all §3.2 checklist outputs | Complete baseline checklist before authorization; full recapture immediately before and after the run |
| Guest-observed evidence | Reviewed 16:29:48 Pacific baseline records identity and zero swap; not all §3.3 outputs are in that record | Complete §3.3 baseline before authorization and recapture immediately before the run on the same boot |

## 5. Commands and expected outputs (inside the guest)

Steps 1–4 are preparation and are permitted once the guest exists. Step 5
runs only under a valid, separately signed authorization.

**Step 1 — exact checkout (LF).**

```bash
git clone https://github.com/ManpreetS2/EquityTrace ~/et-e4-run && cd ~/et-e4-run
git config --get core.autocrlf || true                 # expected: no output (or "false"/"input")
git checkout --detach d3a7d0161b7f942477110925ce937dfa81ce34e2
test "$(git rev-parse HEAD)" = d3a7d0161b7f942477110925ce937dfa81ce34e2 && echo HEAD-OK
git status --porcelain --untracked-files=all          # expected: empty
sha256sum scripts/qualify_sec_capacity.py scripts/qualify_sec_recovery.py uv.lock pyproject.toml
#   7844d94d3c024b4a0e2c56cad02ef6007bb8abfd9caecf14c3bdd926e0893183  scripts/qualify_sec_capacity.py
#   5e1f071a0427011fca0285b014cc1fec1387b3dc0d74d9f4f9fbe189cef0da62  scripts/qualify_sec_recovery.py
#   9bcf8f65921787494e5d5fc9dd7454595310acc92b22cacde4241c0336f8a889  uv.lock
#   216a3144918caa28914c46cbc81f4a2cd09939e86d5743dbdbea281792731f65  pyproject.toml
```

**Step 2 — installation control, then a locked environment.** Run
`--validate-only` before `uv sync`. The sync builds the package and leaves an
ignored `src/equitytrace.egg-info`, and the control then refuses with
`REFUSED: ignored additions or artifacts exist under src`, which is correct
fail-closed behaviour (recorded in
[`evidence/…/25-…`](evidence/windows-host-2026-12-18/25-vfe-validate-only-after-sync-refused.txt)).
That directory does not affect the production pin.

```bash
# define fresh_pycache and check_no_bytecode from §1.1 in this bash shell first
mkdir -p ~/.cache/uv && \
check_no_bytecode src scripts tests && fresh_pycache && \
python3 scripts/verify_fresh_environment.py --validate-only \
  --output "$HOME/et-fresh-env-$(date -u +%Y%m%dT%H%M%SZ)" \
  --expected-sha d3a7d0161b7f942477110925ce937dfa81ce34e2 --cache "$HOME/.cache/uv" && \
fresh_pycache && uv lock --check --offline && \
fresh_pycache && uv sync --all-groups --no-editable --locked && \
check_no_bytecode src scripts tests .venv && \
readlink -f .venv/bin/python && sha256sum "$(readlink -f .venv/bin/python)" && fresh_pycache && .venv/bin/python -VV \
  || echo "STOP: step 2 did not complete; see the output above"
# expected, in order: NO-BYTECODE (src scripts tests); PYCACHE-OK; "preflight accepted; no environment
# created"; PYCACHE-OK; "Resolved 81 packages"; PYCACHE-OK; sync output; NO-BYTECODE (… .venv);
# interpreter path, sha256 and version (record them). No "STOP" line.
```

**Step 3 — normal-only checks (no capacity run, no termination).**

```bash
check_no_bytecode src scripts tests .venv && fresh_pycache && \
.venv/bin/python scripts/qualify_sec_capacity.py --plan && \
fresh_pycache && .venv/bin/python scripts/qualify_sec_capacity.py --self-check \
  --output "$HOME/et-e4-selfcheck-$(date -u +%Y%m%dT%H%M%SZ)" && \
check_no_bytecode src scripts tests .venv \
  || echo "STOP: step 3 did not complete; see the output above"
```

Regression tests, in a **separate** clone so that nothing outside the
qualification sequence runs in `~/et-e4-run`:

```bash
git clone https://github.com/ManpreetS2/EquityTrace ~/et-e4-regress && cd ~/et-e4-regress && \
git checkout --detach d3a7d0161b7f942477110925ce937dfa81ce34e2 && \
check_no_bytecode src scripts tests && fresh_pycache && uv sync --all-groups --no-editable --locked && \
check_no_bytecode src scripts tests .venv && fresh_pycache && uv run --no-sync pytest -p no:cacheprovider tests/test_capacity_split.py tests/test_capacity_adapter.py tests/test_e4_authorization_package.py && \
check_no_bytecode src scripts tests .venv \
  || echo "STOP: regression tests did not complete or did not pass"
cd ~/et-e4-run
```

Expected:

- `--plan` output byte-identical to
  [`evidence/…/20-e4-plan.txt`](evidence/windows-host-2026-12-18/20-e4-plan.txt)
  (without the first and last lines): `"executed": false`,
  `"capacity_execution": "NOT_AUTHORIZED"`, `"cases": 9`,
  `"target_operations": 55`, `"setup_publications": 56`, gates
  `1073741824` / `300.0` / `3600.0`, and the evidence identity in §2.
- `--self-check`: `"status": "controls_passed"`, exit 0; `self-check.json` has
  `pin_matches: true`, `head` = `d3a7d01…`, `dirty: false`,
  `process_termination_executed: false`, and cases `mini-authentic`,
  `mini-joint`, `mini-text` all `passed`.
- All tests pass. On Windows, three worker/controller split tests fail by
  design (see the evidence README); they must pass in the guest.

**Step 4 — private evidence and generated manifest (offline).** The owner
copies the review package and snapshot from the private archive into the
guest, outside the checkout, e.g.
`/home/etqual/et-private/review-snapshot-20261029T053350Z-v1` and
`/home/etqual/et-private/snapshot-20261029T053350Z`. Do not substitute October 27
data or newly fetched provider data.

```bash
R=/home/etqual/et-private/review-snapshot-20261029T053350Z-v1; S=/home/etqual/et-private/snapshot-20261029T053350Z
M="$HOME/et-e4-manifests-$(date -u +%Y%m%dT%H%M%SZ)"
(cd "$R" && sha256sum -c SHA256SUMS) && \
echo "87231b458d5fd5bd445365e7a77ac5983c029988f7d5bbfac63bdcc115c3bcdf  $S/FINAL-SHA256SUMS.json" | sha256sum -c - && \
check_no_bytecode src scripts tests .venv && fresh_pycache && \
.venv/bin/python scripts/qualify_sec_capacity.py --verify-evidence --review "$R" --snapshot "$S" && \
fresh_pycache && .venv/bin/python scripts/qualify_sec_capacity.py --generate-manifests --review "$R" --snapshot "$S" --output "$M" && \
sha256sum "$M/generated-manifest.json" && \
check_no_bytecode src scripts tests .venv \
  || echo "STOP: step 4 did not complete; see the output above"
# expected: 11 lines "OK"; FINAL-SHA256SUMS.json "OK"; NO-BYTECODE; PYCACHE-OK;
# "verified": {"manifest_entries": 75, "responses": 24}; PYCACHE-OK; {"all_totals_match": true, ...};
# the manifest sha256 (record it; reviewed under §4 item 3); NO-BYTECODE. No "STOP" line.
```

**Step 5 — authorized execution (owner only, only with a valid signed
authorization).** As documented in
`docs/verification/v1-e4-authorization-package.md` §3:

```bash
if check_no_bytecode src scripts tests .venv && fresh_pycache; then
  env -i PATH="$PATH" HOME="$HOME" PYTHONDONTWRITEBYTECODE=1 PYTHONPYCACHEPREFIX="$PYTHONPYCACHEPREFIX" \
    .venv/bin/python scripts/qualify_sec_capacity.py \
    --execute-authorized \
    --review "$R" --snapshot "$S" \
    --output <ABSOLUTE_NEW_OUTPUT_DIRECTORY_NAMED_IN_THE_AUTHORIZATION> \
    --authorization <ABSOLUTE_PATH_OF_THE_SIGNED_AUTHORIZATION_OUTSIDE_THE_CHECKOUT>
  echo "exit=$?"
  check_no_bytecode src scripts tests .venv; echo "post-run scan exit=$?"   # must be 0
  if [ -e "$PYTHONPYCACHEPREFIX" ]; then echo "PREFIX-WRITTEN"; else echo "prefix still absent"; fi
else
  echo "STOP: bytecode precondition failed; step 5 was NOT invoked"
fi
```

## 6. Pass / fail criteria for the authorized run

**PASS** only if all of the following hold, and an independent reviewer then
accepts the evidence:

- exit code 0 and printed summary `"status": "passed"`;
- `matrix-result.json`: `status` `passed`; nine cases in frozen order, each
  `status` `passed` and `failure` null; `stopped_after` null; `not_run` `[]`;
  `retries` 0; `process_termination_executed` false; `guest_after` still meets
  §3.3 (supported, zero swap, memory in range);
- `execution.json`: `git.head` = `d3a7d01…`, `git.dirty` false;
  `production.pin_matches` true; evidence identity as in §2 with
  `verified` = 75 / 24; `guest` matches the authorization;
  `identifier_verification` = `observed` (never `owner_attested`, §4.1 M2); `gates` = 1073741824 / 300.0 / 3600.0;
  `executor` = separate worker process per case; `network` blocked; `retries` 0;
- `authorization.json` in the output is byte-identical to the signed file, and
  its sha256 equals the value the owner recorded on #59 (§4.1 M1);
- the §4.1 checklist records M1–M5 as done, and there is exactly one output
  directory for this authorization;
- `(cd <output> && sha256sum -c SHA256SUMS)` reports every file `OK`;
- `check_no_bytecode src scripts tests .venv` exited 0 with
  `NO-BYTECODE: complete scan of src scripts tests .venv` immediately before
  and after the run (`post-run scan exit=0`). The run's `PYTHONPYCACHEPREFIX`
  was absent before and is still absent afterwards, and the interpreter
  identity (§1.1 gap 2) is recorded;
- host evidence (§3.2) taken after the run still meets every criterion, and
  no checkpoint, pause, save or host sleep happened during the run.

The gates themselves (worker peak RSS ≤ 1 GiB, each operation ≤ 300 s, each
case ≤ 3600 s, oracle agreement) are enforced per case by the harness. A
breach shows up as a case that did not pass.

**FAIL**: any case not `passed`. The harness stops at the first such case,
lists the rest in `not_run`, and exits 1. No retry is authorized. The output
directory is preserved as it is.

**NOT RUN**: exit 2 with `ExecutionRefused: …`. Nothing was created. Report
the refusal text, change nothing in the checkout, and do not re-invoke without
the owner's explicit confirmation. If any bound value has to change, a new
authorization is required.

## 7. Abort conditions

Stop **before** invoking step 5 if any of these is true:

- any artifact in §4.2 is still missing or has not been independently
  verified (approval of this package does not count as verification);
- any manual condition M1–M5 (§4.1) has not been checked and recorded, or
  `read_guest_facts()` does not report an `observed_identifier` equal to
  `/etc/machine-id` and to `guest.identifier`;

- any §3.2 or §3.3 criterion fails, or the evidence is missing;
- `git rev-parse HEAD` ≠ `d3a7d01…`, the tree is dirty, or the LF digests in step 1 differ;
- `check_no_bytecode src scripts tests .venv` returns non-zero (bytecode
  found, a directory missing, or the scan incomplete), `fresh_pycache` fails,
  or the qualification checkout was used for any command outside §5;
- `--verify-evidence`, `--generate-manifests`, the independent checker, or any
  required review or approval is missing, failed, or bound to another commit;
- the authorization is expired, not yet valid, has a window longer than 7 days,
  names a different output directory, or the output directory already exists;
- any `EQUITYTRACE_*`, `FILINGEDGE_*`, `PYTHONPATH`, `PYTHONHOME`,
  `PYTHONSTARTUP` or `PYTHONINSPECT` variable is set;
- another VM is running, WSL or Docker Desktop is running, or the host could
  sleep or update and restart during the run;
- anything at run time would need network access, a paid resource, or `sudo`.

Abort **during** the run, and record the result as not qualifying, if the host
sleeps, reboots or updates; the VM is paused, saved, checkpointed or its
memory settings change; or the operator has to interrupt the process. Preserve
the output directory unchanged, report to the owner, and do not retry under the
same authorization.

## 8. Evidence to preserve (outside the repository)

The complete output directory (`authorization.json`, `execution.json`,
per-case directories, `matrix-result.json`, `SHA256SUMS`); host evidence from
before and after the run (§3.2); guest evidence (§3.3); the step 1–4 transcripts;
the generated manifest with its sha256 and the independent checker output. The
dedicated VM is removed only after qualification and its evidence have been
accepted, with the owner present (#66). No unrelated VM or data is touched.
