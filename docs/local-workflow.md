# Local workflow contracts (milestones 1–4)

The local engine tracks a task's current inputs, reviews, evidence and completion. It does **not** dispatch skills, install packages, log in, start applications, restore databases, apply patches or publish reports. Modes record the user's intended environment; they do not grant permission to execute anything.

Use an existing Python 3.10+ environment with `openpyxl` available. A missing dependency is a diagnostic, not an instruction to install automatically.

## Task contract


- The task engine is **opt-in** per project (`engine: true` in the config, `setup --engine`); without it a feature runs
  on `status.json` alone. With it, `init --goal <analyze|cases|verify|change>` defaults to mode `managed-local` (the
  runtime setup prepared); `--mode documents-only` is the no-app option. A missing runtime capability blocks that action
  only, not analysis/case generation. Do not auto-install missing packages; report the requirement.
- `TASK` is an **explicit absolute task workspace** (normally `WS/qa/<feature>`). Every engine command uses
  `uv run PLUGIN/scripts/workflow_cli.py --workspace TASK <command>`. No implicit cwd/global project selection.
- `init <feature> --goal <goal> --mode <mode>` creates a task; `resume` returns `next_action`, baseline revision,
  outputs, unresolved questions and case/context revisions. Show this compact decision summary at each stop.
- `task.json`, content-addressed `snapshots/` and finalized `artifacts/<baseline_revision>/` are authoritative.
  Legacy `status.json` may be a display/export only: never use it to authorize a run or carry approval forward.
- Ingest new spec, late/partial answers and edited cases **at any state**, before routing. Partial answers stay unresolved;
  a task that has never had questions can proceed without that checkpoint. Retain every existing question ID; use
  `retire-question` with an exact baseline, actor and reason to withdraw/supersede, and `reinstate-question` to reopen.
  A recorded run directory that was lost or cannot be repaired is withdrawn with `retire-run` (actor, reason): its
  cases wait for a new selection and never count as OK again. Assumption flags still need approval.
  Ingest changes invalidates readiness; use `resume` afterwards. Each new input revision requires current case edits or
  a new keep decision, even when an intermediate spec was never finalized.
- After **every** cases mutation, including audit fixes and assumption changes: ingest cases and questions as needed,
  ingest coverage as `{"text":"…n/a reasons…"}`, then `finalize`. It validates IDs/links/coverage and regenerates trace
  and Excel in a revision-specific artifact folder. Do not hand-edit that output or update only Excel.
- Spec input identifies the selected version and lists copied source/dump/image files in `sources` as TASK-relative
  paths. Ingest pins each file's content hash; those files must be inside TASK. Audit resolves the current `inputs.spec`
  snapshot, never a hardcoded dump or whichever filename sorts last. Source drift requires re-ingestion before approval,
  finalize, run acceptance or closure. Normalized items remain hashed even if `sources` is omitted; do not describe that
  weaker input as byte-verified against an original file. Unresolved formulas/missing visuals remain explicit limitations.
- Approval: `approve <analysis|audit|assumptions> --actor <human> --revision <baseline_revision>`; audit additionally
  requires `--evidence <audit.json>`. Approval is for the displayed revision only. A changed baseline needs a new decision.
  Audit JSON has `schema_version:1`, `baseline_revision`, `source_spec_revision`, an independent `author`, and
  `findings:[{"disposition":"resolved|accepted","reason":"…"}]`. Keep detailed Markdown alongside it if useful.
- Before any authorized runner: `plan --scope <affected|changed|full> [--budget-seconds N]`; use its selected IDs and
  `selection_id`, `baseline_revision`, case revisions exactly. Unknown impact expands regression; no silent omissions.
- After collection and independent v2 verdicts, `record-run <run_dir>` validates provenance/evidence. Budget exhaustion
  is incomplete. `close --actor <human>` is a **local** gate; exports/results do not depend on publication. See
  "Issue and change lifecycle" below for impact, triage, proposal/review, retest and manual evidence intake.
  Verdict/metadata-only updates preserve execution order. Changed local execution/evidence yields `reconcile_run`;
  inspect/repair and record again before proceeding. Never use manual OK to conceal an unreconciled run.
