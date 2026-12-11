# EquityTrace coordination checkpoints

Project-local state for the canonical policy in [`../COORDINATION_POLICY.md`](../COORDINATION_POLICY.md). The project is parked, so only the hierarchy is defined; handoff, heartbeat and event-queue files are created when the owner reactivates work. No state from any other project lives here.

Tooling (`coord-lease.sh`, `coord_failover.py`, `check-coordination-policy.sh`) is not duplicated here (policy section 13). Run it from the repository that hosts it with `COORD_CHECKPOINT_DIR` pointing at this directory.
