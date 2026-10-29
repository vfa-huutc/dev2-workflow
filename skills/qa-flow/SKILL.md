---
name: qa-flow
description: Run the whole dev2-workflow for a feature (spec-analyze → qa-questions → testcase-gen → testcase-audit → test-run → report-deploy), stopping at human checkpoints. One router — `status.py next` reads the feature's state and files and, when the feature has an engine task (opt-in), the engine's revision-bound next action. With --code <ticket> it also implements the spec in the app (spec-to-code) between the audit and the run. Use when the user wants the full flow for a spec.
argument-hint: <feature> [spec file] [--code <ticket> [module]]
---

# qa-flow

Read `PLUGIN/docs/conventions.md` (skip if already in context this session) first (and `PLUGIN/docs/local-workflow.md` when the feature has an engine task). Input:
feature slug (+ spec path on first run, + new spec file when the client sent a new version), optionally
`--code <ticket> [module]`. Resolve WS (conventions); no workspace for this repo → run `dev2-workflow:setup` first.

**One router.** `uv run PLUGIN/scripts/status.py next qa/<feature>` → `{"next", "why", "facts"}` is the only routing call.
It reads `status.json` and the feature's files — answers that came back late, diffs or answers not applied yet, the newest
run's verifier / review / deploy state — and, when `qa/<feature>/task.json` exists (**engine tracking, opt-in**: config
`engine: true` or `setup --engine`), the engine's `resume`: `facts.engine` carries its next action, baseline revision,
unresolved questions and pending changes, and `next` is that action in the flow's vocabulary (`why` starts with
`engine: <next_action>`). With the engine on, approvals, result freshness and closure come only from its records
(`uv run PLUGIN/scripts/workflow_cli.py --workspace TASK <command>`, TASK = `qa/<feature>`); `status.json` still mirrors
the step pointer and the code-mode ticket but grants nothing. Without the engine, `status.py set` is the record.

**Code mode** (`--code`): spec → test cases → audit → **app code** → full run → report, in one flow. Record it once —
`uv run PLUGIN/scripts/status.py put qa/<feature> code=<ticket>` (+ `code_module=<module>`) — and every resume keeps it
until the report is published. The cases are approved before the code is written, so spec-to-code's own run of the
affected cases has audited cases to run.

A new spec file given at any point → run `dev2-workflow:spec-diff` first, then continue below. Engine on: ingest every
newly supplied input (spec changes, late or partial answers, cases edits, coverage reasons) before routing —
`ingest <kind> <file> --finalize` finalizes in the same step; spec-diff classifies changed requirements and qa-questions
classifies answers at any stage.

Do what `next` says:

