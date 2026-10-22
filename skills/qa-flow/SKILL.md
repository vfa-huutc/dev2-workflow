---
name: qa-flow
description: Resume an explicit local task through spec, Q&A, cases, independent audit, optional verification and task closure. Uses revision-bound engine gates; documents-only by default.
---

# qa-flow

Read `PLUGIN/docs/conventions.md` and `PLUGIN/docs/local-workflow.md`. Input: explicit TASK workspace, feature and
goal (`analyze | cases | verify | change`). Reuse established values; missing workspace → setup in documents-only mode.
Every engine call is `python3 -B PLUGIN/scripts/workflow_cli.py --workspace TASK <command>`.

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
| `plan_run` | test-run only for authorized available runtime capabilities and the engine-selected cases |
| `reconcile_run` | inspect `run_sync` paths/reasons, repair or verify changed local results and `record-run`; never substitute manual OK |
| `review_results` | inspect NG/Pending/Not test/Flaky, triage or manual evidence intake; plan retest as needed |
| `resolve_issues` | impact → triage → proposal/review → patch artifact/review → full impacted retest; if all primary cases are obsolete, use explicit `retire-issue`; environment/manual/spec issues with partly obsolete scope bind the surviving cases through an approved proposal with `retired_cases` (no patch) |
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