- Impact uses an explicitly supplied module/dependency map with local evidence; it is not an automatic scan of source
  repositories. Unknown mappings remain visible and expand the selection rather than implying complete impact coverage.
  Patch review binds a retest of primary, downstream and smoke cases; old downstream OK cannot close an issue.
  A changed baseline needs new proposal/patch reviews and retest. Removed primary cases use explicit `retire-issue`;
  obsolete smoke selection uses `configure-selection`. Both record actor/reason/revision; neither silently drops work.
  With every case obsolete, `review_retired_scope` requires `approve no-cases` and exact-baseline scope evidence before
  closure. Delivery explicitly states no applicable cases and no test execution claim; it is not a successful test run.
- Workbook revision/history metadata lives in a sidecar `<workbook>.dev2-meta.json` next to the workbook in WS, never
  inside a file a client receives (a workbook from an earlier build that carries a hidden `_dev2_meta` sheet is read
  once and the sheet dropped on the next save). Stale results retain human cells and
  comments; raw workbook COUNTIF totals are not proof of current passes. Changed Q&A content keeps answers visible as
  `Needs reconfirmation`; `reconfirmed_revision` must match before an old answer can close the new question.
  Q&A hashes use canonical multilingual fields, not Excel display text. Preserve non-column fields (`items`,
  `resolution`, `retirement`) by merging reader output into the original JSON by ID.

## Workspace and entry point

Use one task directory per feature: `WS/qa/<feature>`. Copy the task's input documents and evidence into that directory. The CLI never searches other project repositories.

```sh
uv run scripts/workflow_cli.py --workspace /absolute/mock-task init mock --goal cases
uv run scripts/workflow_cli.py --workspace /absolute/mock-task resume
```

`init` defaults to `--mode managed-local --goal cases`. Engine tracking is opt-in per project (`engine: true` in `dev2-workflow.config.json`, `setup --engine`); `status.py next` is still the single router and translates `resume` into the flow's steps.

|Option|Meaning|
|-|-|
|`--mode documents-only`|Spec, questions, test cases, audit and local exports; no application setup|
|`--mode attach-existing-local`|Record intent to use a separately prepared local environment|
|`--mode managed-local`|Record intent to use explicitly configured local lifecycle commands; this engine does not execute them|
|`--goal analyze`|Close an explicitly reviewed normalized spec/analysis baseline; no test execution claim|
|`--goal cases`|Close finalized, independently audited cases; no test execution claim|
|`--goal verify`|Require current verified results for all active cases|
|`--goal change`|Verify results and close all triaged issues through the change/review/retest loop|

`ingest <kind> <file> --finalize` finalizes in the same step when the input changed, so a case edit is one command. Optional `--config config.json` accepts `smoke_cases`, `runner`, `testcase_template` and `testcase_layout`. Custom template/layout paths must be task-relative files, prepared before initialization. Their bytes are pinned. Editing them later blocks the task; restore them or initialize a new task. `runner` is metadata, not executable code. Cross-task configuration migration is deferred. Smoke selection alone can change through `configure-selection selection.json --actor qa --reason "Replace retired smoke" --revision BASELINE`, with input `{"smoke_cases":["TC-mock-0002"]}`. IDs must be active and unique. The engine records before/after and invalidates finalization, approvals and result contexts; finalize, audit and verify again. An obsolete configured smoke case yields `reconfigure_selection` on resume.

Authoritative files:

- `task.json`: versioned state, input pointers, approvals, plans, runs, issues and ordered event history.
- `snapshots/<sha256>.json`: immutable normalized inputs and recorded result snapshots.
- `artifacts/<baseline>/`: finalized `cases.json`, `trace.json`, `coverage.md`, `coverage.txt`, `questions.json`, `QA.xlsx`, `Testcase.xlsx`, `cases.gen.ts`, and the workbooks' `*.xlsx.dev2-meta.json` sidecars (revision/history metadata never travels inside a workbook a client receives).
- `completion/<revision>/`: local HTML summary, current input JSON, Excel exports, current results and provenance. Nothing is published.

Input and export hashes are checked before reuse. Mutations use an exclusive `workflow.lock` and atomic state replacement. Finalize/close stage a new directory before publishing its pointer. Failed exports can leave a `.finalize-*`/`.close-*` draft for diagnosis; the prior task pointer remains intact. A lock left after a killed process requires human inspection of its PID before removal; the engine never guesses that another writer is dead.

## Inputs and revision rules

`ingest <spec|questions|cases|coverage> input.json` validates and snapshots the complete supplied input. It replaces that input set; it does not append implicitly. Re-ingesting identical normalized content is a no-op, and so is the same content with its rows in another order: inputs are compared by canonical (id-sorted) content and the stored snapshot is kept, so sorting a workbook or a spec dump is display, not a baseline change.

Minimal spec input:

