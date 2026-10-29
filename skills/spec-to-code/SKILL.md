---
name: spec-to-code
description: Implement a spec change in the app code on the current branch - diff the spec (or reuse dev2's spec-diff), plan, implement, independent spec review, verify with unit tests and the affected dev2 test cases, hand off uncommitted changes with a PR description.
disable-model-invocation: true
argument-hint: [old-spec] [new-spec] <ticket-id> [module] [--qa [old-qa] new-qa] [--plan]
---

# spec-to-code

Read `PLUGIN/docs/conventions.md` (skip if already in context this session) first (PLUGIN = two directories above this skill's base directory). This is the one
dev2-workflow skill that changes application code, so the dev's code-change rules (tests, lint, build, review) apply in
full — except a rule that commits, pushes or opens a PR by itself: that waits for the dev's explicit ask (conventions
"Never commit without the dev's permission"). The dev commits, pushes and opens the PR: the run ends with uncommitted
changes and a PR description.

Inputs from `$ARGUMENTS`, recognised by shape: spec workbooks (`.xlsx`, older first; only the new one when there is no
old version), the ticket id, optionally a module hint, and optionally client QA workbooks after `--qa` (older first).
Ask for the ticket if it is missing, and for the new spec unless a QA workbook or answered Q&A is given.

**Workspace (optional).** Resolve WS (conventions) for the main checkout,
`dirname $(git rev-parse --path-format=absolute --git-common-dir)`, so worktrees resolve too. With a WS, pick the feature
whose `qa/<feature>/spec/` holds an earlier version of this spec (ask when several match): the steps below then use its
spec items (`S-` ids), test cases and Q&A. Without one, the run is code-only: no `S-` ids and no acceptance run, which the
hand-off says.

**Inside qa-flow** (`--code`): the inputs come from the feature instead of `$ARGUMENTS` — the spec workbooks in
`qa/<feature>/spec/` (the version spec-diff processed, `status.json` `version`, and the one before it; on a first version
only that spec), the ticket and module hint from `status.json` (`code`, `code_module`), and the feature's
`qa-answers-*.md`. Engine task (`TASK/task.json`): the cases are approved only when `resume` has passed
`independent_audit_and_approval` (next action `plan_run` or later) — check that first; `status.py` only mirrors the
pointer. Start with `uv run PLUGIN/scripts/status.py set qa/<feature> spec-to-code "in progress"`; the hand-off
(step 6) ends with `… spec-to-code commit`. Resuming an unfinished run: keep the working-tree changes, make the plan
again (`<WS>/qa/<feature>/code-plan-<date>.md` if it exists), and count a change already in the tree as implemented once
you have checked it against the plan. Step 5's subset
run is the code's own check; qa-flow's full run for the report follows the commit.

## 1. Plan

**Plan mode is optional.** Default: write the plan below to `<WS>/qa/<feature>/code-plan-<date>.md` (no WS → show it in
the reply) and go on to step 2 without waiting for an approval. With `--plan`, or when the dev asks for a plan to approve,
make it in plan mode and present it with ExitPlanMode; step 2 starts only after the dev approves.
**Questions always stop the run** (either mode): any spec ambiguity, `pending` / `conflict` QA item, ASK finding or other
open point → ask the dev (AskUserQuestion, a few at a time, each with the options you see) before touching the code it
affects, and record the answers in the plan file. Never implement a guess.

### The diff
- **WS with `qa/<feature>/spec-diff-<ver>.md` for this version** → use it: `spec/diff-<ver>.json` is the full change
  list, the md gives each change's spec item, meaning, pictures already read, and affected cases.
- **WS, first version of the feature** (no earlier spec; spec-analyze wrote `analysis.md` from this one) → every spec
  item in `trace.json` is a change: plan each from its sheet dump (`spec/dump/`) and `analysis.md`, and check what the
  code already does.
- **WS, no spec-diff for this version** → run `/dev2-workflow:spec-diff` first, so code and tests share one diff (`S-`
  ids, analysis and trace updates, new questions), then use it as above. If the dev declines, use the engine as below
  with `--json <temp dir>/diff.json --trace qa/<feature>/trace.json`, so changes still carry `S-` ids.
- **No WS** → `uv run PLUGIN/scripts/spec_diff.py OLD.xlsx NEW.xlsx --pictures` (`--sheets` for one sheet pair). It only
  reads the workbooks; `--pictures` writes changed pictures to a fresh temp directory. With only the new workbook it
  lists struck text: then also read the whole feature block around each announced change and the sheets that reference
  it, and mark the plan lower confidence.
Add `--hints <config.spec_hints joined by ,>` when the WS config sets them; `qa/profile.md` "Spec reading" says what the
marks mean (e.g. grey = not required → no code). Run the engine before switching to plan mode, or inside it: it writes
only to temp directories, never the repo.
Open each extracted picture with Read (old and new side by side when replaced) and describe the change in the plan. A crop
that only got wider or narrower does not prove a change, so say when you can't tell; formats Read can't show (emf) go in
the plan for the dev to check.

### QA answers
- WS with `qa/<feature>/qa-answers-*.md`: the answers are already classified (conventions): `decided` → a planned change
  citing its Q id; `pending` → an open question; `dropped` → a no-change entry; `conflict` → listed for the dev to settle
  at approval, quoting both.
- Client QA workbooks (their own layout and codes, e.g. `Q14`, `P0-1`) span many tickets, so scope them first: two versions
  → diff them with the engine, the changed rows are in scope; one version → `spec_diff.py --dump QA.xlsx` and ask which
  items are in scope unless the arguments name them. Read them for meaning and give each item the same classes.
Check the code for each item; list any item the code already satisfies as already done.

### The plan
Each change names its spec location (sheet!cell and `S-` id) or QA code and the code it affects; changes with no code
impact are marked as such. Name the modules whose tests cover the affected code (the module hint is a start, not the
limit) and, with a WS, the affected test cases for step 5. Step 5 boots the checkouts in `config.start_apps`: when this
branch is checked out elsewhere (a worktree, another clone), say in the plan that step 5 can't run here. Spec ambiguities
go at the end as questions — ask them now (see above).
Done when every record of the diff and every QA item in scope is accounted for in the plan, every question is answered,
and — in plan mode only — the dev approves it.

## 2. Implement
Before the first edit, run the planned modules' tests once and note the failures that already exist; they stay out of
scope unless the plan covers them. Work through the planned changes in order and run the planned modules' tests after
each. Implement the spec literally (formulas, validation, messages), even where it looks wrong, and report a suspected
spec defect instead of improving on it. A change that turns out ambiguous partway, or anything the plan did not foresee
(another module, a migration, a changed public API) → stop and ask, then add the answer to the plan.
Optional, when the dev asks: run step 5 once before the first edit, so the changed behaviour shows NG first.
Done when every planned change is implemented and the planned modules' tests pass, apart from the noted failures.

## 3. Spec review (separate agent — mandatory, conventions)
Dispatch the **code-spec-reviewer** agent (this plugin's `agents/code-spec-reviewer.md`, fresh context) with paths only:
the spec dumps of the affected sheets (`spec/dump-<ver>/` when spec-diff wrote one for this version, `spec/dump/` on a
first version, else a dump of the new
workbook written with `spec_xlsx.py` to a temp directory), the diff command (`git diff $(git merge-base <base> HEAD)` plus
untracked files), `qa/profile.md`, the answers in scope (`qa-answers-*.md`, plus a temp file listing the in-scope client
QA items with their answers and classes when `--qa` was given), and the output path (`qa/<feature>/code-review-<date>.md`,
or a temp file without a WS). Not the plan, not your summary of the change.
Check each finding against the spec line it quotes and the code, then classify it:
- **FIX**: consistent with the spec, or the spec is silent and the fix keeps current behaviour.
- **SKIP**: conflicts with the spec, or touches old code this change does not require changing.
- **ASK**: looks right but the spec mandates otherwise, or the fix would remove existing behaviour. Leave the code as is.
Apply the FIX items and re-run the planned modules' tests. When the dev also uses a general code review (a review skill or
command), run it now and triage its findings the same way.
Done when every finding has a class and a citation: sheet/cell with `S-` id, a QA id, or a code reason.

## 4. Verify
Run the repo's build script and the planned modules' tests once more.
Done when both pass, apart from the noted failures.

## 5. Acceptance (WS only)
Affected cases = the plan's `S-` ids → their `tc` in `trace.json`, plus the applied stamp of this version's spec-diff or
Q&A answers (conventions). Run them only when they were updated for this version (applied stamp present; on a first
version, generated from this spec) and audited
since: legacy feature — `uv run PLUGIN/scripts/status.py next qa/<feature>` lists nothing in `facts.unapplied` or
`facts.audit.partial`, and the status is the audit approved or a later step (`test-run`, `done`); engine task —
`uv run PLUGIN/scripts/workflow_cli.py --workspace TASK resume` returns `plan_run` or later and no `changes` are pending
(`status.py next` is not the gate there). An imported set (testcase-gen "Existing test cases") has no stamp: take the cases whose `trace` names the plan's
`S-` ids, or the ones the dev picks, with the dev's OK. Otherwise list them as not run and suggest
`/dev2-workflow:qa-flow <feature>`. The code side never edits test cases.
Run `/dev2-workflow:test-run` as a **subset run** with those ids. Its checkpoints still apply: fresh DB, profile
checkpoints, independent verifier, local report preview.
test-run is one pass and writes `fix-plan.md`. An `app / spec mismatch` row on changed behaviour is this change's bug: fix
the code, go back to step 4, then run the subset again as a new subset run (test-run offers to reuse the dump). `test
script`, `evidence gap` and `environment` rows belong to the test side's next re-run pass; a case that is itself wrong is
reported (cases change only through testcase-gen and the audit).
Done when every affected case is OK, or NG / Pending / Not test with a reason for the hand-off.

## 6. Hand off
Leave every change uncommitted, including the `tests/e2e-playwright/` specs test-run generated. Propose a commit message in
the repo's style (`git log --oneline -10`; e.g. `#<ticket>: <summary>` when commits carry ticket ids).
Draft the PR description from the repo's template (`.github/pull_request_template.md` or `.github/PULL_REQUEST_TEMPLATE/`),
keeping its sections in order (without one: Summary · Ticket · Changes · Review · Tests):
- what changed and why, citing the spec version and any QA workbook;
- one line per planned change with its spec location and `S-` id or QA code, then the SKIP / ASK findings with reasons;
- checklist items ticked only when this run verified them; items that don't apply unticked and marked "N/A";
- test evidence: build and unit test summary, acceptance counts per status and the local report path (a subset run stays
  local: report-deploy publishes and records full runs only).
Output the commit message, then the PR description as one markdown block, then: spec ambiguities resolved by assumption,
behavioural or security risks of the change, pre-existing test failures, and affected cases not run. Delete the picture
temp directories. End with the **Outputs** block (conventions).
