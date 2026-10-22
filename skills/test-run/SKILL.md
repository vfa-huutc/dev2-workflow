---
name: test-run
description: Run approved test cases as Playwright automation against a freshly restored local DB, collect video/trace/DB evidence, and verify every OK against the Expected result. Step 5 of dev2-workflow.
---

# test-run

Read `PLUGIN/docs/conventions.md` and the project's `qa/profile.md` first (project-specific auth, checkpoints,
native bridge, data). Resolve WS (conventions); every path below is inside WS. No workspace → run `/dev2-workflow:setup` first and stop.
Record `git status --short` of every repo in `config.repos` before starting; check it is unchanged at the end (step 7).
Needs `qa/<feature>/cases.json`: generated and approved after the audit, or imported from the team's existing sheet
(testcase-gen "Existing test cases") with the dev's OK to run it. Missing → `/dev2-workflow:testcase-gen` first. `RUN` = absolute path `qa/<feature>/run-<yyyymmdd-hhmm>`.
**Subset run** (optional input: case ids, e.g. the cases in an applied stamp, or those a code change affects): steps 4–7
cover only those cases, step 5 adds `-g "<id>|<id>…"`, collect gets `--only`, and `status.json` stays as it is (the
feature's full run is still to come). The run tests the checkouts named in `config.start_apps` — when the code to verify
is in another checkout or worktree, say so and stop.
**Re-run pass** (input: an existing full run, and case ids — default its fix-plan rows `test script` / `evidence gap` /
`environment`, listed by `status.py next` as `pass_ids`): the next pass of the same run, so its report stays one complete
run. Test-side fixes only: the app commits and dump must be the run's own (`meta.json`); the app changed or a newer dump
→ a new full run instead. `RUN` = that run, `<n>` = the next pass number (pass 1 is the first run, `pw-report.json`).
Steps 1–3 as usual (restore the run's dump again), step 4 applies the fix-plan rows, step 5 adds `PW_PASS=-pass<n>` and
`-g "<id>|<id>…"`, step 6 collects without `--only` (every pass merged; keep `meta.json`), step 7 as "Re-run pass" there,
steps 7b–8 as usual — the review starts again.

## 0. Estimate and speed options (before anything else)
`uv run PLUGIN/scripts/estimate.py plan qa/<feature> --gen <tests.repo>/<tests.dir>/specs/<feature>/cases.gen.ts --save $RUN`
(subset run / re-run pass: `--only <ids>`; `--workers <n>` only when `qa/profile.md` says tests are isolated per worker,
i.e. each worker has its own user and rows. One shared test user means never). It runs before step 4 regenerates
`cases.gen.ts`, so it can see which cases changed. It prints the three phases (writing tests, the Playwright pass, the
verifiers) and what each speed-up saves. A phase with no history uses a rough default and says so: pass that on, and
never present it as measured.
Estimate under 20 min → print it and go on. Otherwise show it and ask **once** (multi-select; nothing picked = the
standard run), listing only the options that apply, each with its saving from the estimate:
- **Same quality** (same assertions, evidence and verifier; only the order or the waiting changes):
  - *Parallel authoring*: one agent per spec group (step 4 "Parallel authoring").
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
  - *Fewer cases*: a subset run of the new and changed cases only. It is not written to the Excel and not published.
Never offered for speed: skipping or sampling the verifier, weaker or fewer assertions, less evidence, skipping the fresh
DB, or a fix loop inside the pass.
Record the choice in `notes.md` and in `meta.json` `settings` (step 6, e.g. `["parallel authoring x4", "retries 0"]`,
shown in the report header). Stamp the phases so later estimates learn from this run:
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
- First generate `specs/<feature>/cases.gen.ts`: `uv run PLUGIN/scripts/cases_ts.py qa/<feature>/cases.json <tests.repo>/tests/e2e-playwright/specs/<feature>/cases.gen.ts`
  (re-run after every `cases.json` change). One `test()` per non-obsolete case; title = `tc('<nnnn>').title` and each
  expectation line = `tc('<nnnn>').expected[i]` — never type ids or Expected text by hand (the collector marks any test
  whose title differs from its case as `Not test`).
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
- **Parallel authoring** (step 0 option): generate `cases.gen.ts` first, then dispatch one agent per spec group, all in
  one message. Give each one its case ids, this step's text, `qa/profile.md`, `cases.json`, the `cases.gen.ts` path, the
  FE/BE source roots and its dry-run command:
  `PLUGIN/scripts/pw_lock.sh WS env RUN_DIR=WS/qa/<feature>/dry-<group> SPEC_DIR=specs/<feature> ./node_modules/.bin/playwright test --retries=0 <group>.pw.ts`
  (run from `tests.dir`). The lock makes dry runs take turns on the one stack. `dry-*`, never `run-*`, because a dry run is
  not a run. Each agent writes only `specs/<feature>/<group>.pw.ts` and asks you for any helper change. Before a group
  runs officially, check its file: every Expected line in an `expectation()` with an assertion, titles from `tc()`.

## 5. Run
`cd <tests.repo>/tests/e2e-playwright && RUN_DIR=$RUN SPEC_DIR=specs/<feature> ./node_modules/.bin/playwright test` (retries=1 → flaky detection),
plus the step 0 choices (`--retries=0`, `--workers=<n>`, `PW_MEDIA=failures`). While authoring agents may still dry run,
run it through `PLUGIN/scripts/pw_lock.sh WS env … playwright test …`, so no dry run seeds data in the middle of it.
**Chunks** (step 0 "Overlap"): the pass is several Playwright commands in this run folder, one after another, each
through `pw_lock.sh` and limited to its spec files. Chunk 1 runs without `PW_PASS`, chunk n with `PW_PASS=-c<n>`. Every
case runs in exactly one chunk. Chunks are pass 1, not re-runs, and collect merges them like passes. Collect and the
verifier wait for the last chunk (collect rewrites the evidence folder, so never collect while a verifier reads it).
**One pass, results as they are.** A failing case is a result of the run — do not loop fix → re-run inside it. Every
non-OK case goes into the fix plan (step 7b) and is fixed in a re-run pass or the next run. Only exception: a **broken
environment** (app not up, login impossible, every test failing the same way) is not a result — fix the environment and
run again.
Per-test state outside the DB (rate-limit counters, caches, queues) → reset it in the spec's `beforeEach` with the
command `qa/profile.md` lists under "Reset hooks".
Script fixes from the fix plan go into a **re-run pass** (top): `PW_PASS=-pass<n> … playwright test -g "<ids>"` in the
same run folder (each pass keeps its own evidence; `collect` merges them, newest result per TC wins). Never a new run
folder for a few cases: without `--only` every other case becomes `Not test`, with it the run is a subset report-deploy
never publishes. Script fixes may change locators, waits and seed data — **never** an expectation's text or the strength
of its assertion. List them in `$RUN/notes.md`. A real app/spec mismatch stays NG.

## 6. Collect
- Write `$RUN/meta.json`: `{"feature", "round", "dump_date": BACKUP_FINISH_DATE, "commits": {"FE": git short sha, "BE": …}, "run": "<run dir name>", "settings": [step 0 choices, if any]}`
  (`round` = the Excel result block, 1 = 1ST TEST, 2 = 2ND TEST, … as `testcase_layout.rounds` lists them: ask the dev
  on a full run — default the previous full run's round, the next one once the devs have fixed the app; a subset run is
  never written to the Excel, so leave it out; a re-run pass keeps the run's `meta.json`).
  A repo with uncommitted changes outside `tests.dir` (`git -C <repo> status --porcelain -- . ':(exclude)<tests.dir>'`)
  gets `<sha>+dirty-<8 chars of: git -C <repo> diff HEAD -- . ':(exclude)<tests.dir>' | shasum>`, so the report never
  names a commit that is not what ran.
- `uv run PLUGIN/scripts/run_results.py collect $RUN qa/<feature>/cases.json --meta $RUN/meta.json` (subset run: `--only <ids joined by ,>`)

## 7. Expectation verifier (separate agent — mandatory, see conventions)
Dispatch the **expectation-verifier** agent (fresh context) with **paths only**: `$RUN/results.json`,
`$RUN/report/evidence/`, `qa/<feature>/cases.json`, plus what each evidence file is (table names, time zone). Do not tell
it which cases you think pass. Give it the output path `$RUN/verdicts.json` (it writes the file itself), then apply it by script:
`uv run PLUGIN/scripts/run_results.py verdicts $RUN $RUN/verdicts.json` — unconfirmed or unchecked OKs become `Pending`.
More than 25 OK/Flaky cases → one verifier per group of about 25 (cases of one spec item together), all dispatched in one
message, each with its case ids and its own output `$RUN/verdicts-<n>.json`; apply them together:
`uv run PLUGIN/scripts/run_results.py verdicts $RUN $RUN/verdicts-*.json`.
One verifier per pass: its Pending cases stay Pending in this report (never OK without evidence); the missing
evidence goes into the fix plan.
**Re-run pass**: collect rewrote `results.json` without verdicts. Dispatch the verifier for the re-run cases that are now
OK/Flaky only, output `$RUN/verdicts-pass<n>.json`, then apply every verdict file of the run:
`uv run PLUGIN/scripts/run_results.py verdicts $RUN $RUN/verdicts*.json` — the newest file wins, and a verdict older than
the result it would judge is ignored (a re-run case without its own verdict becomes `Pending`).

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

## 8. Local report preview (checkpoint 5 — before any deploy)
- Build the report: `uv run PLUGIN/scripts/run_results.py report $RUN --trace qa/<feature>/trace.json`
- Serve it **locally only** in the background (videos/traces need http, not file://):
  `python3 -m http.server <port> --bind 127.0.0.1 --directory $RUN/report` — pick a free port (e.g. 8780+), keep it running.
- Open `http://127.0.0.1:<port>/` for the dev (the app's browser pane if available) and print the link.
- Full runs and re-run passes (a subset run leaves it as it was):
  `uv run PLUGIN/scripts/status.py set qa/<feature> test-run "local report review" run=<run dir name> preview=<url>`
- Print the time each phase took next to its estimate (the `estimate.py mark … end` lines), then the **Outputs** block
  (conventions): run folder, `results.json`, evidence folder `report/evidence/<TC id>/`, local report
  `report/index.html` + preview URL, `fix-plan.md`, `timing.json`, generated spec files in the repo
  (`tests/e2e-playwright/specs/<feature>/`), `notes.md`.
- **Stop here** and ask one question: **"Reviewed — publish now?"** (review the report and the fix plan: NG / Pending /
  Not test reasons and causes, evidence of a few OK cases; a report with NG / Pending is deployable — the fix plan says
  what happens next):
  - publish → `uv run PLUGIN/scripts/status.py run $RUN reviewed`, then `/dev2-workflow:report-deploy` — this answer is
    its publish OK (Cloudflare, VFA account, behind the report password);
  - reviewed, publish later → `status.py run $RUN reviewed` only;
  - not yet / something to fix → leave it; script fixes go into a re-run pass.
  A subset run is never published: ask only whether it is reviewed. Never deploy from this skill.
