---
name: qa-flow
description: Run the whole dev2-workflow for a feature (spec-analyze → qa-questions → testcase-gen → testcase-audit → test-run → report-deploy), stopping at human checkpoints and resuming from status.json. Use when the user wants the full flow for a spec.
---

# qa-flow

Read `PLUGIN/docs/conventions.md` first. Input: feature slug (+ spec path on first run).

Read `qa/<feature>/status.json` (absent = start). Continue from the next step, invoking the step skills in order:

0. `dev2-workflow:setup` — only if the current repo has no workspace in `~/.dev2-workflow/projects.json`.
1. `dev2-workflow:spec-analyze` — pause if `waiting_on: screenshots`.
2. `dev2-workflow:qa-questions` — **checkpoint 1**: stop while the client/PM answers, unless the dev says to continue with
   open questions. When the dev says answers are in, run it in Mode B first.
3. `dev2-workflow:testcase-gen`
4. `dev2-workflow:testcase-audit` — **checkpoint 2**: stop until the dev approves.
5. `dev2-workflow:test-run` — ends with **checkpoint 5**: local report preview; stop until the dev has looked at it. **checkpoint 3** (fresh dev DB dump) and any profile checkpoints from `qa/profile.md` happen inside it.
6. `dev2-workflow:report-deploy`

At every stop, print the **Outputs** block of everything produced so far (conventions), write `status.json` and tell the dev exactly what you are waiting for and how to resume
(`/dev2-workflow:qa-flow <feature>`). Never skip a checkpoint on your own.
