# v1.0 release candidate readiness — 2026-12-18

**Preparation only. E4 and E5 have not run or passed. No protected merge,
tag or release is authorized by this record.**

The frozen qualification candidate is branch
`candidate/equitytrace-v1-rc-2026-12-17`, commit
`d3a7d0161b7f942477110925ce937dfa81ce34e2`, tree
`75bb04de1802a1a5ca5a2d61642ade38eb10eccb`; the production pin is
`240d3c0f8b4d04b9f1d667e73b16b15b445820ac`. This documentation branch is
separate and is not the qualification checkout. Its integration would change
the candidate commit and require the exact-head evidence to be reconsidered.

## Included changes and evidence

The isolated candidate contains the #55 candidate work and previously
reviewed #56, #58 and #64 changes; #68 is present at `e72b29f8…`. The final
candidate incorporates the #57 and #27 branch heads through merge commits
`229de42…` and `d3a7d01…`. Held #49, #50 and #54 were excluded in the E6
reconciliation; recheck the full diff and ancestry at protected integration.
Inclusion is not protected-branch acceptance.

At `d3a7d01…`, the preparation evidence in
[`evidence/windows-host-2026-12-18/README.md`](evidence/windows-host-2026-12-18/README.md)
records locked sync, non-executing E4/E5 plans and normal controls, 88 targeted
tests and two E4 authorization unit tests. Three Windows worker/controller
tests failed as documented; guest regressions remain required. The bytecode
caveat in that evidence applies. Candidate identity is verified from Git blobs
using [`candidate-identity.json`](candidate-identity.json).

The earlier `e72b29f8…` commit has the same tree as `d3a7d01…`: issue #61
records 1,096 offline tests and all five CI jobs passing at the earlier SHA
([run 49634321405](https://github.com/ManpreetS2/EquityTrace/actions/runs/49634321405)).
This is same-tree evidence, **not exact-commit CI**. No Actions run at
`d3a7d01…` was found in the repository run listing during this preparation;
exact-head CI and full E6 acceptance remain outstanding. Older full-suite,
demo and package-smoke results must not be relabelled as exact-head results.

The October 29 review package and snapshot were located and hash-verified on
the owner machine; guest transfer, guest verification, manifest generation and
independent oracle/manifest approval are pending. The reviewed host baseline
recorded no competing running VM at its observation time; complete baseline
and immediate pre-run evidence remain required. See [`e4-package.md`](e4-package.md).

## Remaining order and decision authority

1. Complete the private evidence verification in the guest, regenerate the
   candidate manifest, and obtain independent manifest/oracle approval; finish
   required guest controls, regressions, and full host/guest evidence.
2. Owner records a separate exact-commit E4 authorization. The owner may then
   run E4 within its single-use scope; an independent reviewer must accept the
   run and post-run evidence. A failure or inconclusive result stops the lane.
3. Owner's 2026-12-18 direction is E4 first, then E5. After E4 acceptance,
   complete the E5 prerequisites and immediate identity/non-root checks;
   the owner records a separate exact-harness E5 authorization. The owner may
   run E5 only within that scope; independent acceptance remains required.
4. Finish E6 exact-head CI, offline release gates, documentation reconciliation,
   ancestry, production pins, held changes, current main and mergeability; an
   independent reviewer must approve the final candidate. Any candidate change
   requires renewed SHA-bound qualification and verification as applicable.
5. Only after independent E4, E5 and E6 acceptance does the owner separately
   decide protected integration, merge method, tag and publication (E7).
   Verify the resulting commit, tag and release assets when authorized.

No qualification, merge, tag or publication is implied by this record.