```json
{
  "sources": ["spec/mock-spec.md"],
  "items": [{"id": "S-01-01", "text": "The mock record is saved"}]
}
```

`sources` is optional for synthetic/normalized-only input. When supplied, each file must be inside the task; ingest records `{path, revision}` with a SHA-256 of its bytes. Drift blocks approval, finalize, run recording and closure, with `ingest_changed_spec_sources` as the next action. Re-ingest a newly normalized spec after reviewing the changed source. A source-byte change conservatively invalidates all case contexts, even if item text was kept. Without `sources`, only the normalized JSON is fingerprinted; do not claim the original workbook/PDF was verified.

Other spec fields (source references, interpretation, extraction warnings, etc.) are preserved. An auditor must inspect the original sources and unresolved image/formula/extraction warnings; the engine does not interpret documents or decide whether an AI's analysis is correct. Spreadsheet extraction marks formulas without cached values as unresolved, rather than silently treating them as empty cells.

Minimal cases input:

```json
{"cases": [{
  "id": "TC-mock-0001", "small": "Save", "kind": "happy", "type": "api",
  "steps": "Submit a synthetic record", "expected": ["Saved"], "trace": "S-01-01"
}]}
```

Active cases require unique IDs, nonempty atomic Expected strings, valid spec references and `kind` = `happy|edge|boundary|negative`. `cases.gen.ts` additionally requires one `TC-<feature>-<nnnn>` prefix. Retain removed cases explicitly with `obsolete: true`; do not recycle their IDs. `tc_xlsx import` keeps the ids in the working copy and seeds its revision sidecar (`<workbook>.dev2-meta.json`): later imports read the working copy; importing the team's id-less original over a working copy that has ids is refused unless `--renumber` deliberately starts a new sequence. A row deleted outright keeps its id as an obsolete case, a row whose Expected is entirely struck is imported obsolete, and `write`/`results` preserve the team's struck runs. The `OBSOLETE` prefix in the trace column is a flag, never part of the trace, so round trips do not change case revisions. Reviving an obsolete case registers it as an impacted case: finalize requires a reviewed keep decision, or a rewritten case, because its wording was authored against an older baseline. `type` is descriptive and does not select or execute a runner. API/batch/manual observations can use the same result and evidence contracts.

Case revision covers the test's semantic fields. Case context also includes referenced spec items, related Q&A, pinned source revisions, configuration and approved patches. Thus a spec/Q&A change can invalidate a result even when the case's wording stays unchanged.

Questions input:

```json
{"questions": [{
  "id": "Q-001", "question": "Are duplicates allowed?", "items": ["S-01-01"],
  "status": "Partial", "answer": "Only some types", "resolution": "partial"
}]}
```

