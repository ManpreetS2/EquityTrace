# EquityTrace v1.0 owner decision packet — draft

> **2026-12-25:** the current state of E4 and E5 for v1.0.0 is in
> [readiness](../releases/v1.0-readiness.md). The text below is older.

This packet records what remains to be established. It does not authorize execution, a merge, a tag or a release. Source and CI fields must be refreshed for the final reviewed candidate SHA; never transplant a prior branch's green status.

| Category | Current evidence and status |
| --- | --- |
| Implemented | #38 product baseline plus E2 SEC memory correction, E3 capacity-adapter preparation, E5 crash-readiness work and approved #36 planning text are combined in the draft candidate. Consult the draft PR for exact component heads and current candidate SHA. |
| Reviewed | Coordinator reported acceptance of the exact source tips. Independent review of the final integrated code, documentation and fresh-environment evidence is pending. |
| Integrated | Isolated draft candidate only. It is not merged to main; no protected branch was changed. |
| CI | Pending exact-final-head CI and local gate ledger. Earlier branch results do not transfer. Record job URLs, SHA and failure causes once available. |
| Fresh environment | A narrow offline, separate-environment verifier is included. Record its final SHA, commands, exit codes, negative controls and external evidence path; this is not a full product release suite or resource qualification. |
| Capacity | First attempt FAILED (2026-12-21, EquityTrace #59). E4 has since been accepted by the owner with stated deviations (2026-12-25); see readiness. Private source/review inputs were hash-inventoried, but generated fixtures/manifests need independent approval and guest selection. The full 4-GiB matrix requires separate owner authorization. |
| Crash | NOT QUALIFIED. Ordinary rollback and normal-exit controls are not deliberate termination or crash-durability evidence. Any termination exercise requires separate owner authorization. |
| Released | v1.0 is not tagged or published. Protected merge, tag and GitHub Release require explicit owner permission after gates are satisfied. |

## Decisions after review

1. Select one independently verified 4-GiB, swap-free guest and a no-spend arrangement; see [platform options](v1-platform-options.md). Approve any change to paid resources separately.
2. Review regenerated synthetic fixture hashes, independent oracles and adapter boundaries, including XOM's single-batch exception, MSFT name qualification and preserved SYNTH.Q.A. Decide whether to authorize the finite capacity run. A recovered multi-request snapshot is not a verified historical provider vintage.
3. Separately review a bounded crash-termination plan before deciding whether to authorize it. A missing or ambiguous phase acknowledgment is inconclusive.
4. After exact-head validation and independent review, decide whether to authorize the proposed protected-branch integration, tag and publication. No current decision to release is implied.

The canonical project scope is [PROJECT.md](../../PROJECT.md); the current evidence/gate detail is [v1.0 readiness](../releases/v1.0-readiness.md). Historical measurements remain historical, private source artifacts stay out of public Git, and no new live provider data is substituted for the pinned corpus.
