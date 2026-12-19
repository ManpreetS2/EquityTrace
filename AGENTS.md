# EquityTrace — agent instructions (main)

This short file exists so agents can start tasks on `main`. The full operating agreement (`PROJECT.md`, coordination policy, project map) currently lives on the release-candidate branch `candidate/equitytrace-v1-rc-2026-12-17`. If your task needs it, read it there; do not copy or edit it from here.

## Hard limits
- Draft PRs only. The owner merges. Never merge, tag, publish or push to `main`.
- Never run qualification or campaign paths that need explicit owner authorization (capacity qualification E4, crash/process-termination E5, `--execute-authorized`). Preparing and reviewing them offline is allowed; running them is not.
- Do not change the frozen v1.0 release candidate, qualification files or release files unless the task says so.
- No paid services or overages. No credentials or private research data in git. Synthetic fixtures only.
- Stay inside the task. If the task is unclear or out of scope, stop and say why.

## Verify
`uv run pytest -q`. Some tests may already fail on a clean checkout; report exactly which failures are new, do not hide any.
