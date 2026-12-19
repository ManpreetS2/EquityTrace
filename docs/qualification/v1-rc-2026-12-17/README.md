# EquityTrace v1.0 — E4 and E5 qualification packages (release candidate 2026-12-17)

**Status: PREPARATION ONLY. Neither E4 nor E5 is authorized or has been run.**
These packages are submitted for independent review. After review, each gate
still needs its own separate exact-SHA authorization from the owner. Nothing in
this directory is an authorization, and nothing here may be used as one.

## Binding

| Item | Value |
|---|---|
| Candidate branch | `candidate/equitytrace-v1-rc-2026-12-17` |
| Candidate commit (`harness_head` for E4 and E5) | `d3a7d0161b7f942477110925ce937dfa81ce34e2` |
| Candidate tree | `75bb04de1802a1a5ca5a2d61642ade38eb10eccb` (identical to the tree of `e72b29f8dfb54122bc2a2b01a16b799a87106a79`) |
| Production pin (`production_sha`) | `240d3c0f8b4d04b9f1d667e73b16b15b445820ac` |
| `src/equitytrace` tree (`src_tree`) | `6d43cdbd5bd21d872a84a1bc7a3de5bf5a41f876` |
| `uv.lock` blob / sha256 | `436ef02aeccf86a68375085bf03aae5fad4bf86b` / `9bcf8f65921787494e5d5fc9dd7454595310acc92b22cacde4241c0336f8a889` |
| `pyproject.toml` blob / sha256 | `41beabe668ca6aee10870429e0f8d78cf2275cfd` / `216a3144918caa28914c46cbc81f4a2cd09939e86d5743dbdbea281792731f65` |
| E4 entry point `scripts/qualify_sec_capacity.py` sha256 (informational) | `7844d94d3c024b4a0e2c56cad02ef6007bb8abfd9caecf14c3bdd926e0893183` |
| E5 harness `scripts/qualify_sec_recovery.py` sha256 (`harness_sha256`) | `5e1f071a0427011fca0285b014cc1fec1387b3dc0d74d9f4f9fbe189cef0da62` |
| E4 evidence package | `review-snapshot-20261029T053350Z-v1`; snapshot final manifest sha256 `87231b458d5fd5bd445365e7a77ac5983c029988f7d5bbfac63bdcc115c3bcdf`; design pin `92902bb5c04c34fe023da5c854f88bfe30a21e5b` |

Every value above is reproduced in machine-readable form, together with the
digests of every harness module, gate regression test and governing document,
in [`candidate-identity.json`](candidate-identity.json).

**The runs bind to the commit, not to the branch.** If this documentation is
later added to the candidate branch, the branch tip will move away from
`d3a7d01…`. Both runs must still check out `d3a7d0161b7f942477110925ce937dfa81ce34e2`
exactly (detached), because both preflights compare `harness_head` with
`git rev-parse HEAD`. Any change to the candidate commit invalidates both
authorization requests and the E4 generated manifest.

## Contents

| File | Purpose |
|---|---|
| [`candidate-identity.json`](candidate-identity.json) | Commit, tree, production pin, lock/manifest and harness digests |
| [`e4-package.md`](e4-package.md) | E4 capacity qualification: guest specification, host and guest evidence, oracles and corpus manifests, commands, expected outputs, pass/fail criteria, abort conditions |
| [`e4-authorization-request-draft.md`](e4-authorization-request-draft.md) | Draft exact-SHA E4 authorization request, for the owner to approve only after independent review |
| [`e5-package.md`](e5-package.md) | E5 crash/process-termination qualification: harness identity, bounded scope, refusal checks, commands, expected outputs, criteria and aborts |
| [`e5-authorization-request-draft.md`](e5-authorization-request-draft.md) | Draft exact-harness E5 authorization request, for the owner to approve only after independent review |
| [`rc-readiness.md`](rc-readiness.md) | Candidate identity, recorded checks and remaining E4–E7 decisions |
| [`evidence/windows-host-2026-12-18/`](evidence/windows-host-2026-12-18/README.md) | Outputs of the non-executing self-checks run on the Windows preparation host, and which checks are Linux-guest-only |
| [`evidence/guest-provisioning-2026-12-18/`](evidence/guest-provisioning-2026-12-18/README.md) | Verification of the prepared guest artifacts (signed Ubuntu cloud image, converted VHDX, NoCloud seed, creation script), the guest's public SSH key, and Hyper-V service state |
| [`SHA256SUMS`](SHA256SUMS) | sha256 of every other file in this directory |