Use unique `Q-nnn` IDs (`no` is accepted on import). A fully resolved answer needs status `Answered|Closed`, an answer and `resolution: confirms|contradicts`. A partial answer stays `Partial`. An edited question cannot reuse its old closed answer unless `reconfirmed_revision` matches the new question revision. Excel exports preserve client answers and mark changed questions `Needs reconfirmation`; old immutable snapshots retain prior answers. A JSON answer that differs from a non-empty workbook answer cell is a conflict: the writer refuses it unless the question carries `answer_update` with `actor`, `reason` and `replaces` quoting exactly the workbook answer being overridden (for example an answer copied from the client's own workbook); the replacement is recorded in the sidecar's history and binds to the current question revision. The update is one-shot: once applied it repeats as a no-op, and a newer client answer in the cell makes the same update a conflict again. A cleared answer cell and an edited question cell are likewise refused by the writer until the workbook has been read and merged. Workbook columns are resolved by header text, so a client may insert columns; a missing header column is refused. The status a client leaves untouched (the writer's own `Open`) may be advanced by the writer; a status the client typed is theirs.

Every previously ingested question ID must remain in subsequent inputs, including resolved questions. To withdraw one, use `retire-question Q-001 --actor pm --reason "Requirement removed" --revision BASELINE`; add `--superseded-by Q-002` for an existing active successor. These explicit decisions set `Withdrawn|Superseded` while retaining the question, answer and retirement record. Dropping a row or merely selecting a retired status in Excel cannot bypass the decision. The reverse direction is guarded too: a retired question returns only through `reinstate-question Q-001 --actor pm --reason "Back in scope" --revision BASELINE`, which records the reinstatement and keeps the previous retirement; an import that merely shows an active status for a retired question is rejected. Existing case assumption flags still require approval or an explicit case update that removes their basis.

Q&A revision identity uses the complete multilingual question map, independent of which languages Excel displays. The sidecar retains that canonical map; reading an unchanged displayed cell restores it. A changed displayed cell or any changed translation requires reconfirmation. Older multilingual workbooks without canonical metadata need one explicit reconfirmation. Merge the Excel reader's fields into the original question by ID, preserving `items`, `resolution` and `retirement`, which are not workbook columns. The engine ignores `artifact_metadata`, the `no` alias and empty workbook columns on ingest, and result contexts hash only question semantics (canonical text, answer, status, resolution, items, retirement/reinstatement decisions), so re-exporting the same Q&A in other display languages or editing author/priority never invalidates verified results.

Unresolved questions linked by either `Q-nnn` or `items` require affected cases to declare `assumption: true`. The task then requires an explicit approval of assumptions for the exact baseline. Late answers invalidate affected contexts and prior approvals. Contradictions require reconciliation; they never silently rewrite Expected.

Coverage input is `{"text":"..."}`. The existing coverage gate requires every spec item to cover each case kind (and boundary trios), or an explicit `n/a` reason, for example:

```text
- S-01-01 boundary: n/a — no numeric boundary in this requirement
```

After any case mutation, call `finalize`; it regenerates trace, coverage, Excel and generated case definitions as one artifact set. A failure publishes no new pointer. An impacted case with unchanged semantics requires a reviewed keep decision:

```json
{"decisions": [{"id": "TC-mock-0001", "input_revision": "<changes entry revision>",
  "action": "keep", "reason": "Reviewed the new wording; this Expected remains valid"}]}
```

```sh
uv run scripts/workflow_cli.py --workspace /absolute/mock-task reconcile decisions.json --actor qa-reviewer
uv run scripts/workflow_cli.py --workspace /absolute/mock-task finalize
```

Changed/obsolete cases reconcile during finalize. Every new spec or question revision resets affected cases' pending decisions: a case updated for B does not count as reconciled for C, even if B was never finalized. Update the case after the latest input, or submit a fresh keep decision for that input and current case revision. Legacy pending changes without this binding also need an explicit decision. An active case pointing at a removed spec item is rejected. `resume` supplies the current baseline, pending reconciliation, per-case status and exact next action.

## Reviews and test selection

Approvals always name the exact baseline displayed by `resume`:

```sh
uv run scripts/workflow_cli.py --workspace /absolute/mock-task approve audit --actor qa-reviewer --revision BASELINE --evidence /absolute/mock-task/audit.json
```

Audit evidence must be current structured JSON:

```json
{"schema_version": 1, "baseline_revision": "BASELINE", "source_spec_revision": "SPEC_INPUT_REVISION",
 "author": "independent-auditor", "findings": [{"disposition": "resolved", "reason": "Corrected the missing negative case"}]}
```

The author must differ from the approver. Findings must be `resolved|accepted` with a reason; an empty list means the audit found no issues. Keep unresolved findings in `audit.md` until resolved or explicitly accepted. An audit file is a review record, not evidence of code execution. Identity fields are local user assertions, not organizational authentication.

```sh
uv run scripts/workflow_cli.py --workspace /absolute/mock-task plan --scope affected --budget-seconds 120
```

- `full`: all active cases.
- `affected`: missing, stale, failed, flaky or unverified cases, plus smoke and mapped impact.
- `changed`: case revisions changed since prior runs or lacking a currently verified OK, plus smoke and mapped impact.

The plan returns `selection_id`, `baseline_revision`, selected/deferred IDs, case/context revisions and budget. Unknown impact or changed impact evidence expands selection to all active cases. Narrow runs do not waive other active cases at final closure.

The engine does not launch a runner. A separately authorized runner supplies an existing local run directory with selected `cases.json`, Playwright-shaped `pw-report.json`, and metadata containing `selection_id`, `baseline_revision`, and `elapsed_seconds` for budgeted runs. Synthetic fixtures use the same shape without launching Playwright. Only one configured Playwright project per run is supported. Each plan is a single execution slot: one run directory per `selection_id`, never reused. `collect` pins `selection_id` and `baseline_revision` at the first collection of a directory; only bookkeeping (`round`, `elapsed_seconds`) may change afterwards.

`run_results.collect` creates schema-2 results with `run_id`, `run_revision`, per-case `case_revision`, `result_revision`, `case_snapshot`, execution status and hashed evidence. A successful execution remains **Pending** until verification. `run_results.verdicts` accepts this exact revision packet:

```json
{"schema_version": 2, "run_id": "RUN_ID", "run_revision": "RUN_REVISION", "cases": [{
 "id": "TC-mock-0001", "case_revision": "CASE_REVISION", "result_revision": "RESULT_REVISION",
 "verdict": "confirmed", "reason": "Every Expected and the attached observation were inspected"
}]}
```

The verifier must inspect evidence; never produce this packet from execution status alone. Missing Expected, failed assertions and unavailable evidence cannot become verified OK. Unconfirmed verdicts remain Pending. Stale packets, changed evidence, duplicate IDs and multiple projects fail closed. Unknown/obsolete report entries are quarantined; `record-run` refuses them until resolved. A schema-1 packet from the pre-engine flow (`{"cases":[{"id","verdict","reason"}]}`, no revisions) still applies: it verifies the revision current at apply time and is marked `unbound` in the results and the report, which keeps today's runs reviewable; `record-run` refuses unbound verifications, so an engine-tracked run needs a schema-2 packet.

```sh
uv run scripts/workflow_cli.py --workspace /absolute/mock-task record-run /absolute/mock-task/runs/mock-run
```

The run must match its current selection and baseline exactly. Budget overflow is `budget_exhausted_incomplete`. Unexecuted cases remain incomplete. A newer failing run takes precedence over an earlier manual confirmation. Evidence tampering invalidates prior results on resume.

Execution order is distinct from verifier/bookkeeping updates. Late verdicts or changes to round/elapsed metadata update that execution in place; they cannot promote an older run above a newer NG. Execution order follows plan order: a run recorded for the first time after a newer selection's run takes its plan position and never becomes the newest execution, and a recorded directory cannot be rebound to another selection or baseline. A recorded directory that shows a different execution after a newer selection ran is refused; restore its recorded results or run again in a new directory. The engine cannot timestamp executions: a report file copied into a fresh directory and collected for a new selection is indistinguishable from a fresh run, so runner output must come from the run the plan requested. Execution identity binds each case's attempts, history and evidence plus quarantined entries. Resume compares recorded snapshots with current local results/evidence, including superseded directories: an unrecorded execution update cannot inherit old OK. `reconcile_run` includes `run_sync` paths/reasons. Inspect the changed execution, collect/verify as needed and `record-run` that directory again; repair invalid evidence first. A recorded directory that was lost or cannot be repaired is retired explicitly with `retire-run <run id or dir> --actor qa --reason "…"`: its cases become Pending for a new selection (an observed NG or Flaky stays visible as such, so a manual check cannot replace it), it never yields a verified result again, and its directory cannot be recorded again. A malformed `results.json` is reported as `reconcile_run`, not a crash. A missing snapshot file of an unchanged recorded run is restored by `record-run`. Manual confirmation cannot override unreconciled results. A changed artifact from an older baseline instead invalidates cases still relying on it and requests a new current plan/run; it cannot be recorded against the stale selection, nor keep blocking after current verification supersedes it.

## Issue and change lifecycle

These commands record proposals and reviews; they do not modify application code.

1. `triage issue.json`: `id`, `category`, `owner`, `reason`, active `cases`, local `evidence` paths — and nothing else: engine-owned keys (`status`, `retest`, reviews, revisions) in client JSON are refused, for `propose` and `manual` too. Categories: `product_defect`, `test_defect`, `spec_ambiguity`, `environment_blocked`, `manual`.
2. `impact map.json --changed module-id`: map `modules` with `id`, `depends_on`, `requirements` and local `evidence` paths. Reports direct modules, possible downstream consumers, affected cases and unknowns. This is an evidence-backed supplied map, **not an automatic repository dependency scan**.
3. `propose ISSUE proposal.json`: `author`, `summary`, `changes`, `acceptance`, exact `baseline_revision`; product defects also need a current `impact_id`.
4. `review ISSUE proposal review.json`: exact proposal `revision`, independent `actor`, `decision: approved|rejected`, `reason`, local review `evidence` path.
5. `attach-patch ISSUE /absolute/mock-task/fix.diff --actor developer`: fingerprints an existing local patch; never applies it.
6. `review ISSUE patch review.json`: same review schema, exact patch revision, independent reviewer.
7. Plan, collect/verify and record a fresh mock retest. The proposal binds primary cases, mapped downstream cases and configured smoke cases (all active cases when impact is unknown). Patch approval changes every case context in this full scope. Earlier OK or manual confirmation of only the primary case cannot close the issue.
8. `close-issue ISSUE --actor qa --reason "Verified current retest"`; then `close --actor qa` once all task gates pass. Closure requires every scope case's current OK to come from a selection planned after the triage (or a manual confirmation recorded after it); an OK that predates the triage proves nothing about the fix. `plan` adds every open issue's retest scope to its selection. Repeating an identical closure is a no-op. An issue recorded by an earlier build is migrated on the next mutation: the next selection planned counts as its post-triage selection. Re-sorted rows in a workbook or spec dump are not a change: ingest compares inputs by canonical (id-sorted) content and keeps the stored snapshot, so the baseline stays.

Spec ambiguities must be answered; environment blocks require verified recovery. Product/test defects require independently reviewed patches and current verified affected cases. Closed issues are checked again for evidence drift and newer failures. A changed proof or patch returns the task to `resolve_issues`. A changed baseline requires a new proposal and both independent reviews, then a new retest; the earlier proposal/reviews stay in issue history.

If a reviewed spec removes every primary case of an issue, use `retire-issue ISSUE --actor qa --reason "Requirement removed" --revision BASELINE` after finalization and audit. All primary cases must be explicitly obsolete; active issues cannot be retired to skip retest. Existing proofs must remain intact, and surviving active impacted cases still need current OK. Retirement retains the issue and binds the decision to this baseline/case set; later baseline changes or case revival require review again.

If only some primary cases are obsolete, keep the issue active and submit a new proposal with `retired_cases` listing those IDs in sorted order and a nonempty `retirement_reason`. For product/test defects, independent proposal and patch review then bind the remaining active primary cases plus current impact/smoke scope; for environment, manual and spec issues the approved proposal review alone binds that scope (`retest.scope_only`), so no placeholder patch is needed; a later rejected review withdraws that binding, and closure checks the binding against the current baseline and approval. Changed review evidence reopens a closed issue of any category. The original issue case list remains intact.

If the task has no active cases left, it reaches `review_retired_scope` after finalization, audit, obsolete smoke cleanup and issue retirement. Record `approve no-cases --actor pm --revision BASELINE --evidence scope.json`, where the task-local JSON contains `baseline_revision`, a nonempty `reason` and every obsolete ID in sorted `retired_cases`. Then close locally. JSON/HTML explicitly say there are no applicable cases and make no test execution claim. This approval cannot skip any active case; an empty task that never had cases still needs case generation.

Manual verification uses `manual input.json`: case `id`, exact `case_revision`, `context_revision`, `actor`, `verdict: confirmed`, and `expectations` with every exact Expected `text`, confirmed verdict and nonempty local `evidence` paths. It cannot override a current automated NG. Completion shows Manual origin and writes the verifier's identity to Excel.

## Local delivery and limits

`close --actor qa [--round N]` produces the local artifact bundle and reports `done_local`. Excel uses the current runs' `round` metadata, or the first configured round if absent; mixed rounds require an explicit `--round`. A human can choose a different export round without overwriting the previous delivery. Closing twice without a change is a no-op. Any new approval, issue closure or finalize invalidates the delivery, because `summary.json` embeds the decisions, artifact and history current at closure; `close` then produces a new directory and keeps the old one. Deleted/modified delivery files invalidate completion and can be regenerated into a new directory. Existing human-entered Excel cells are preserved; skipped writes are visible in `summary.json`/HTML. Original workbook summary formulas may still count preserved historical human cells; use the current result JSON/report for the authoritative current outcome.

Milestones 1–4 cover these deterministic contracts and synthetic journeys. They do not provide legacy `status.json` migration, a complete runner adapter matrix, an authenticated company approval service, automatic source analysis, a real-project pilot, browser-rendered UX validation, or publishing/deployment changes. Legacy state remains intact; initialize a separate local task and explicitly import reviewed inputs. Unsupported schema versions and unbound legacy verdicts are rejected instead of guessed.

Local validation (no skill dispatch):

```sh
python3 -B tests/test_result_integrity.py
python3 -B tests/test_artifact_integrity.py
python3 -B tests/test_workflow.py
python3 -B tests/test_task_lifecycle.py
python3 -B tests/test_resume_results.py
python3 -B tests/test_reaudit_workflow.py
python3 -B tests/test_question_revision.py
```

The workflow/lifecycle tests synthesize documents, JSON reports, evidence and patches inside temporary directories. They exercise document-only closure, API/batch-shaped reports, partial/late Q&A, revision drift, independent review, retest, budget failure, interruption, manual results and delivery integrity. They do not demonstrate a live application test pass.
