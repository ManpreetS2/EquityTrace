# DRAFT — Request for E5 crash/process-termination authorization (exact harness)

**This is a request, not an authorization.** It is a draft for the owner to
consider only after independent review of [`e5-package.md`](e5-package.md) and
of the six frozen cases at the exact harness below. It is separate from E4:
an E4 authorization cannot authorize E5, and approving E4 does not imply this
request.

## Binding values

| Field | Value |
|---|---|
| Repository | `ManpreetS2/EquityTrace` |
| Candidate commit (`harness_head`) | `d3a7d0161b7f942477110925ce937dfa81ce34e2` |
| Candidate tree | `75bb04de1802a1a5ca5a2d61642ade38eb10eccb` |
| Harness `scripts/qualify_sec_recovery.py` sha256 (`harness_sha256`, LF bytes) | `5e1f071a0427011fca0285b014cc1fec1387b3dc0d74d9f4f9fbe189cef0da62` |
| `scripts/recovery_authorization.py` sha256 | `88cee108428e011be32143f4f00d51b6895c653c493bf43ec4f4b6148d5c9a96` |
| `scripts/sec_recovery_checks.py` sha256 | `f6a869e7c4f8f5bab1f7ec1a28842fc3719d4b2995b4e1a055625678647dd645` |
| `production_sha` | `240d3c0f8b4d04b9f1d667e73b16b15b445820ac` |
| `src_tree` | `6d43cdbd5bd21d872a84a1bc7a3de5bf5a41f876` |
| Isolated environment | the dedicated disposable Hyper-V Ubuntu guest (`e4-package.md` §3), new clone directory, unprivileged user, no `sudo` |
| Package identity | this directory at the reviewed pull-request head; digests in [`SHA256SUMS`](SHA256SUMS) |

## Conditions that must all be met before signing

1. Independent review of `e5-package.md` and of all six frozen cases, phase and
   acknowledgement-ambiguity handling, and the authorization binding, at
   exactly the commit and harness digest above. The most recent recorded
   independent review covers earlier heads, so it must be redone for this
   harness.
2. Owner decision on lane order: an accepted E4 result, or an explicit
   decision to run E5 first.
3. In the guest: steps 1–3 of `e5-package.md` §5 produced the expected
   outputs (LF digest, plan, normal-only self-check, 86 offline tests).
4. The candidate commit is unchanged and `scripts/qualify_sec_recovery.py`,
   `sec_recovery_checks.py` and `recovery_authorization.py` are unchanged. Any
   change voids this request.

## What would be authorized

Exactly one invocation of `qualify_sec_recovery.py --execute-authorized` for
the six frozen recovery cases, against the stated commit and harness, writing
to one new output directory. It covers deliberate `process.kill()` termination
of the synthetic qualification worker that the harness itself spawns for each
case (six terminations in total), inside the isolated guest, **and nothing
else**. It does not cover terminating any host, system or unrelated process,
any retry, spending, destructive changes, live provider access, merge, tag or
release. An acknowledgement race or missing phase coverage is INCONCLUSIVE,
never a pass.

## Authorization document the owner would write (outside the checkout)

The object must contain exactly these keys. The owner fills in only the `<…>`
values, writes the file outside the checkout and outside the output
directory, and never commits it. The code rejects placeholders: any of `<`,
`>`, `OWNER`, `TODO`, `FILL` in `authorized_by` or `output_directory`.

```json
{
  "schema": "equitytrace-recovery-authorization-v1",
  "statement": "I authorize exactly one invocation of qualify_sec_recovery.py --execute-authorized for the six frozen recovery cases, against the stated commit and harness, writing to the stated new directory. This authorizes deliberate process.kill() termination of the synthetic qualification worker in each case and of nothing else. No retry is authorized, and an acknowledgement race or missing phase coverage is INCONCLUSIVE, never a pass.",
  "harness_head": "d3a7d0161b7f942477110925ce937dfa81ce34e2",
  "harness_sha256": "5e1f071a0427011fca0285b014cc1fec1387b3dc0d74d9f4f9fbe189cef0da62",
  "production_sha": "240d3c0f8b4d04b9f1d667e73b16b15b445820ac",
  "src_tree": "6d43cdbd5bd21d872a84a1bc7a3de5bf5a41f876",
  "cases": [
    "before_commit-direct_index_first",
    "before_commit-recovery_close_index_first",
    "pre_or_during_commit-direct_index_first",
    "pre_or_during_commit-recovery_close_index_first",
    "after_ack-direct_index_first",
    "after_ack-recovery_close_index_first"
  ],
  "output_directory": "<ABSOLUTE_NEW_DIRECTORY_IN_THE_GUEST_e.g._/srv/et-qual/e5-crash-run-01>",
  "authorized_by": "<NAME_AND_REFERENCE>",
  "authorized_at": "<YYYY-MM-DDTHH:MM:SS+00:00>",
  "expires_at": "<AT_MOST_7_DAYS_AFTER_authorized_at>"
}
```

The statement above is byte-identical to `AUTHORIZATION_STATEMENT` in
`scripts/recovery_authorization.py` at `d3a7d01…` and to the value printed by
`--plan` ([`evidence/…/22-e5-plan.txt`](evidence/windows-host-2026-12-18/22-e5-plan.txt)).

## Owner decision (to be completed by the owner only)

- [ ] Independent review conditions 1–4 above are met (reviewer and links recorded).
- [ ] I approve E5 for harness `5e1f071a0427011fca0285b014cc1fec1387b3dc0d74d9f4f9fbe189cef0da62` at commit `d3a7d0161b7f942477110925ce937dfa81ce34e2`, limited to the harness's own synthetic worker processes inside the isolated guest, and will write and sign the document above outside the repository.

The decision is recorded on issue #60. A check mark in this file is not itself
an authorization; only the signed external document is.
