---
name: test-run
description: Run the approved test cases of a feature locally - fresh DB from a dump, the apps started, Playwright with screenshots/videos/DB checks as evidence, one pass, then an independent expectation-verifier, a local HTML report preview and the fix plan. Engine-tracked features plan the run first and record it afterwards. Use when the user asks to run the tests of a feature.
---

# test-run

Read `PLUGIN/docs/conventions.md` (skip if already in context this session) and the project profile `qa/profile.md` (and `PLUGIN/docs/local-workflow.md` for an
engine-tracked feature). Record `git status --short` of every repo in `config.repos` before starting; check it is
unchanged at the end (step 7). Keep previous runs and their evidence immutable.
Legacy feature (no `task.json`): needs `qa/<feature>/cases.json` (generated and approved after the audit, or imported
with the dev's OK); missing → `/dev2-workflow:testcase-gen` first; `RUN` = absolute path `qa/<feature>/run-<yyyymmdd-hhmm>`.
Engine-tracked feature (`qa/<feature>/task.json`, TASK = that folder): before any runner operation call `resume`, then
`uv run PLUGIN/scripts/workflow_cli.py --workspace TASK plan --scope <affected|changed|full> [--budget-seconds N]` —
it requires current finalized cases, an exact-revision audit approval and intact source evidence (a gate failing →
resolve that next action; `status.json` never stands in). Show selected/deferred ids and budget; use the plan's
`selection_id`, `baseline_revision` and case revisions; collect exactly the selected cases from the finalized
`cases.json`. `RUN` is a unique folder under `TASK/runs/`; one plan per run: never reuse a `selection_id` or a run
folder for another selection. A `documents-only` task has no runtime: sections 1–5 do not apply, a separately
prepared runner's output may still be collected.
Keep previous runs and their evidence immutable.
**Subset run** (optional input: case ids, e.g. the cases in an applied stamp, or those a code change affects): steps 4–7
cover only those cases, step 5 adds `-g "<id>|<id>…"`, collect gets `--only` (engine task: plan `affected`/`changed`
instead — the selection is the subset) and the flow state stays as it is (the feature's full run is still to come). The
run tests the checkouts named in `config.start_apps` — when the code to verify is in another checkout or worktree, say so
and stop.
**Re-run pass** (input: an existing full run, and case ids — default its fix-plan rows `test script` / `evidence gap` /
`environment`, listed by `status.py next` as `pass_ids`): the next pass of the same run, so its report stays one complete
run. Test-side fixes only: the app commits and dump must be the run's own (`meta.json`); the app changed or a newer dump
→ a new full run instead. `RUN` = that run, `<n>` = the next pass number (pass 1 is the first run, `pw-report.json`).
Engine task: a pass is allowed while that run is the newest recorded selection; once a newer selection was recorded the
folder is immutable and the fixes go into a new plan and folder. Steps 1–3 as usual (restore the run's dump again),
step 4 applies the fix-plan rows, step 5 adds `PW_PASS=-pass<n>` and `-g "<id>|<id>…"`, step 6 collects without `--only`
(every pass merged; keep `meta.json`), step 7 as "Re-run pass" there, steps 7b–8 as usual — the review starts again.

## 0. Estimate and speed options (before step 1)
`uv run PLUGIN/scripts/estimate.py plan qa/<feature> --gen <tests.repo>/<tests.dir>/specs/<feature>/cases.gen.ts --save $RUN`
(subset run / re-run pass: `--only <ids>`; engine task: after `plan`, with `--only <its selected ids>`. A budget the dev
wants can come from an estimate made before `plan`. `--workers <n>` only when `qa/profile.md` says tests are isolated per
worker, i.e. each worker has its own user and rows. One shared test user means never). It runs before step 4 regenerates
`cases.gen.ts`, so it can see which cases changed. It prints the three phases (writing tests, the Playwright pass, the
verifiers) and what each speed-up saves. A phase with no history uses a rough default and says so: pass that on, and
never present it as measured.
Estimate under 20 min → print it and go on. Otherwise show it and ask **once** (multi-select; nothing picked = the
standard run), listing only the options that apply, each with its saving from the estimate:
- **Same quality** (same assertions, evidence and verifier; only the order or the waiting changes):
  - *Parallel authoring*: one agent per spec group, at most 6 (step 4 "Parallel authoring").
  - *Overlap*: the pass runs in chunks. Reused tests go first, then each group as soon as its file is ready, while the
    other groups are still being written (step 5 "Chunks").
  - *Shorter stub timeouts* (only when the estimate lists slow tests): when they wait on a client timeout against a
    stub, shorten that timeout in the workspace start script (no repo change). Cases whose Expected line is about the
    wait itself run in their own chunk with the real timeout.
  - *Workers* (only with `--workers`): `--workers=<n>`.
- **Faster, but something is lost** (say what, plainly):
  - *retries 0* (`--retries=0`): no flaky detection, so a one-off failure reads NG until a re-run pass.
  - *Video and trace on failures only* (`PW_MEDIA=failures`). If the config has no `PW_MEDIA`, add the template's lines
    in `tests.dir`. OK cases keep their screenshots, `shot()` and DB snapshots (what the verifier reads) but lose video
    and trace in the report. Smaller report, faster collect and deploy.
  - *Fewer cases*: only the new and changed cases. A legacy subset run is not written to the Excel and not published;
    an engine task plans `--scope changed`, and the other cases still stand between it and closure.
Never offered for speed: skipping or sampling the verifier, weaker or fewer assertions, less evidence, skipping the fresh
DB, or a fix loop inside the pass.
Record the choice in `meta.json` `settings` (step 6, e.g. `["parallel authoring x4", "retries 0"]`, shown in the report
header). Stamp the phases so later estimates learn from this run:
`uv run PLUGIN/scripts/estimate.py mark $RUN author start agents=<n>` … `author end` around step 4, `run start` / `run end`
around step 5, `verify start agents=<n>` / `verify end` around step 7. Each `end` prints actual vs estimate.

## 1. Checkpoint 3 — fresh local DB (every run)
Stop the project's running apps first (a DB recreated under a running app breaks its connection pool); step 2 starts them.
Bring up the DB (`config.db.compose`), then by `config.db.source`:
- **`dump`**: when `qa/last-dump.json` (`{"path", "backup_date"}`) names a file that still exists and is within
  `config.db.max_age_days`, ask "Reuse `<path>` (backup `<date>`, `<n>` days old), or give me a newer dump?" — repeated
  runs need a fresh restore, not a fresh download. Otherwise tell the dev "Download the latest **dev** DB dump
  (`config.db.dump_hint`) and give me the path."
  Do not continue until they answer and the file exists. Restore with `config.db.restore`:
  `builtin:<type>` → `PLUGIN/scripts/restore_<type>.sh <container> <dump> <db.name>` (`mssql`, `mysql`, `postgres`);
  any other value is a project script path called with the same three args. Read `BACKUP_FINISH_DATE`; older than
  `config.db.max_age_days` (or `unknown`) → warn and ask the dev to confirm or fetch a newer dump. `dump_date` = that date.
  Write `qa/last-dump.json` with the path and that date.
- **`migrate`**: run `config.db.migrate` (`qa/migrate.sh`: it recreates this project's databases from scratch — own compose
  project `down -v && up`, or drop + create on the shared stack — then runs the schema/migrations and base seed)
  (migrations + base seed). `dump_date` = `"migrate @ <BE short sha>"`.
- The dev confirms the BE points at this local DB (never staging/production).

## 2. Start the app
Run `qa/start-app.sh <name>` for each key of `config.start_apps`, in the background; wait until every
`config.health_urls` entry responds.

## 3. Profile checkpoints
Apply every "Extra checkpoint" in `qa/profile.md` (e.g. a stub URL for an external service that must be set). Stop if unmet.

## 4. Generate specs → `<tests.repo>/tests/e2e-playwright/specs/<feature>/<group>.pw.ts` (committed later by the dev — see tests-in-repo)
- Use finalized `cases.gen.ts`, or generate from the finalized input:
  `uv run PLUGIN/scripts/cases_ts.py <finalized-cases.json> <tests.repo>/tests/e2e-playwright/specs/<feature>/cases.gen.ts`
  (finalize after every `cases.json` change, then generate from finalized input). One `test()` per non-obsolete case; title = `tc('<nnnn>').title` and each
  expectation line = `tc('<nnnn>').expected[i]` — never type ids or Expected text by hand (the collector marks any test
  whose title differs from its case as `Not test`).
- Every **action** wrapped in `step('<what a tester would do, with the concrete values>', async () => { … })`
  (helpers/expect.ts): seeding (table + key values), clock set, URL opened (as which customer / device), clicks, inputs,
  uploads, batch runs. The report turns these into "How to reproduce" next to the case's own Pre-condition / Data /
  Steps, so a reviewer can redo the case by hand. No secrets in the text.
  Shared setup goes in a helper called at the top of each test, not in `beforeEach`: Playwright's JSON report leaves
  hook steps out, so setup done there would be missing from "How to reproduce".
- Every `expected` line wrapped in `expectation('<exact line>', async () => { …assertions… })` (helpers/expect.ts).
  Inside it, after the assertions of a visible result, `shot(page, '<what>', <locator>)` the element that shows it (the
  asserted rows, message, column) so the verifier can confirm it — a final page screenshot alone often does not show
  rows below the fold or a cut-off column, and those OKs come back Pending.
  A line you cannot check automatically → `notTest('<why>')` for the whole case. Never write an expectation with no assertion.
- Selectors/routes: read the FE router and the screen's source files; prefer `getByRole`/`getByText` with the spec's text.
  No confident locator → `notTest('locator not found: …')`, never a guess. Scope role locators to the screen:
  frameworks add their own live regions (Next.js route announcer is a `role="alert"`), so `getByRole('alert')` alone
  can match the wrong element — filter by the expected text.
- Data: seed with `query()` from `helpers/db.ts` at the start of the test; `snapshot('db-before', …)` / `snapshot('db-after', …)`
  for every table the case reads/writes.
- **Evidence for every expectation**: after each run attach everything an Expected line can mention — input tables (not
  only outputs), status tables, storage listings (with byte sizes, so 0-byte files are visible), mails, logs. The
  expectation-verifier rejects an OK it cannot see in the evidence (first pilot: 23/65 OKs unprovable before this).
- Auth, invalid-credential variants, native bridge, logs: exactly as `qa/profile.md` says, using the project's helpers.
- Date-dependent cases: `setClock('<ISO with offset>')` before triggering (fake clock), reset it in `beforeEach`.
- A case that needs a fault *inside* one run (data changed between two steps of the same batch/request) cannot be done
  black-box → `notTest('<why>')`. Before writing an alert/validation case, check what the spec counts: pre-existing rows
  usually do not count ("created by this run").
- By case `type`:
  - **UI**: `page` with the configured device; video/trace/screenshot are automatic.
  - **API**: Playwright `request` fixture; attach request + response bodies with `test.info().attach`.
  - **Batch**: place input files in `config.batch.input_dir`, run `runCommand(config.batch.run with the batch name)`
    (helpers/run.ts), `attachFile()` each output file and log (`config.batch.output_dir`, `config.batch.logs`), plus DB snapshots.
    No `config.batch` → `notTest('batch runner not configured')` and tell the dev to add it via `/dev2-workflow:setup`.
  - **Native** (native mobile app screens, not a webview): `notTest('native app runner not configured')` unless
    `qa/profile.md` defines a native runner.
- **Parallel authoring** (step 0 option): put the finalized `cases.gen.ts` in place first (first bullet), then dispatch
  one agent per spec group, all in one message — at most 6 agents: more groups → merge the smallest neighbouring groups
  until 6 remain. Give each one its case ids, this step's text, `qa/profile.md`, its own cases file (only its group:
  `uv run PLUGIN/scripts/cases_ts.py subset <finalized-cases.json> WS/qa/<feature>/dry-<group>/cases.json <its ids joined by ,>`,
  never the whole `cases.json`), the `cases.gen.ts` path, the FE/BE source roots and its dry-run command:
  `PLUGIN/scripts/pw_lock.sh WS env RUN_DIR=WS/qa/<feature>/dry-<group> SPEC_DIR=specs/<feature> ./node_modules/.bin/playwright test --retries=0 <group>.pw.ts`
  (run from `tests.dir`). The lock makes dry runs take turns on the one stack. `dry-*`, never `run-*`, because a dry run is
  not a run. Each agent writes only `specs/<feature>/<group>.pw.ts` and asks you for any helper change. Before a group
  runs officially, check its file: every Expected line in an `expectation()` with an assertion, titles from `tc()`.

## 5. Run
Run the authorized local runner for **exactly** the plan's selected IDs. For the legacy Playwright integration, use
`cd <tests.repo>/tests/e2e-playwright && RUN_DIR=$RUN SPEC_DIR=specs/<feature> ./node_modules/.bin/playwright test --grep "<escaped exact selected-ID pattern>"`
(retries=1 → flaky detection), plus the step 0 choices (`--retries=0`, `--workers=<n>`, `PW_MEDIA=failures`). Do not
execute deferred cases silently or collect them as if they ran. While authoring agents may still dry run, run it through
`PLUGIN/scripts/pw_lock.sh WS env … playwright test …`, so no dry run seeds data in the middle of it.
**Chunks** (step 0 "Overlap"): pass 1 is several Playwright commands, one after another, each through `pw_lock.sh` with
the same `--grep`, limited to its spec files, and with its own report and output folder:
`PLAYWRIGHT_JSON_OUTPUT_FILE=$RUN/chunks/pw-report-c<n>.json … playwright test --output=$RUN/pw-c<n> … <group>.pw.ts`.
Every case runs in exactly one chunk. After the last one, `uv run PLUGIN/scripts/run_results.py chunks $RUN` merges them
into `pw-report.json` (pass 1; a case in two chunks is refused). Collect and the verifier come after that.
**One pass, results as they are.** A failing case is a result of the run — do not loop fix → re-run inside it. Every
non-OK case goes into the fix plan (step 7b) and is fixed in a re-run pass or the next run. Only exception: a **broken
environment** (app not up, login impossible, every test failing the same way) is not a result — fix the environment and
run again before anything is collected.
Per-test state outside the DB (rate-limit counters, caches, queues) → reset it in the spec's `beforeEach` with the
command `qa/profile.md` lists under "Reset hooks".
Script fixes from the fix plan go into a **re-run pass** (top): `PW_PASS=-pass<n> … playwright test -g "<ids>"` in the
same run folder (each pass keeps its own evidence; `collect` merges them in pass order, the highest pass's result per TC
wins; any other `pw-report*.json` name is refused). Never a new run
folder for a few cases: without `--only` every other case becomes `Not test`, with it the run is a subset report-deploy
never publishes (engine task: a new plan selects exactly the retest cases instead). Script fixes may change locators,
waits and seed data — **never** an expectation's text or the strength of its assertion. List them in `$RUN/notes.md`.
A real app/spec mismatch stays NG.

## 6. Collect
- Write `$RUN/meta.json`: `{"feature", "round", "dump_date": BACKUP_FINISH_DATE, "commits": {"FE": git short sha, "BE": …}, "run": "<run dir name>", "settings": [step 0 choices, if any]}`
  plus, for an engine task, the plan's exact `selection_id`, `baseline_revision` and the measured `elapsed_seconds`
  (required for a budgeted run; `estimate.py mark $RUN run end` prints it). `round` = the Excel result block, 1 = 1ST TEST, 2 = 2ND TEST, … as
  `testcase_layout.rounds` lists them: ask the dev on a full run — default the previous full run's round, the next one once
  the devs have fixed the app; a subset run is never written to the Excel, so leave it out; a re-run pass keeps the run's `meta.json`.
  A repo with uncommitted changes outside `tests.dir` (`git -C <repo> status --porcelain -- . ':(exclude)<tests.dir>'`)
  gets `<sha>+dirty-<8 chars of: git -C <repo> diff HEAD -- . ':(exclude)<tests.dir>' | shasum>`, so the report never
  names a commit that is not what ran.
- `uv run PLUGIN/scripts/run_results.py collect $RUN <selected-cases.json | qa/<feature>/cases.json> --meta $RUN/meta.json`
  (subset run: `--only <ids joined by ,>`). The selected input retains the finalized case semantics/revisions. The
  collector creates schema v2 with immutable case snapshots, `run_id`, `run_revision`, case/result revisions and evidence
  hashes; a case whose execution and evidence did not change keeps its verdict across passes. Inspect quarantine/errors;
  duplicate, unexpected or malformed entries are not successful coverage.

## 7. Expectation verifier (separate agent — mandatory, see conventions)
First `uv run PLUGIN/scripts/run_results.py dbdiff $RUN` (after every collect, so it matches the current evidence): it
writes `$RUN/db-diff/<TC id>.json`, the rows each OK/Flaky case's `db-before*` / `db-after*` snapshots differ by, so the
verifier reads a few rows instead of whole tables. It is derived, not evidence: it never goes into the report.
Dispatch the **expectation-verifier** agent (fresh context) with **paths only**: `$RUN/results.json`,
`$RUN/report/evidence/`, `$RUN/db-diff/`, finalized selected cases, plus what each evidence file is (table names, time zone). Do not tell
it which cases you think pass. Give it the output path `$RUN/verdicts.json` (it writes the file itself), then apply it by script:
`uv run PLUGIN/scripts/run_results.py verdicts $RUN $RUN/verdicts.json` — unconfirmed or unchecked OKs become `Pending`.
Verify cases selected by `execution_status: OK|Flaky`; collect deliberately leaves their current `status` Pending until
verification. The verifier JSON must use `schema_version:2`, matching `run_id`/`run_revision`, and per case matching
`id`/`case_revision`/`result_revision` plus `verdict` and `reason`. Never reuse an old verdict after a rerun or evidence
change. A strict engine gate is not proof that host subagent dispatch has been tested.
More than 12 OK/Flaky cases → one verifier per group of about 12 (cases of one spec item together), at most 6 at a time
(6 per message, the next 6 once those have returned: the estimate assumes these waves), each with its case ids and its
own output `$RUN/verdicts-<n>.json`; apply them together:
`uv run PLUGIN/scripts/run_results.py verdicts $RUN $RUN/verdicts-1.json $RUN/verdicts-2.json …` — list this pass's packets
explicitly, never a glob: it would also pick up packets of an earlier `run_revision`, which are refused (a packet names only
the cases it judged; batches are disjoint — two packets judging one case differently are refused — and every packet carries
the current `run_revision`).
One verifier per pass: its Pending cases stay Pending in this report (never OK without evidence); the missing
evidence goes into the fix plan (step 7b).
**Re-run pass**: collect kept the verdicts of the cases that did not change and dropped those of the re-run cases.
Dispatch the verifier for the re-run cases that are now OK/Flaky only, output `$RUN/verdicts-pass<n>.json` (a packet of
the current `run_revision`; older packets are refused) and apply it: a re-run case without its own verdict stays `Pending`.
Engine task: then `uv run PLUGIN/scripts/workflow_cli.py --workspace TASK record-run $RUN` and `resume`.
Late verdicts and metadata edits keep the execution's original order and cannot supersede a newer failure.
A superseded run directory that was lost, or whose evidence changed beyond repair, is retired explicitly —
`uv run PLUGIN/scripts/workflow_cli.py --workspace TASK retire-run <run id or dir> --actor <human> --reason "…"` — its cases
become Pending for a new selection and never count as OK again.
If resume returns `reconcile_run`, inspect its `run_sync` paths/reasons: repair changed evidence or collect/verify the
current execution, then record that directory again. Manual OK cannot bypass this gate. A stale baseline/selection
requires a new current plan/run. After patch approval, verify the entire bound primary/downstream/smoke scope.
Budget exhaustion remains incomplete; NG/Pending/Not test go to triage or explicit manual evidence intake, not automatic OK.

## 7b. Fix plan → `$RUN/fix-plan.md`
One row per case that is not OK: `| TC id | status | cause | what to fix | who |`, cause one of
`app / spec mismatch` (real finding → report to dev / client), `test script` (locator, wait, seed, wrong assertion →
QA fixes the spec), `evidence gap` (verifier Pending → attach `shot()` / snapshot), `environment` (stub, data, service
missing), `question` (needs a Q&A answer → add to qa.json), `not automatable` (Not test: why, and how a manual check is
done). The `test script` / `evidence gap` / `environment` rows are the next re-run pass; `app / spec mismatch` rows are
re-tested in the next full run once the devs fix the app. A pass rewrites the rows of the cases it re-ran.
The report shows this file in its own section, so reviewers see what is already planned.

Stop the app processes you started. Compare `git status --short` of every repo with the start: the only allowed difference
is under `tests/e2e-playwright/`. Anything else → report it and restore only files the app regenerated (never the dev's own changes).
Obsolete cases → delete their tests. List the changed `tests/e2e-playwright/` files and tell the dev to review the assertions against the
Expected column and commit them on their branch (do not commit unless the dev asks).

## 8. Local report and completion
- Build the report: `uv run PLUGIN/scripts/run_results.py report $RUN --trace <finalized-trace.json>`
- Serve it **locally only** in the background (videos/traces need http, not file://):
  `python3 -m http.server <port> --bind 127.0.0.1 --directory $RUN/report` — pick a free port (e.g. 8780+), keep it running.
- Open `http://127.0.0.1:<port>/` for the dev (the app's browser pane if available) and print the link.
- Legacy feature, full runs and re-run passes (a subset run leaves it as it was):
  `uv run PLUGIN/scripts/status.py set qa/<feature> test-run "local report review" run=<run dir name> preview=<url>`
- Print the time each phase took next to its estimate (the `estimate.py mark … end` lines), then the **Outputs** block
  (conventions): run folder, `results.json`, evidence folder `report/evidence/<TC id>/`, local report
  `report/index.html` + preview URL, `fix-plan.md`, `timing.json`, generated spec files in the repo
  (`tests/e2e-playwright/specs/<feature>/`), `notes.md`.
- Legacy feature — **stop here** and ask one question: **"Reviewed — publish now?"** (review the report and the fix plan:
  NG / Pending / Not test / Flaky reasons and causes, evidence of a few OK cases; a report with NG / Pending is deployable —
  the fix plan says what happens next):
  - publish → `uv run PLUGIN/scripts/status.py run $RUN reviewed`, then `/dev2-workflow:report-deploy` — this answer is
    its publish OK (Cloudflare, VFA account, behind the report password);
  - reviewed, publish later → `status.py run $RUN reviewed` only;
  - not yet / something to fix → leave it; script fixes go into a re-run pass.
  A subset run is never published: ask only whether it is reviewed. Never deploy from this skill, and publication never
  substitutes for engine completion.
- Engine task — ask only **"Reviewed?"** (`status.py run $RUN reviewed` on yes). Publication is a separate user request
  handled by report-deploy once `resume` says `close_local`/`done_local`; never offer it here. Then follow `resume` —
  resolve issues/retest or complete manual evidence as `local-workflow.md` defines (no
  app/source patch is applied by the engine). When `next_action` is `close_local`, obtain review and call
  `uv run PLUGIN/scripts/workflow_cli.py --workspace TASK close --actor <human>`. Close writes local completion
  HTML/summary and an Excel result export independently of publication. Show writeback skips/stale history and
  distinguish documents-only `analyze/cases` completion from verified test execution.

Return TASK, current baseline, engine next action and local completion paths if complete. A legacy status.json may
mirror the preview URL but never authorizes approval, result freshness or closure.
