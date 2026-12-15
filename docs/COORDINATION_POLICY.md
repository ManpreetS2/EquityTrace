<!-- COORDINATION-POLICY id=agent-coordination version=1.4.0 -->
# Agent coordination policy

**Policy version:** 1.4.0 · **Adopted:** 2026-12-11 (owner directives: dynamic rotation, overnight autonomous execution, automatic failover, stable primary leadership with worker reintegration, cross-project persistence, cross-project failover, persistent autonomous continuity, per-agent roster reconciliation)
**Status:** default for every project and every future project unless the owner explicitly overrides it for that project.

This file is **byte-identical in every repository that adopts it** (currently the owner's approved projects). The version marker on the first line and the SHA-256 of the file are the identity of a version. It contains no project state. Each project keeps its own queues, checkpoints, ownership and handoff files; none of them are copied between projects.

Every agent reads this file at the mandatory continuity checkpoints in section 18. It is linked from each project's `AGENTS.md`.

## 1. Authority and precedence

1. The owner's explicit instructions override this policy.
2. Hard limits in the project's own docs (data, security, release gates, parked or frozen work) override this policy. This policy never authorizes starting work a project has parked.
3. This policy overrides habit and convenience.

## 2. Owner authorization boundaries (apply to every agent and every tool in this policy)

- The owner alone merges to a project's default branch. Agents open **draft** PRs and never merge or self-ACCEPT. Landing a reviewed draft onto a project's own integration branch is a coordinator action recorded on the board; it is not an owner merge.
- **No paid overages, upgrades, credits or new paid services.** Failover never routes around a usage limit, rotates accounts to evade one, or buys capacity. When nothing eligible has capacity, the answer is checkpoint and park.
- No real personal, health, financial or credential data in git. Synthetic fixtures only. Private corpora are never committed.
- No tool installs or new infrastructure without owner approval. Reuse what exists (section 13).
- Treat information about the owner and projects as private. Public repositories get no private project names, accounts or contact details.
- Reviewers never certify their own work (section 11).

## 3. Roles, hierarchy and eligibility

- Exactly **one coordinator** per project at any time. Everyone else is a worker or an independent reviewer.
- Each project lists its **hierarchy** in `docs/checkpoints/COORD_PROVIDERS.json`: an ordered list of agents, the **pool** each belongs to (agents that share one subscription share a pool), and whether each `canCoordinate`. The owner designates one **primary coordinator** (`primary`). The list order is only the order in which a successor is tried when a coordinator must be elected after a failure; it never moves leadership from a healthy coordinator.
- An agent is **eligible** to coordinate only if all of these hold: `canCoordinate`; it can delegate and read threads (proven by a demonstrated delegation, not claimed); its state is `AVAILABLE` or `BUSY`; its pool is not exhausted; it has not failed consecutively; it is not the independent reviewer of the work in flight.
- Default hierarchy rationale: the original lead first, then agents with proven delegation, ordered by observed capacity. Independent reviewers, agents without readable quota, and agents with no proven delegation default to `canCoordinate: false` until the owner enables them.

## 4. Atomic single-leader lease

Leadership is an append-only chain of epoch files `docs/checkpoints/.coord-leader.<N>`; the leader is the owner named in the highest `N`. A new epoch is created by hard link, which is atomic and fails if the file exists, so when several agents race from epoch `N` exactly one creates `N+1`; the rest get exit code 2 and **must not act as coordinator**. Takeover is compare-and-swap: `claim <me> <expected-current-holder>`.

- Implementation: `scripts/coord-lease.sh` (`show`, `claim`, `release`). It guarantees mutual exclusion and a monotonic epoch; **when** leadership changes is decided only by section 6 (a coordinator failure) and section 7 (an explicit owner instruction).
- A superseded coordinator stops coordinating immediately and does not resume without a new claim.
- Lease files are machine-local runtime state and are not committed.
- A schedule or recovery agent may only claim for the agent that the decision elects (section 6), never for itself unless it is that agent.

## 5. Provider availability and failure detection

### 5.1 States

Every agent has one of: `AVAILABLE` (recent proof of execution, idle), `BUSY` (running a turn), `EXHAUSTED` (its pool is in a known cooldown), `UNKNOWN` (anything not proven). **Unknown is never treated as available.**

### 5.2 Delivery is not execution

A message that was sent, queued or delivered proves nothing about the receiver. State becomes `AVAILABLE` or `BUSY` only on an **execution observation**: the agent started or finished a turn, posted a checkpoint, or acknowledged. A message delivered with no execution inside the ack timeout (default 15 minutes) makes the receiver `UNKNOWN` ("no ack"). An execution older than the evidence window (default 6 hours) no longer proves anything.

### 5.3 Failures and how they are classified

Detection reuses Agent Control's existing classifier and shared cooldown table (section 13); it is not reimplemented:

| Signal | Class | Effect |
|---|---|---|
| Output matching Agent Control's `QUOTA_RE` (usage/rate limit, 429, quota…) | quota | The agent's **whole pool** is `EXHAUSTED` until the provider-stated reset, else a flat cooldown (default 60 min). A cooldown is never shortened. |
| Output matching `BILLING_RE` (extra usage, credits, payment…) | billing | Pool `EXHAUSTED` for 24 hours. Never retried soon, never worked around, never paid. Checked before quota. |
| Output matching `AUTH_RE` (401, logged out, model unsupported…) or any other failed run | execution | Counts as a consecutive failure. Two in a row make the agent `UNKNOWN` until it executes successfully. Not treated as quota. |
| Delivered, not executed within the ack timeout | no ack | `UNKNOWN`. |
| `COORDINATOR_HEARTBEAT.md` older than 45 minutes **and** no execution by the coordinator in that window | stale heartbeat | Coordinator is considered failed. A stale heartbeat from a coordinator that is demonstrably executing is not a failure. |
| Owner-reported quota warning or exhaustion | quota | Recorded like a provider signal. |

### 5.4 Reset times and not pestering exhausted providers

- A known reset time is stored with the cooldown. **An exhausted pool is not contacted before its reset** (no pings, no probes, no assignments).
- After the reset, the pool stays `UNKNOWN` until it **executes** something (verification). At most one probe per agent per probe interval (default 30 minutes), and only one status ping, never real work.
- No quota polling: quota percentages are used only when the owner reports them or a tool exposes them. **Never invent a figure.** Where no reader exists (for example agents without a documented usage interface), capacity stays `unknown`; it is reported but never moves leadership.

### 5.5 Shared subscription quotas

Agents with the same subscription share one pool. Exhausting the pool exhausts every member at once, so a same-pool agent is never a failover target for an exhausted pool, and independent work does not count capacity twice. The same pool key is used across projects on the same machine because the cooldown table is shared.

## 6. Automatic failover

When the current coordinator is unavailable (exhausted, failed consecutively, no ack, or stale heartbeat without execution):

1. Elect the **designated primary if it is eligible, otherwise the first agent in hierarchy order that is eligible** (section 3), excluding the failing holder and its pool. Capacity for an emergency failover is judged by absence of provider failures plus any owner report.
2. The elected agent runs the decision with itself as `--me`; only the elected agent may claim, using the lease with the failing holder as the expected current holder. Losing the race is a no-op.
3. The new coordinator reads `COORDINATOR_HANDOFF.md`, updates it (Active, Tip, assignments), writes `COORDINATOR_HEARTBEAT.md`, appends one event row to `COORD_EVENT_QUEUE.md`, and resumes. Failover does not wait for the failed agent to cooperate. An emergency successor inherits the **full mission**, not only the current assignments: the owner directives, priorities, restrictions, project registry, board state and the policy itself, reconstructed from the last durable handoff (section 19).
4. If nothing is eligible: **SUSPEND**. Checkpoint exact commits, tests and remaining work, park, and resume when a pool resets. No paid overage.

## 7. Stable leadership and worker reintegration

Leadership is **stable**. It changes only on one of three things:

1. an **actual coordinator failure** (section 6);
2. **insufficient usable allowance** for the coordinator: its pool is exhausted (section 5), or the owner reports remaining allowance at or below 5% (section 10); or
3. an **explicit owner instruction** (a planned handoff, section 19).

Nothing else moves it. In particular, there is **no automatic return** of leadership: not because another agent ranks higher or is preferred, not because it has more allowance or has recovered, not because it is the primary. A provider that has recovered rejoins as a **worker**: after its reset it must **execute** something (delivery is not execution) before it is trusted, then the coordinator may assign it work or use it as an independent reviewer; it never claims the lease on its own and no tool elects it while the coordinator is healthy. If the primary failed and a successor leads, the primary does not take leadership back on recovery; only an explicit owner instruction does that. **An explicit owner decision beats the default hierarchy and the primary designation**; it is recorded in the handoff and the owner-decision register.

## 8. Preventing flapping, duplicate assignments and competing coordinators

- Leadership never returns on its own (section 7), so there is nothing to flap; emergency failover is never delayed.
- **An assignment id is held by one agent.** Assigning is an atomic create; a second assignment of the same id is refused with the current holder named. Reassignment is an explicit release plus a new assignment, recorded on the board.
- Competing coordinators are prevented by the lease. A schedule that wakes while another agent holds the lease must not coordinate; it may only report.

## 9. Event queue and batched checkpoint processing

- Routine agent checkpoints and reviews are queued and processed in batches at safe boundaries; do not switch context mid-task. Priority: **P0** security/data-loss/critical/owner interrupt, **P1** blocked agents, completed assignments, dependency unblocks, **P2** routine progress.
- Native delivery: `queue` for a busy agent's routine follow-ups; `auto` for an idle agent; `steer` only for P0/P1 unblocks; `restart` only explicitly. Deduplicate repeated checkpoints; agents send meaningful completion, blocker and review messages only.
- **Persist every owner instruction as a tracked task before handling inbound agent messages.** It is not done until its done-criteria are met, not when it is acknowledged.
- Board: `docs/checkpoints/COORD_EVENT_QUEUE.md`. No separate orchestrator.

## 10. Persistent handoff, heartbeat and recovery

- `COORDINATOR_HANDOFF.md` is kept current on every coordinator turn that changes the board: active projects and exact tips, assignments and ownership, pending reviews and dependencies, queues, outstanding owner decisions, routing policy, known allowances (verified, owner-reported or UNKNOWN), event-queue configuration, recovery instructions.
- `COORDINATOR_HEARTBEAT.md` carries `lastBeat`, `status`, `coordinator`.
- **Independent recovery**: a scheduled task bound to a thread other than the coordinator's wakes on an interval (30 minutes) and evaluates the decision. It never relies on an exhausted coordinator to ask for help. Verify the schedule exists before unattended runs. Schedules never coordinate while another agent holds the lease.
- Rotation also happens on owner request or when the owner reports remaining allowance at or below 5%. Handoff needs the successor's acknowledgment and a demonstrated delegation, then the outgoing coordinator withdraws and keeps only emergency reserve.

## 11. Independent review

Every code change gets an independent review by someone other than its author; reviewers verdict APPROVE or REVISE with evidence (tests run, behaviour checked), and a REVISE is re-reviewed after the fix. The coordinator does not review work it authored. Security-sensitive changes get a hard-security review. Nothing is called done without evidence; failures are reported with the output.

## 12. Model routing and shared allowance

- Use the cheapest capable model first; premium reasoning is for architecture and hard security only. Each project's `AGENTS.md`/`PROJECT.md` carries its routing table; where this policy and a project table differ, the project table governs.
- The pool of agents is shared: assign bounded tickets by capability and available included allowance, preserve productive sessions, checkpoint exact commit, tests, remaining work and ownership before reassigning on exhaustion, and never overlap conflicting writes.
- Completion is the objective, not spending every token. No artificial work, empty keep-alives or busy polling.

## 13. Reuse; no second implementation

Existing infrastructure is the implementation. This policy adds decisions on top of it:

| Concern | Implementation |
|---|---|
| Leadership lease | `scripts/coord-lease.sh` |
| Failure classification and shared cooldowns | Agent Control: `QUOTA_RE`, `BILLING_RE`, `AUTH_RE`, `mark_account_down`, `accounts.sqlite` |
| Failover decision logic | `scripts/coord_failover.py` (+ `scripts/test_coord_failover.py`) |
| Hierarchy, designated primary and thresholds | `docs/checkpoints/COORD_PROVIDERS.json` |
| Event queue, heartbeat, handoff | `docs/checkpoints/COORD_EVENT_QUEUE.md`, `COORDINATOR_HEARTBEAT.md`, `COORDINATOR_HANDOFF.md` |
| Delivery | native thread messaging and queue; scheduled tasks for recovery |

Scripts and tests live in the first adopting project and are invoked by path from others (`COORD_CHECKPOINT_DIR` points a run at the project whose board it should read and write) until the owner approves moving them into Agent Control, which is the long-term home. Do not fork them per project.

## 14. Overnight autonomous execution

Unattended operation is allowed inside sections 1 and 2: the coordinator keeps working the queue within existing policies, batches checkpoints, keeps the handoff and heartbeat fresh, and relies on independent recovery. Owner decisions that block work are deferred with a reason, not guessed. If every eligible allowance is exhausted, park and resume through supported mechanisms. This does not authorize paid usage or guarantee continuous background execution.

## 15. Per-project files (kept separate)

Each project owns: `docs/checkpoints/` (handoff, heartbeat, event queue, `COORD_PROVIDERS.json`), its queue and status docs, and its ownership table. No project state is copied into another. Machine-local runtime files (`.coord-leader.*`, `.coord-provider-state.json*`, `.assignments/`) are not committed.

## 16. Verifying that the copies match

`scripts/check-coordination-policy.sh [other-repo-path ...]` prints this file's SHA-256 and compares it with the same file in each path given. A mismatch means one copy is stale: update **all** copies in the same change, bump the version marker, and add a line below.

## 17. Cross-project failover (the whole pool is never idle)

The owner approves projects and orders them. The order is the owner's, is kept in the coordinator's private handoff, and is never written into a public repository's files (a public project names no other project).

1. **Blocked means all of:** every remaining item in the project needs an owner decision, an owner-run device or acceptance step, a separate owner authorization, or external input that no agent can supply. An item waiting for an independent review that an available agent can give is **not** blocked.
2. **Before declaring blocked**, list every unblocked item and assign it (reviews, tests, docs, verification, scoping). Do not call a project blocked because its feature backlog looks empty; look at review debt, unreviewed merged work, release-readiness checks, and claims the docs make that nothing verifies.
3. **Checkpoint the blocked project:** write one consolidated list of the owner decisions that remain, each with a recommended answer and what it unblocks, and keep the project's heartbeat and handoff current. Keep a minimal standby for it (the agents already holding its open reviews, or the lowest-allowance eligible agent).
4. **Transition every other available agent to the next approved project's actionable, authorized work.** The receiving project's own limits stay in force: its authorization state, execution authorizations, privacy and review rules. A transition authorizes no merge, no paid service, and no step that project reserves for a separate owner authorization.
5. **Return, do not flap.** When an owner decision lands or work unblocks, agents return to the earlier project at the next safe checkpoint. Moving work between projects never moves a coordinator lease (section 7).
6. **Idle is a defect.** At each recovery check the coordinator verifies that some agent holds assigned, actionable work in some approved project, or records why none exists. Repeating a "nothing to do" heartbeat while another approved project has actionable work is a coordination failure, not a valid steady state.
7. One coordinator per project (section 4). An agent may hold the coordinator lease of one project and work as a non-coordinator in another.

## 18. Mandatory continuity and pre-idle gate

Every agent must read `AGENTS.md`, this policy, its project-specific operating agreement, and the latest authorized handoff/queue: on startup, after restart or context compaction, after leadership transfer, after each assignment at a safe checkpoint, and before reporting idle. Resolve stale documentation against the latest verified branch and live lease; never assume a chat acknowledgment is completion. If the live board is inaccessible, report that limitation rather than inventing state or claiming leadership.

The coordinator maintains a private ordered registry of owner-approved projects, their active/blocked/parked state, approved scope, exact repository/ref, and next actionable work. Use the existing private handoff or equivalent existing board; do not publish cross-project names, paths or private state in a public repository. A project without explicit approval stays parked. Keep project-local queues and ownership distinct.

Before a worker becomes idle or a coordinator declares a queue exhausted:

1. Check current assignments and ownership, current branch tips, outstanding reviews/re-reviews, pending tests and integration, release-readiness gaps, and unfulfilled owner directives. Check all approved projects, not just the current feature backlog.
2. If authorized, actionable work exists, the coordinator assigns a bounded ticket; workers request it or claim an explicitly available ticket using the existing assignment guard. Check capability, allowance, independent-review eligibility, and nonoverlapping file ownership. Never bypass a project-specific approval or start a duplicate task. Do not interrupt an already productive worker.
3. Record each genuinely blocked item in the project's owner-decision register (existing register or `docs/checkpoints/OWNER_DECISIONS.md` if needed): exact blocker, evidence, recommended resolution, authority needed, and what the decision unblocks. Consolidate questions; do not invent owner consent. Keep sensitive details local.
4. If the project is blocked, apply section 17 immediately at a safe checkpoint. Move eligible capacity to the next approved project, including authorized offline preparation and independent review. Project readiness is not a prerequisite for transition when the project is genuinely blocked.
5. Before suspending, write a dated pre-idle result to the private handoff or appropriate project-local board: projects checked, exact tips, actionable work and assigned owners, blocked work, usable/unknown/exhausted pools, pending acknowledgments and next supported wake/reset condition. Only suspend when no authorized actionable task can be performed by any eligible available agent, or when an owner explicitly pauses the work. A task waiting for an available reviewer is actionable. Never manufacture work or spend quota on empty activity.

## 19. Complete coordinator handoff (acceptance gate)

Use this procedure for planned transfers and reconstruct it from the last verified checkpoint for emergency recovery. It supplements sections 4, 6, 7 and 10; it does not relax eligibility, quota floors, ownership, or authorization boundaries.

- Preserve unfinished work on appropriate draft branches or clearly identified local checkpoints; record exact commit SHA, dirty-tree scope, branch, test results, independent reviews, and remaining risks. Do not commit secrets, private data or runtime lease files. Do not overwrite another agent's work.
- Prepare the project status and owner-decision register for each approved project; record completed work, remaining actionable items, release blockers, ordered tickets, owners, dependencies, approval boundaries, and next concrete steps. Include the private project priority registry, policy versions, model-routing rules, no-paid-overage rule, provider evidence/reset times (UNKNOWN when unavailable), and recovery schedule ownership. No cross-project private details in public git.
- Verify policy copies match, successor eligibility and capacity under sections 3 and 5 as applicable, and that its independent-review responsibilities will remain valid. The designated primary or a higher-ranked agent is not automatically the active leader: only the lease says who is.
- For a planned transfer, the successor acknowledges the complete mission, priorities, restrictions, board state and next assignments before the atomic compare-and-swap lease claim. For emergency recovery, use the last durable handoff and section 6; do not wait for an exhausted agent.
- The successor reads back the live lease holder and epoch, updates handoff and heartbeat, confirms recovery coverage independent of its own failure where supported, and demonstrates a real acknowledged delegation or authorized bounded productive task if no worker is eligible. Keep existing recovery active until a replacement is verified; reconcile schedule IDs, avoid duplicates and never disable the only functioning recovery path.
- Outgoing coordinator stops all leadership writes and assignments once superseded, preserves productive worker work if still eligible, and records withdrawal. All coordinator board mutations obey existing lease fencing: the fenced `guarded` operation writes exactly six files, `COORD_EVENT_QUEUE.md`, `COORDINATOR_HANDOFF.md`, `OWNER_DECISIONS.md` and `LATEST.md` in `docs/checkpoints/`, and the project's `STATUS.md` and `docs/CONTINUOUS_QUEUE.md`; the heartbeat is written only by `beat`, and by `apply` when it takes the lease, and the lease only by the lease script. `STATUS.md` is the project root's own file and `docs/CONTINUOUS_QUEUE.md` sits under that project's `docs/`; both are located from the board directory (`<project>/docs/checkpoints`) of the project whose lease is being fenced, never from an environment variable or a path supplied by the caller, and a symlinked board directory, `docs/` or file is refused. Any other file is not a coordinator board and changes only through an ordinary draft pull request. If no eligible successor exists, checkpoint and suspend safely; never claim the transfer succeeded.
- Acceptance evidence: preserved changes; synchronized policy; consolidated owner decisions; next-project execution queue; successor acknowledgment or documented emergency reconstruction; verified lease epoch; reconciled recovery coverage; acknowledged assignment or evidenced productive execution. If all work is genuinely blocked, record that instead of inventing a demonstration. The incoming coordinator owns any remaining acceptance gaps and must not mark handoff complete until resolved.

## 20. Recovery checks include productivity, not only heartbeat

At each existing scheduled recovery check, evaluate both leadership health (sections 5–10) and the latest pre-idle evidence (section 18). Check whether approved actionable work lacks an owner, an assigned ticket has no execution/acknowledgment beyond its expected safe boundary, or the whole pool is idle despite authorized work. A fresh heartbeat alone is not evidence of productive operation.

If stagnation is detected, record the exact actionable ticket and blocker, notify the current lease holder using the existing event queue, and request assignment or project transition. A responsive coordinator resolves or explains the issue at a safe checkpoint. If the coordinator fails the existing recovery criteria, apply sections 5–6 and lease fencing; never seize leadership solely because a long-running task has no new commit. Workers may report or request work, not bypass the lease. When every project is legitimately blocked or every eligible pool exhausted, record one consolidated status and use only supported bounded reset/recovery checks; no artificial keep-alives or repeated owner questions.

The coordinator must verify this behavior in the installed environment with synthetic scenarios: blocked first project with an actionable second project; all projects blocked; unacknowledged work versus queued delivery; exhausted shared pool; competing lease claim; restart/context loss; planned and emergency handoff. Record what was actually tested. Documentation adoption does not prove live scheduler integration or grant access to unavailable interfaces.

## 21. Per-agent roster reconciliation (recovery and restart)

After every context compaction, restart, recovery wake-up and assignment completion, the coordinator reloads the owner directives, the project's operating agreement, `AGENTS.md`, this policy, and the handoff and board from disk, not from conversation memory, and then inspects **every agent individually**. For each agent it records in `COORDINATOR_HANDOFF.md` under "Agent roster": its assignment and project, its actual run status, provider availability (state from section 5, with evidence), last meaningful progress, any pending review or blocker, and its next eligible assignment. Any eligible idle agent with actionable work in any approved project is assigned immediately, and its execution is verified afterwards (section 5). One active worker never satisfies this check. It uses the existing recovery schedule; it adds no schedule or framework.

## 22. Ready-to-run handoff packages (coordinator and worker)

A thread reset, model/provider change, planned leadership transfer or worker replacement must resume the existing mission, not start a new discovery project. Maintain compact, current handoff packages at safe checkpoints so an unavailable outgoing agent is never required to reconstruct its own work. Use existing private coordinator handoff, project-local queue/checkpoint records and draft PRs; no new service, global orchestrator, duplicate status database or schedule. Packages are a structured view of existing state, not a second source of truth.

### 22.1 Coordinator startup package (private, maintained by the lease holder)

Keep one clearly marked **Current startup package** section in the existing private coordinator handoff. Replace the current snapshot rather than appending repeated copies; preserve existing historical evidence separately in the existing logs. Refresh it when owner instructions, leadership, provider capacity, task ownership, candidate tips or review/authorization state materially change, and before planned transfer or archive. Each field can link to the authoritative record rather than duplicating long material.

Required fields:

| Field | Required content |
|---|---|
| Identity and freshness | Package revision/timestamp, outgoing and designated incoming role, current lease holder/epoch as observed (not authorization to claim), policy version and exact source refs |
| Mission and owner boundaries | Ordered approved projects, priority and completion criteria, owner directives, explicit pause/resume status, prohibited actions, pending owner decisions and what each blocks |
| Repository resume map | Per-project exact remote candidate ref/SHA, relevant worktree paths and branch ownership, local/remote divergence and dirty-tree checkpoints, existing specs and tooling instructions, pending integration order |
| Worker roster | Every configured eligible worker's actual provider/model/effort, thread identifier, current run state, ticket/branch/SHA, last progress, queue, reviewer and next eligible task; record exclusions and unavailable providers |
| Resource ledger | Auth/qualification, account-pool relationships, quota/reset/credit evidence with timestamp and timezone, UNKNOWN when missing, privacy approval scope, billing limits, spending authorization and safe probe rules |
| Action queue | Next three concrete executable actions, then ordered remaining tickets, owners, dependencies, acceptance criteria, review verdicts tied to exact tips, integration/release blockers |
| Runtime recovery | Authoritative lease and board locations, worktree isolation, recovery schedule ID/owner/interval/next run and actual verified status, stale-local warning and safe handoff/rollback procedure |
| Acceptance | What has actually been verified, what remains unverified, source links and one consolidated owner intervention list |

Do not collect or copy secrets, API keys, session credentials, personal records, private corpus or health data. Keep cross-project/account/thread/local-path details private; a public project gets only its own sanitized work package. Do not transmit private source to an unqualified provider. Packages do not expand owner authorization.

### 22.2 Worker assignment and replacement package

For each active ticket keep the following compact packet in its existing queue/checkpoint or draft PR record. Refresh when the worker reaches a safe checkpoint, produces a reviewable change, is blocked, receives a REVISE, or is about to be replaced. The coordinator must be able to reconstruct it without the departing worker.

```text
WORK PACKAGE — <ticket ID / revision / UTC timestamp>
Project and role: <project-local identifier; implement / review / test>
Mission and outcome: <one concrete task; why it matters>
Authority and scope: <allowed actions, paths, forbidden actions, dependencies>
Start here: <project instructions, exact base SHA, branch/worktree, relevant files>
Preserved state: <remote head, uncommitted checkpoint/owner, remaining changes>
Evidence so far: <commands, results, failures, exact reviewed SHA and verdict>
Finish criteria: <observable behavior, test commands, required evidence>
Independent reviewer: <eligible non-author or pending reviewer assignment>
Next action: <first executable step; blockers and safe alternatives>
Return checkpoint: <ticket, exact SHA, status, tests, remaining work, review needs>
```

Provide only context necessary for the ticket. Do not give a worker the full coordinator's private multi-project package. Use supported thread messaging, worktree isolation and existing ownership guards. If a change is unfinished, record the local diff location and owner; never reset/stash/delete another worker's changes without authorization and reconciliation.

### 22.3 Startup and transfer acceptance

For planned transitions, outgoing agent checkpoints at a safe boundary, updates the package, and makes authorized recovery material accessible before archive. For emergencies, incoming agent uses the last durable package, reconciles exact remote heads, live lease, actual run state and cooldowns, marks stale or missing fields UNKNOWN, and continues safe actionable work without waiting for the unavailable predecessor.

The incoming agent:
1. Reads the package and applicable AGENTS.md, policy and project specs; checks freshness and resolves conflicts using owner authority, verified remote state and live runtime evidence. A package is a snapshot, not permission to override these.
2. Acknowledges its role, task, allowed scope, exact starting tip, blockers, and next action in a short readback. For a coordinator, follow the atomic lease transfer and recovery acceptance in section 19; for a worker, do not claim leadership, acquire only the authorized ticket, preserve existing ownership and use the correct worktree.
3. Executes the first authorized bounded action (or confirms actual worker delegation and execution for a coordinator). Verify a real output or supported execution evidence; a delivered message or plan is insufficient.
4. Records package acceptance or exact remaining gaps in the existing handoff/queue. A planned coordinator migration is not complete until recovery is reconciled and one supported execution verified; if no eligible independent recovery is available, record the limitation and owner action required. An emergency takeover does not invent evidence or block all unrelated work.

After compaction, reload the current package and perform the section 21 roster check instead of re-reading entire chat histories. Do not restart completed work, automatically replay stale messages, or run full discovery/qualification again for unchanged, already verified resources. Reverify volatile state, changed capabilities, unresolved blockers and authorization. Never allow package preparation to stop productive, nonconflicting workers.

Measure handoff quality with observed time to acknowledged startup and first useful action, missing/stale fields, duplicate work, and recovery verification. Aim for one short startup turn with minimal readback and prompt useful execution; no guaranteed time bound or artificial quota use. At a safe boundary, validate the procedure for planned coordinator transfer, emergency recovery, worker replacement and context compaction using existing synthetic checks or bounded authorized runs. Record the result, not merely the existence of this policy.

## Version history

- 1.0.0 (2026-12-11): initial canonical policy.
- 1.1.0 (2026-12-11): section 17, cross-project failover (owner amendment: never leave the whole pool idle while another approved project has actionable work); removed a private project name from the shared text.
- 1.2.0 (2026-12-11): sections 18–20, mandatory pre-idle gate, complete handoff acceptance and productivity-aware recovery.
- 1.3.0 (2026-12-11): owner directive on stable leadership. Section 7 replaces automatic preferred-provider failback with stable primary leadership and worker reintegration (leadership changes only on a coordinator failure, insufficient usable allowance, or explicit owner instruction; a recovered provider rejoins as a worker; an explicit owner decision beats the default hierarchy; emergency successors inherit the full mission); sections 3, 6, 8, 16, 17 and 19 aligned; section 21 adds per-agent roster reconciliation.
- 1.4.0 (2026-12-11): section 22, compact durable coordinator startup and worker replacement packages, readback and first-useful-action acceptance, reuse of existing records and no unnecessary rediscovery.
