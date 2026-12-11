# EquityTrace — agent instructions

**Read first, in order:**

1. [`docs/COORDINATION_POLICY.md`](docs/COORDINATION_POLICY.md) — canonical, cross-project agent coordination policy (rotation, automatic failover/failback, single-leader lease, event queue, independent review, no paid overages, owner authorization boundaries). It is version-identical across the owner's repositories; do not edit this copy on its own.
2. [`docs/PROJECT_MAP.md`](docs/PROJECT_MAP.md) — module navigation and invariants.

## Project-specific limits (these override the policy where stricter)

- **Parked.** Do not start EquityTrace implementation work unless the owner reactivates it. The coordination policy is documentation here; adopting it does not authorize starting product work.
- Draft PRs only; the owner merges.
- The private research corpus and any credentials are never committed. Synthetic fixtures only.
- Qualification and campaign execution paths that require explicit owner authorization (for example `--execute-authorized`) are never run by an agent without that authorization recorded by the owner.
- No paid services or overages.

## Coordination files (this project only)

`docs/checkpoints/` holds this project's own coordinator handoff, heartbeat, event queue and `COORD_PROVIDERS.json` once work is active. Nothing from another project is copied here; see `docs/checkpoints/README.md`.