## How a reviewer verifies the digests

All digests are computed from Git objects, so they do not depend on the
reviewer's line-ending settings.

```bash
git clone https://github.com/ManpreetS2/EquityTrace et-review && cd et-review
C=d3a7d0161b7f942477110925ce937dfa81ce34e2
git cat-file -t "$C"                                   # commit
git rev-parse "$C^{tree}"                              # 75bb04de1802a1a5ca5a2d61642ade38eb10eccb
git rev-parse "$C:src/equitytrace" "$C:uv.lock" "$C:pyproject.toml"
#   6d43cdbd5bd21d872a84a1bc7a3de5bf5a41f876
#   436ef02aeccf86a68375085bf03aae5fad4bf86b
#   41beabe668ca6aee10870429e0f8d78cf2275cfd
git cat-file blob "$C:scripts/qualify_sec_recovery.py" | sha256sum   # 5e1f071a…cef0da62
git cat-file blob "$C:scripts/qualify_sec_capacity.py" | sha256sum   # 7844d94d…0893183
git cat-file blob "$C:uv.lock" | sha256sum                           # 9bcf8f65…36f8a889
git show "$C:scripts/capacity_code_pin.py" | grep -A4 '^PINNED_TREES'  # must equal the three ids above
```

To check every entry in `candidate-identity.json` at once (Python 3.12, no
third-party packages):

```bash
python3 - "$C" docs/qualification/v1-rc-2026-12-17/candidate-identity.json <<'PY'
import hashlib, json, subprocess, sys
commit, manifest = sys.argv[1], json.load(open(sys.argv[2]))
git = lambda *a: subprocess.run(["git", *a], capture_output=True, check=True).stdout
assert git("rev-parse", f"{commit}^{{tree}}").decode().strip() == manifest["tree"]
bad = 0
for group, files in manifest["files"].items():
    for path, want in files.items():
        oid = git("rev-parse", f"{commit}:{path}").decode().strip()
        digest = hashlib.sha256(git("cat-file", "blob", f"{commit}:{path}")).hexdigest()
        if (oid, digest) != (want["git_object_id"], want["sha256"]):
            bad += 1; print("MISMATCH", group, path)
for path, want in manifest["production_pin"]["pinned_object_ids"].items():
    if git("rev-parse", f"{commit}:{path}").decode().strip() != want:
        bad += 1; print("PIN MISMATCH", path)
print("mismatches:", bad)
PY
```

Expected final line: `mismatches: 0`. Then verify this directory:

```bash
cd docs/qualification/v1-rc-2026-12-17 && sha256sum -c SHA256SUMS
```

The sums are of the committed (LF) bytes. On Windows, clone with
`git clone -c core.autocrlf=false …` before checking them.

**Line endings.** On a checkout made with `core.autocrlf=true` (the Git for
Windows default), the working-tree file `scripts/qualify_sec_recovery.py`
hashes to `58dcae38…f6bdd3ab8`, and `--plan` prints that value as
`harness_sha256` (recorded in
[`evidence/…/10-e5-plan-autocrlf-true-checkout.txt`](evidence/windows-host-2026-12-18/10-e5-plan-autocrlf-true-checkout.txt)).
The E5 preflight hashes the file it is about to run, so such a checkout would
be refused. The qualifying checkout is made inside the Linux guest, where Git
does not convert line endings by default; the packages make the LF digest a
checked precondition.

## Issue #67 reconciliation (E4 platform status vs E5 refusal-check instructions)

