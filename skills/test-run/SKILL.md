---
name: test-run
description: Run approved test cases as Playwright automation against a freshly restored local DB, collect video/trace/DB evidence, and verify every OK against the Expected result. Step 5 of dev2-workflow.
---

# test-run

Read `PLUGIN/docs/conventions.md` and the project's `qa/profile.md` first (project-specific auth, checkpoints,
native bridge, data). Resolve WS (conventions); every path below is inside WS. No workspace → run `/dev2-workflow:setup` first and stop.
Record `git status --short` of every repo in `config.repos` before starting; check it is unchanged at the end (step 7).
Needs an approved `qa/<feature>/cases.json` (audit checkpoint passed). `RUN` = absolute path `qa/<feature>/run-<yyyymmdd-hhmm>`.
**Subset run** (optional input: case ids, e.g. the cases in an applied stamp, or those a code change affects): steps 4–7
cover only those cases, step 5 adds `-g "<id>|<id>…"`, collect gets `--only`, and `status.json` stays as it is (the
feature's full run is still to come). The run tests the checkouts named in `config.start_apps` — when the code to verify
is in another checkout or worktree, say so and stop.

## 1. Checkpoint 3 — fresh local DB (every run)
Stop the project's running apps first (a DB recreated under a running app breaks its connection pool); step 2 starts them.
Bring up the DB (`config.db.compose`), then by `config.db.source`:
- **`dump`**: tell the dev "Download the latest **dev** DB dump (`config.db.dump_hint`) and give me the path."
  Do not continue until they answer and the file exists. Restore with `config.db.restore`:
  `builtin:<type>` → `PLUGIN/scripts/restore_<type>.sh <container> <dump> <db.name>` (`mssql`, `mysql`, `postgres`);
  any other value is a project script path called with the same three args. Read `BACKUP_FINISH_DATE`; older than
  `config.db.max_age_days` (or `unknown`) → warn and ask the dev to confirm or fetch a newer dump. `dump_date` = that date.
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

## 5. Run
`cd <tests.repo>/tests/e2e-playwright && RUN_DIR=$RUN SPEC_DIR=specs/<feature> ./node_modules/.bin/playwright test` (retries=1 → flaky detection).
If a test fails because **the script** is wrong (bad locator, missing wait, wrong seed), fix the script and re-run only
those tests as a new pass: `PW_PASS=-rerun1 RUN_DIR=$RUN SPEC_DIR=specs/<feature> ./node_modules/.bin/playwright test -g "<TC id>"`
(next pass `-rerun2` …). Each pass keeps its own report and evidence; `collect` merges them, newest result per TC wins.
Per-test state outside the DB (rate-limit counters, caches, queues) → reset it in the spec's `beforeEach` with the
command `qa/profile.md` lists under "Reset hooks".
You may change locators, waits and seed data; you may **never** change an expectation's text or weaken its assertion to make
it pass. List every script fix in `$RUN/notes.md`. A real app/spec mismatch stays NG.

## 6. Collect
- Write `$RUN/meta.json`: `{"feature", "round", "dump_date": BACKUP_FINISH_DATE, "commits": {"FE": git short sha, "BE": …}, "run": "<run dir name>"}`
  (ask the dev which round: 1 = first result block, 2 = second, … as `testcase_layout.rounds` lists them).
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
Fix every "evidence not captured" gap in the specs (attach what was missing) and re-run before reporting.

Stop the app processes you started. Compare `git status --short` of every repo with the start: the only allowed difference
is under `tests/e2e-playwright/`. Anything else → report it and restore only files the app regenerated (never the dev's own changes).
Obsolete cases → delete their tests. List the changed `tests/e2e-playwright/` files and tell the dev to review the assertions against the
Expected column and commit them on their branch (do not commit unless the dev asks).

## 8. Local report preview (checkpoint 5 — before any deploy)
- Build the report: `uv run PLUGIN/scripts/run_results.py report $RUN --trace qa/<feature>/trace.json`
- Serve it **locally only** in the background (videos/traces need http, not file://):
  `python3 -m http.server <port> --bind 127.0.0.1 --directory $RUN/report` — pick a free port (e.g. 8780+), keep it running.
- Open `http://127.0.0.1:<port>/` for the dev (the app's browser pane if available) and print the link.
- **Stop here.** Ask the dev to review the report (NG / Pending / Not test reasons, evidence of a few OK cases). Only when the
  dev is satisfied, tell them the next step: `/dev2-workflow:report-deploy` (Cloudflare, VFA account, behind Access).
  Never deploy from this skill.

Print the **Outputs** block (conventions): run folder, `results.json`, evidence folder `report/evidence/<TC id>/`,
local report `report/index.html` + preview URL, generated spec files in the repo (`tests/e2e-playwright/specs/<feature>/`), `notes.md`.

Full runs only (a subset run leaves it as it was): `status.json` → `{"step": "test-run", "run": "<run dir>", "waiting_on": "local report review", "preview": "<url>"}`;
when the dev says the preview is fine → `"waiting_on": "reviewed"`.
Next (after the dev's OK): `/dev2-workflow:report-deploy`.
