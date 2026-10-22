---
name: qa-flow
description: Run the whole dev2-workflow for a feature (spec-analyze → qa-questions → testcase-gen → testcase-audit → test-run → report-deploy), stopping at human checkpoints. A feature with a task engine workspace (TASK) resumes from engine `resume` with revision-bound gates; a legacy feature resumes from status.json. With --code <ticket> it also implements the spec in the app (spec-to-code) between the audit and the run. Use when the user wants the full flow for a spec.
argument-hint: <feature> [spec file] [--code <ticket> [module]]
---

# qa-flow

Read `PLUGIN/docs/conventions.md` and `PLUGIN/docs/local-workflow.md` first. Input: feature slug (+ spec path on first
run, + new spec file when the client sent a new version), optionally `--code <ticket> [module]`. Resolve WS (conventions);
no workspace for this repo → run `dev2-workflow:setup` first (documents-only mode needs no runtime).

**Which router.** A feature with an engine workspace (`TASK/task.json`) follows the engine: every engine call is
`uv run PLUGIN/scripts/workflow_cli.py --workspace TASK <command>`, and approvals, result freshness and closure come only
from its records. A feature without a TASK follows the legacy flow state (`status.py next`, below; on a feature that has a
`task.json` it answers `engine`). Never let
`status.json`, an older revision or an earlier conversation stand in for an engine record; `status.py` may mirror the
step pointer and the code-mode ticket of an engine-tracked feature, but it grants nothing. Code mode (`--code`) is
recorded with `uv run PLUGIN/scripts/status.py put qa/<feature> code=<ticket>` for either router; an engine task runs
spec-to-code once `independent_audit_and_approval` has passed and before `plan_run` (see the `plan_run` row).

## Engine tasks

Before routing, ingest all newly supplied inputs: spec changes, late or partial answers, cases edits and coverage reasons.
Use spec-diff for changed requirements and qa-questions for answer classification; neither is limited to an earlier stage.
Do not retain approval from `status.json`, an older revision, or an earlier conversation without the engine's matching record.

Call `resume` and follow its `next_action`:

| next_action | Work |
|-|-|
| `ingest_spec` | spec-analyze; retain selected source/version/dump refs in the spec input |
| `ingest_changed_spec_sources` | copied source bytes changed; review and re-ingest the current spec before any approval/run |
| `review_analysis` | show analysis and exact baseline; record human `analysis` approval with `--revision` |
| `generate_cases` | qa-questions if needed, then testcase-gen; zero questions proceeds automatically; a team that already has test cases → testcase-gen "Existing test cases" (import), then finalize and audit |
| `reconcile_or_finalize` | apply changes or record justified `keep` decisions against the changed input revision; finalize |
| `reconfigure_selection` | replace obsolete smoke IDs through `configure-selection` with actor/reason/current revision; finalize and reapprove |
| `answer_questions_or_approve_assumptions` | wait for missing answers or explicit revision-bound assumptions approval |
| `independent_audit_and_approval` | testcase-audit on the current source snapshot; finalize accepted edits, then approve that exact baseline |
| `plan_run` | code mode (`status.json` `code` set, spec-to-code not yet `committed`) → spec-to-code first; then test-run only for authorized available runtime capabilities and the engine-selected cases |
| `reconcile_run` | inspect `run_sync` paths/reasons, repair or verify changed local results and `record-run`; never substitute manual OK; a lost or unrepairable superseded run dir → `retire-run` with actor/reason (its cases need a new selection) |
| `review_results` | inspect NG/Pending/Not test/Flaky, triage or manual evidence intake; plan retest as needed |
| `resolve_issues` | impact → triage → proposal/review → patch artifact/review → full impacted retest; an issue closes only on results from a selection planned after its triage (`plan` adds every open issue's scope); if all primary cases are obsolete, use explicit `retire-issue`; environment/manual/spec issues with partly obsolete scope bind the surviving cases through an approved proposal with `retired_cases` (no patch); triage/proposal/manual JSON carry only their documented keys |
| `review_retired_scope` | no active cases remain; obtain `approve no-cases` with exact baseline and scope evidence per local-workflow.md; completion must not claim tests passed |
| `budget_exhausted_incomplete` | report incomplete coverage; request a changed budget/scope decision before a new plan |
| `close_local` | export local report/Excel results, obtain review and call `close --actor <human>` |
| `done_local` | return local outputs and remaining stated limitations |

After **every** cases mutation: ingest, then finalize; the finalized trace/coverage/Excel must agree before audit/run.
New or partial answers remain unresolved until fully classified; assumptions require explicit approval. Never change
expected behavior merely to pass a test. The task lifecycle stores proposals/review evidence; it does not apply patches.
Retain all question IDs; withdrawal/supersession requires `retire-question` with actor/reason/current revision; reopening one requires `reinstate-question` the same way.
After a baseline change, refresh proposal and patch reviews before retest; an edit for an intermediate spec does not
reconcile the latest spec. Retest must include mapped downstream and smoke cases, not only the issue's primary cases.

At each stop show goal, baseline revision, next action, unresolved/deferred work and **Outputs** with absolute paths.
Resume with `/dev2-workflow:qa-flow <feature>` and the same TASK. Local completion is sufficient; publication is a separate
user-requested action and is never part of automatic routing. Do not install, log in or start services to unblock this flow.

## Legacy flow state and code mode

**Code mode** (`--code`): spec → test cases → audit → **app code** → full run → report, in one flow. Record it once —
`uv run PLUGIN/scripts/status.py put qa/<feature> code=<ticket>` (+ `code_module=<module>`) — and every resume keeps it
until the report is published. The cases are approved before the code is written, so spec-to-code's own run of the
affected cases has audited cases to run.

A new spec file given at any point → run `dev2-workflow:spec-diff` first, then continue below.
Otherwise ask the state script — it reads `status.json` and the feature's files, so it also sees answers that came back
late, diffs or answers not applied yet and the newest run's review / deploy state:
`uv run PLUGIN/scripts/status.py next qa/<feature>` → `{"next", "why", "facts"}`. Do what `next` says:

| `next` | do |
|---|---|
| `spec-analyze` | `dev2-workflow:spec-analyze`; the team already has test cases → testcase-gen "Existing test cases" (import) |
| `screenshots` | **checkpoint 0** — list the missing visuals and ask: add them (then resume spec-analyze or spec-diff, which completes only those areas), or continue without them — the areas stay `image: missing` and become questions; then `status.py set qa/<feature> <step> <next waiting_on> notes="continued without screenshots: …"` (spec-analyze → `""`, spec-diff → `testcase-gen`) |
| `qa-questions:ask` | `dev2-workflow:qa-questions` Mode A (no questions → it goes straight on to testcase-gen) |
| `client-answers` | **checkpoint 1** — stop (show `facts.open_questions` and how long the flow has waited); continue to testcase-gen only if the dev says so (open questions become assumption cases): `status.py set qa/<feature> qa-questions testcase-gen` |
| `qa-questions:answers` | `dev2-workflow:qa-questions` Mode B — at any step: answers often come back after the cases or a run |
| `testcase-gen` | `dev2-workflow:testcase-gen` (generates, or applies the files in `why`); open questions stay assumption cases |
| `testcase-audit` | coverage gate first: `tc_xlsx.py coverage … --na … --trace …` must exit 0, else back to testcase-gen; then `dev2-workflow:testcase-audit` (partial when `why` lists case ids). **Imported set** (`imported`): coverage is information — show the gaps, don't send it back; ask the dev whether to audit. Skipped → `status.py set qa/<feature> testcase-audit approved notes="audit skipped (imported set)"` |
| `audit-approval` | **checkpoint 2** — show the audit summary again (testcase-audit step 3) and apply the fixes the dev accepts |
| `spec-to-code` | code mode: read `PLUGIN/skills/spec-to-code/SKILL.md` and follow it (it is only run on the dev's ask, and `--code` is that ask), with its "Inside qa-flow" inputs. Its plan approval is a checkpoint; it ends with the code uncommitted and a PR description |
| `code-commit` | **checkpoint** — list the uncommitted files (code + `tests/e2e-playwright/`) and the proposed commit message, and ask: the dev commits them themself, asks you to commit them now, or says to run on the uncommitted tree (the report then names `<sha>+dirty-…`). Commit only on that explicit ask (conventions "Never commit without the dev's permission"); a resume or an earlier OK is not one. Then `status.py set qa/<feature> spec-to-code committed` and go on |
| `test-run` | `dev2-workflow:test-run`, a full run (**checkpoint 3** fresh local DB and profile checkpoints happen inside) |
| `verifier` | the run stopped before its verifier: test-run steps 7–8 on `facts.run.path` |
| `preview-review` | **checkpoint 5** — the preview at `facts.status.preview` dies with the session: serve it again if the URL does not answer (test-run step 8), then ask the one question there |
| `report-deploy` | `dev2-workflow:report-deploy` (its publish question unless the dev already said "publish" in this conversation) |
| `done` | report the URL (code mode has ended: the next cycle takes `--code` again). Offer what comes next: `facts.run.pass_ids` → a re-run pass for those fix-plan rows (test-run "Re-run pass"); the devs fixed the app → a new full run in the next result round; a new spec version → spec-diff |

At every stop: print the **Outputs** block of everything produced so far (conventions), make sure the step recorded its
state (`status.py set`), and tell the dev exactly what you are waiting for and how to resume
(`/dev2-workflow:qa-flow <feature>`). Never skip a checkpoint on your own, and never publish (deploy) without the dev's
explicit OK in this conversation.
