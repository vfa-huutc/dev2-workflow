---
name: qa-flow
description: Run the whole dev2-workflow for a feature (spec-analyze → qa-questions → testcase-gen → testcase-audit → test-run → report-deploy), stopping at human checkpoints and resuming from status.json. Use when the user wants the full flow for a spec.
---

# qa-flow

Read `PLUGIN/docs/conventions.md` first. Input: feature slug (+ spec path on first run, + new spec file when the client sent
a new version). Resolve WS (conventions); no workspace for this repo → run `dev2-workflow:setup` first.

Read `qa/<feature>/status.json` (absent = start) and route:

| status `step` / `waiting_on` | next |
|---|---|
| (none) | `dev2-workflow:spec-analyze`; the team already has test cases → testcase-gen "Existing test cases" (import), then test-run |
| `spec-analyze` / `screenshots` | stop until the dev adds them, then re-run spec-analyze |
| `spec-analyze` / `""` | `dev2-workflow:qa-questions` (Mode A) |
| `qa-questions` / `client answers` | **checkpoint 1** — stop; continue to testcase-gen only if the dev says so (open questions become assumption cases). Answers arrived → qa-questions Mode B, then testcase-gen |
| `qa-questions` / `testcase-gen` | answers already applied (`answers` file) → `dev2-workflow:testcase-gen`; questions in `open` stay assumption cases. New answers to those → Mode B again |
| `spec-diff` / `screenshots` | stop until the dev adds them, then finish spec-diff (read them, complete `spec-diff-<ver>.md`) |
| `spec-diff` / `testcase-gen` | `dev2-workflow:testcase-gen` (applies the diff) |
| `testcase-gen` / `testcase-audit` | coverage gate: `tc_xlsx.py coverage … --na … --trace …` must exit 0, else back to testcase-gen; then `dev2-workflow:testcase-audit`. **Imported set** (`imported: true`): coverage is information — show the gaps, don't send it back; ask the dev whether to audit. Skipped → `{"step": "testcase-audit", "waiting_on": "approved", "since": "<ISO date>", "notes": "audit skipped (imported set)"}`, then test-run |
| `testcase-audit` / `dev approval` | **checkpoint 2** — stop until the dev approves the audit fixes |
| `testcase-audit` / `approved` | `dev2-workflow:test-run` (**checkpoint 3** fresh local DB and profile checkpoints happen inside) |
| `test-run` / `local report review` | **checkpoint 5** — stop until the dev has reviewed the local preview |
| `test-run` / `reviewed` | `dev2-workflow:report-deploy` (asks before publishing) |
| `done` | report the URL; a new spec version → `dev2-workflow:spec-diff`, then testcase-gen → audit → test-run |

A new spec file given at any point → run `dev2-workflow:spec-diff` first, then continue from testcase-gen.

At every stop: print the **Outputs** block of everything produced so far (conventions), write `status.json`, and tell the
dev exactly what you are waiting for and how to resume (`/dev2-workflow:qa-flow <feature>`). Never skip a checkpoint on
your own, and never publish (deploy) without the dev's explicit OK in this conversation.