Resolved on the candidate already; no further code or gate change is needed.
Commit `e72b29f8dfb54122bc2a2b01a16b799a87106a79` (contained in `d3a7d01…`)
made the three corrections #67 asked for, and this preparation confirmed each
of them at `d3a7d01…`:

1. `scripts/qualify_sec_capacity.py` `plan()` reports `guest_platform` as
   `SELECTED, UNVERIFIED: dedicated Hyper-V Ubuntu guest, fixed 4096 MiB, zero swap; …`
   with every gate and output key preserved (see
   [`evidence/…/20-e4-plan.txt`](evidence/windows-host-2026-12-18/20-e4-plan.txt)).
2. `docs/verification/v1-e5-authorization-package.md` §1 and
   `docs/verification/v1-qualification-checklist.md` (E5 §1) state that the
   direct no-token `--execute-authorized` smoke check is owner-only and
   optional. For anyone other than the owner, the permitted evidence is
   `tests/test_sec_recovery_auth.py::test_real_cli_refuses_before_creating_output`
   (passed here, see [`evidence/…/32-e5-refusal-regression.txt`](evidence/windows-host-2026-12-18/32-e5-refusal-regression.txt)).
3. `docs/verification/v1-qualification-checklist.md` (E4 §1) separates
   owner-supplied Hyper-V host evidence (VM identity, fixed 4096 MiB assigned
   memory, Dynamic Memory off, architecture, isolated disk) from guest-observed
   evidence, and says that guest self-measurement does not prove the host-side
   facts.

One documentation-only residue remains, outside #67's stated scope:
`docs/verification/v1-platform-options.md` is still headed "decision pending"
and lists Docker Desktop first, which is out of date now that Hyper-V Ubuntu
has been selected. These packages follow the selected platform and refer to
that file only for history. Correcting it means editing a file in the frozen
candidate tree, which would change the candidate SHA, so it belongs with the
already-planned E6.2 documentation reconciliation at the final freeze. It has
no effect on any gate.

## What is not authorized

- Running E4 (`qualify_sec_capacity.py --execute-authorized`) or E5
  (`qualify_sec_recovery.py --execute-authorized`), with or without an
  authorization file.
- Writing, filling in or signing either authorization JSON. Only the owner
  writes those, outside the repository, after independent review.
- Creating, starting or modifying any VM, or rebooting the host, other than
  as the owner's own steps. The Hyper-V role is installed and running. Per the
  owner decision of 2026-12-18 on #66, guest creation for preparation was
  performed by the owner using `create-et-guest.ps1`; the
  existing guest is resumed as described in `e4-package.md` §3.1.1.
- Terminating any process. E5's scope is limited to the disposable synthetic
  worker processes that the harness itself spawns inside the isolated guest.
- Changing the frozen candidate, any pinned production path, or any gate,
  authorization or approval logic.
- Merging, tagging, releasing, live provider access, paid or cloud resources.

An E4 authorization can never authorize E5, and the reverse also holds: the
two use different schemas and statements.

## Pending E4 artifacts

A review of these packages does not accept the E4 artifacts that are still
pending: the full private review package and snapshot bytes (75 entries, 24
responses), the historical and exact-candidate generated manifests, the
independent manifest/oracle acceptance, and the Hyper-V host and guest
evidence. See `e4-package.md` §4.2. The E4 stop conditions stay in force until
each has been obtained and independently verified.

## Manual conditions

The authorization validators compare the document's fields with the live
checkout, evidence, environment and (for E4) guest facts. They do not
authenticate the document's author, verify any signature, check the effective
user or VM identity (E5), check lane order, enforce isolation, or prevent a
second run after an output directory has been removed. Those conditions are
procedural, and each has an owner or operator checklist step: `e4-package.md`
§4.1 and `e5-package.md` §4.1. E4 additionally requires an **observed** guest
identifier; `owner_attested` is not acceptable. Stronger technical enforcement
would need a separately reviewed candidate change and refreshed exact-SHA
evidence.
