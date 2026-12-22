# DRAFT — Request for E4 capacity qualification authorization (exact SHA)

**This is a request, not an authorization.** It is a draft for the owner to
consider only after independent review of
[`e4-package.md`](e4-package.md) and of the generated manifest at the commit
below. Approving this request does not authorize E5.

## Binding values

| Field | Value |
|---|---|
| Repository | `ManpreetS2/EquityTrace` |
| Candidate commit (`harness_head`) | `d3a7d0161b7f942477110925ce937dfa81ce34e2` |
| Candidate tree | `75bb04de1802a1a5ca5a2d61642ade38eb10eccb` |
| `production_sha` | `240d3c0f8b4d04b9f1d667e73b16b15b445820ac` |
| `src_tree` | `6d43cdbd5bd21d872a84a1bc7a3de5bf5a41f876` |
| Pinned `uv.lock` / `pyproject.toml` objects | `436ef02aeccf86a68375085bf03aae5fad4bf86b` / `41beabe668ca6aee10870429e0f8d78cf2275cfd` |
| `scripts/qualify_sec_capacity.py` sha256 | `7844d94d3c024b4a0e2c56cad02ef6007bb8abfd9caecf14c3bdd926e0893183` |
| Evidence `package_id` | `review-snapshot-20261029T053350Z-v1` |
| Expected published snapshot manifest pin (not an owner verification) | `87231b458d5fd5bd445365e7a77ac5983c029988f7d5bbfac63bdcc115c3bcdf` |
| `design_pin` | `92902bb5c04c34fe023da5c854f88bfe30a21e5b` |
| Guest | `et-e4-qual-01`; VM ID `f38bee3f-269c-4a43-8e89-41a9f8042555`; hardware UUID `de4491d2-c155-45c3-8918-678937d35de9`; machine-id `afe8605a94fd4b099f817d09dccf55fb`; fixed 4096 MiB, Dynamic Memory off; zero swap observed; run as `etqual` |
| Reviewed pre-authorization baseline | `e4-package.md` §3; host recheck sha256 `eb5e5d943aa58286094672785127005e6f3b539b2fe5688d1e512328d4812804`; guest recheck sha256 `dc83972673a1c16f57fabbd957fcd0a78d39cf947391da93b4b79f5906a655c3`; no competing VM at 16:46:03–04 Pacific, 2026-12-18 |
| Package identity | this directory at the reviewed pull-request head; `candidate-identity.json` sha256 as listed in [`SHA256SUMS`](SHA256SUMS) |

## Conditions that must all be met before signing

1. Independent APPROVE of `e4-package.md` and the candidate at
   `d3a7d0161b7f942477110925ce937dfa81ce34e2`, by a reviewer who did not
   author the adapter or harness.
2. Host-side Hyper-V evidence (`e4-package.md` §3.2) and guest-observed
   evidence (§3.3) collected and reviewed; every criterion met.
3. Generated manifest regenerated at the commit above: `all_totals_match: true`;
   differs from the `e72b29f8…` manifest only at `/code/head` and
   `/code/production/head`; independent checker `0 failed`; independently approved.
4. `--verify-evidence` passed in the guest (75 manifest entries, 24 responses).
5. The candidate commit is unchanged. Any new commit that the run would check
   out voids this request.
6. Every pending artifact in `e4-package.md` §4.2 has been obtained and
   independently verified. Review or approval of the package alone does not
   satisfy this condition.
7. The manual conditions in `e4-package.md` §4.1 are accepted as procedural
   controls, with their checklist steps assigned: M1 owner authentication and
   recorded decision with the authorization file's sha256, M2 **observed**
   guest identity (`owner_attested` is not acceptable), M3 unprivileged
   execution in the dedicated guest, M4 host memory configuration, and M5
   single use. The validator does not authenticate the author, verify a
   signature, or enforce isolation.

## What would be authorized

Exactly one invocation of `qualify_sec_capacity.py --execute-authorized` for
the nine frozen cases on the stated guest, against the stated commit and
evidence, writing to one new output directory. No retry and no process
termination. A failed or inconclusive case ends the run. No live provider
access, no spend, no merge, tag or release.

## Authorization document the owner would write (outside the checkout)

The owner fills in the empty values, writes the file outside the
repository checkout, and never commits it. `statement`, `production_sha`,
`src_tree`, the published evidence pins and the order of `case_ids` must not be changed. The
code rejects placeholders: any of `<`, `>`, `OWNER`, `TODO`, `FILL` in
`authorized_by`, `output_directory` or the guest text fields. The empty
snapshot field must be filled by the owner with the verified value matching
the published pin above. Empty fields make this example invalid for execution.

```json
{
  "schema": "equitytrace-capacity-authorization-v1",
  "statement": "I authorize exactly one invocation of qualify_sec_capacity.py --execute-authorized for the nine frozen capacity cases, on the stated guest, against the stated commit and evidence, writing to the stated new directory. No retry is authorized, no process termination is authorized, and a failed or inconclusive case ends the run.",
  "harness_head": "d3a7d0161b7f942477110925ce937dfa81ce34e2",
  "production_sha": "240d3c0f8b4d04b9f1d667e73b16b15b445820ac",
  "src_tree": "6d43cdbd5bd21d872a84a1bc7a3de5bf5a41f876",
  "evidence": {
    "package_id": "review-snapshot-20261029T053350Z-v1",
    "snapshot_final_manifest_sha256": "",
    "design_pin": "92902bb5c04c34fe023da5c854f88bfe30a21e5b"
  },
  "output_directory": "",
  "guest": {
    "system": "Linux",
    "machine": "x86_64",
    "memory_total_min_bytes": 3758096384,
    "memory_total_max_bytes": 4294967296,
    "identifier": "afe8605a94fd4b099f817d09dccf55fb"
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
  "authorized_by": "",
  "authorized_at": "",
  "expires_at": ""
}
```

`guest.machine` is `x86_64` only if the guest's `uname -m` reports it (the
host is AMD64). Otherwise the request is void and must be redrafted.

## Owner decision (to be completed by the owner only)

| Owner-only record | Value |
|---|---|
| Verified private snapshot/package hashes and manifest review | |
| Immediate pre-run capture reference | |
| Signature / decision and date | |

- [ ] Conditions 1–7 above are met (reviewer and links recorded).
- [ ] I approve E4 for candidate commit `d3a7d0161b7f942477110925ce937dfa81ce34e2` and will write and sign the document above outside the repository.

The owner records the decision personally on issue #59, including the sha256
of the authorization file (§4.1 M1). A check mark in this file is not itself
an authorization. The authorization is the external document written by the
owner together with that recorded decision. "Signed" means exactly that; the
document carries no cryptographic signature, and the validator does not
authenticate its author.