| `next` | do |
|-|-|
| `spec-analyze` | `dev2-workflow:spec-analyze`; the team already has test cases → testcase-gen "Existing test cases" (import). Engine on: it ends with `ingest spec` |
| `screenshots` | **checkpoint 0** — list the missing visuals and ask: add them (then resume spec-analyze or spec-diff, which completes only those areas), or continue without them — the areas stay `image: missing` and become questions; then `status.py set qa/<feature> <step> <next waiting_on> notes="continued without screenshots: …"` (spec-analyze → `""`, spec-diff → `testcase-gen`) |
| `spec-diff` | `dev2-workflow:spec-diff` (engine: the copied spec source changed — diff, then re-ingest the current spec before any approval or run) |
| `analysis-review` | engine goal `analyze`: show the analysis and the exact baseline; record the human `approve analysis --actor … --revision` |
| `qa-questions:ask` | `dev2-workflow:qa-questions` Mode A (no questions → it goes straight on to testcase-gen) |
| `client-answers` | **checkpoint 1** — stop (show `facts.open_questions` and how long the flow has waited); continue to testcase-gen only if the dev says so (open questions become assumption cases): `status.py set qa/<feature> qa-questions testcase-gen`. Engine on: that continuation is a revision-bound `approve assumptions`; partial answers stay unresolved until classified |
| `qa-questions:answers` | `dev2-workflow:qa-questions` Mode B — at any step: answers often come back after the cases or a run |
| `testcase-gen` | `dev2-workflow:testcase-gen` (generates, or applies the files in `why`); open questions stay assumption cases. Engine on: every cases edit ends with `ingest cases … --finalize` (and coverage reasons as `{"text": …}`) |
| `reconcile-finalize` | engine: a changed input impacts cases listed in `facts.engine.changes` — rewrite them or record a justified `keep` decision against that input revision (`reconcile`), then `finalize` |
| `reconfigure-selection` | engine: a configured smoke case is obsolete — `configure-selection` with actor/reason/current revision, then finalize and re-audit |
| `testcase-audit` | coverage gate first: `tc_xlsx.py coverage … --na … --trace …` must exit 0, else back to testcase-gen; then `dev2-workflow:testcase-audit` (partial when `why` lists case ids). **Imported set** (`imported`): coverage is information — show the gaps, don't send it back; ask the dev whether to audit. Skipped → `status.py set qa/<feature> testcase-audit approved notes="audit skipped (imported set)"`. Engine on: audit the current source snapshot, finalize accepted edits, then `approve audit --revision <baseline> --evidence <audit.json>` for that exact baseline (an engine task never skips the audit) |
| `audit-approval` | **checkpoint 2** — show the audit summary again (testcase-audit step 3) and apply the fixes the dev accepts |
| `spec-to-code` | code mode: read `PLUGIN/skills/spec-to-code/SKILL.md` and follow it (it is only run on the dev's ask, and `--code` is that ask), with its "Inside qa-flow" inputs. Its plan approval is a checkpoint; it ends with the code uncommitted and a PR description |
| `code-commit` | **checkpoint** — list the uncommitted files (code + `tests/e2e-playwright/`) and the proposed commit message, and ask: the dev commits them themself, asks you to commit them now, or says to run on the uncommitted tree (the report then names `<sha>+dirty-…`). Commit only on that explicit ask (conventions "Never commit without the dev's permission"); a resume or an earlier OK is not one. Then `status.py set qa/<feature> spec-to-code committed` and go on |
| `test-run` | `dev2-workflow:test-run`, a full run (its estimate + speed question, then **checkpoint 3** fresh local DB and profile checkpoints, happen inside); engine on: it starts with `plan` and ends with `record-run` |
| `verifier` | the run stopped before its verifier: test-run steps 7–8 on `facts.run.path` |
| `reconcile-run` | engine: a recorded run's results or evidence changed — inspect `facts.engine.run_sync`, repair or collect/verify again and `record-run` that folder; a lost or unrepairable superseded folder → `retire-run` with actor/reason (its cases wait for a new selection; an observed NG stays NG) |
| `review-results` | engine: NG / Pending / Not test / Flaky after verification — triage (`resolve-issues`), manual evidence (`manual`, only for cases without an automated NG) or a retest plan (test-run); `why` names what is open |
| `resolve-issues` | engine: impact → triage → proposal/review → patch artifact/review → retest; an issue closes only on results from a selection planned after its triage (`plan` adds every open issue's scope); all primary cases obsolete → `retire-issue`; environment/manual/spec issues with partly obsolete scope bind the surviving cases through an approved proposal with `retired_cases` (no patch); triage/proposal/manual JSON carry only their documented keys |
| `review-retired-scope` | engine: no active cases remain — `approve no-cases` with exact baseline and scope evidence (local-workflow.md); completion never claims tests passed |
| `budget-exhausted` | engine: report incomplete coverage; request a changed budget or scope decision before a new plan |
| `preview-review` | **checkpoint 5** — the preview at `facts.status.preview` dies with the session: serve it again if the URL does not answer (test-run step 8), then ask the one question there |
| `close` | engine: every case verified — obtain review and `close --actor <human>`; local completion (HTML, summary, Excel results) does not depend on publication |
| `report-deploy` | `dev2-workflow:report-deploy` (its publish question unless the dev already said "publish" in this conversation); engine on: only after `close` — report-deploy and `status.py run … deployed` enforce it |
| `done` | report the URL (code mode has ended: the next cycle takes `--code` again). Offer what comes next: `facts.run.pass_ids` → a re-run pass for those fix-plan rows (test-run "Re-run pass"); the devs fixed the app → a new full run in the next result round; a new spec version → spec-diff |
| `engine-error` | `task.json` cannot be read (`facts.engine.error`): show it and stop; never route from `status.json` alone while the engine is on |

At every stop: print the **Outputs** block of everything produced so far (conventions), make sure the step recorded its
state (`status.py set`; engine on: also show goal, baseline revision, next action and unresolved or deferred work), and
tell the dev exactly what you are waiting for and how to resume: `/clear`, then `/dev2-workflow:qa-flow <feature>` — the
router rebuilds the state from files, so a clean context loses nothing and the next steps stop carrying this one's spec
dumps, cases and tool output. Never skip a
checkpoint on your own, and never publish (deploy) without the dev's explicit OK in this conversation. Never change
expected behavior merely to pass a test. Engine on: retain every question id (withdraw/reopen only through
`retire-question` / `reinstate-question` with actor, reason and current revision); after a baseline change, refresh
proposal and patch reviews before retest; retest includes mapped downstream and smoke cases, not only an issue's primary
cases. Do not install, log in or start services to unblock this flow.
