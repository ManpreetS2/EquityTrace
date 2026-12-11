# EquityTrace coordination checkpoints

Project-local state for the canonical policy in [`../COORDINATION_POLICY.md`](../COORDINATION_POLICY.md). The project is active again (owner authorization 2026-12-11); only the hierarchy is defined here so far, and the active coordinator creates handoff, heartbeat and event-queue files when needed. No state from any other project lives here.

Tooling (`coord-lease.sh`, `coord_failover.py`, `check-coordination-policy.sh`) is not duplicated here (policy section 13). Run it from the repository that hosts it with `COORD_CHECKPOINT_DIR` pointing at this directory.
