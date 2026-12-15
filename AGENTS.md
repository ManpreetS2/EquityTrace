# EquityTrace — agent instructions

**Read first, in order:**

1. [`docs/COORDINATION_POLICY.md`](docs/COORDINATION_POLICY.md) — canonical, cross-project agent coordination policy (rotation, failover, stable leadership with worker reintegration, single-leader lease, event queue, independent review, no paid overages, owner authorization boundaries). It is version-identical across the owner's repositories; do not edit this copy on its own.
2. [`docs/PROJECT_MAP.md`](docs/PROJECT_MAP.md) — module navigation and invariants.

## Project-specific limits (these override the policy where stricter)

- **Active (owner authorization 2026-12-11).** The owner resumed EquityTrace development and set a standing cross-project failover rule (policy section 17). Work only inside the approved operating agreement in `PROJECT.md` (v1.0 feature freeze; one primary core architecture writer at a time; disjoint parallel lanes for evidence, independent review, harness and documentation). The coordination policy itself authorizes no product scope beyond that agreement.
- Draft PRs only; the owner merges.
- The private research corpus and any credentials are never committed. Synthetic fixtures only.
- Qualification and campaign execution paths that require explicit owner authorization (capacity qualification E4, crash/process-termination qualification, `--execute-authorized`, protected-branch merges, tags, publication) are never run by an agent without that separate authorization recorded by the owner. Preparing, reviewing and verifying them offline is allowed; running them is not.
- No paid services or overages.

## Coordination files (this project only)

`docs/checkpoints/` holds this project's own coordinator handoff, heartbeat, event queue and `COORD_PROVIDERS.json` once work is active. Nothing from another project is copied here; see `docs/checkpoints/README.md`.

## Mandatory continuity gate

Read `AGENTS.md`, the canonical coordination policy (§§17–22), project instructions and current authorized handoff/queue on startup, restart or context compaction, leadership change, after each assignment and before idle. Check all approved projects for actionable work, not only this project's feature backlog. Record blockers and recommended decisions, transition eligible agents at a safe checkpoint, and suspend only under the policy's pre-idle gate. A heartbeat alone is not productivity. Do not assume authority from a static roster; verify the live lease and epoch. Preserve project-specific restrictions and keep the private cross-project registry out of public git.

## Ready-to-run handoff packages

On startup, replacement, model/provider change or context compaction, follow coordination policy §22. Read the current authorized startup/assignment package and verify its exact starting state, scope and authority; acknowledge and execute the next safe action. Keep package records in the existing handoff/queue/PR, refresh at material changes, and preserve unfinished work. Do not redo completed discovery or rely on old conversation history. Coordinator transfers still require §19 lease and recovery acceptance; worker packages never grant leadership. Keep private operational information out of public repositories.
