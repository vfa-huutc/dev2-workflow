---
name: setup
description: Set up dev2-workflow for the project repo it is run in - inspects the codebase, asks the dev what the code can't answer, and generates dev2-workflow.config.json, qa/profile.md, auth/DB helpers, local DB compose and the common-case checklist. Run once per project (re-run to update). Use when the user says setup / init dev2-workflow for this project.
---

# setup

Read `PLUGIN/docs/conventions.md` first (PLUGIN = two directories above this skill's base directory).
Run it from a project repo. WS = the workspace outside git (see conventions; default `<repo parent>/dev2-workspace/<repo-name>/`,
confirm with the dev). The only repo write is the Playwright package `<tests.repo>/tests/e2e-playwright/` (see `PLUGIN/docs/tests-in-repo.md`). Re-running is safe: show a diff and ask before overwriting any file.
Record `git status --short` of every repo involved now; it must be the same at the end of setup.

## 1. Inspect (read-only, report findings before asking anything)
Look across the current repo and sibling repos the dev names (FE/BE often live in separate repos):
- **Stack**: `package.json` / `composer.json` / `go.mod` / `pom.xml`…; FE framework, dev command and port (vite/next/nuxt config), BE start command and port.
- **DB**: driver deps (`mssql`, `mysql2`, `pg`, `prisma`, `typeorm`, `sequelize`), ORM/DB config, `docker-compose*.yml` DB services, migrations/seed folders.
- **Auth / entry**: how a user gets in (login form, token header, signed URL params, SSO, webview params); grep router guards, axios/apollo interceptors, auth guards in BE.
- **Device**: mobile-only guards / user-agent checks / webview bridges (custom URL schemes, `webkit.messageHandlers`, `window.Android…`).
- **Existing tests**: Cypress/Playwright/Jest e2e — reuse their auth/seed helpers as the source of truth.
- **Existing manual test cases / specs** in the repo or paths the dev gives (for the checklist and the Excel template).
- **Known profile**: if it matches a `PLUGIN/profiles/<name>/profile.md` (same auth/entry mechanism, bridge, error conventions), propose that profile.

## 2. Ask the dev only what the code can't answer (one question at a time)
- Project display name (Cover sheet), and which repos are FE / BE.
- **Client language** and the languages of client-facing files (Q&A, test case headers), e.g. `ja` + `en`, `en`, `vi`.
- **Local DB source**: a dev dump (where from, e.g. a cloud backup; format `.bak` / `.sql(.gz)` / `pg_dump`; max age, default 7 days)
  or **migrate** (the command that builds the schema + base seed from scratch).
- **Batches** (if the project has them): the command to run one batch locally, input/output folders, log location.
- Test accounts / how to obtain valid credentials or tokens **locally** (never production credentials; never staging).
- Anything external the app calls that needs a dummy/stub (lambda URLs, payment, SMS…).
- Cloudflare Pages project name (default `qa-report-<project-slug>`) — **one per client project**, shared by every feature
  and run (each run deploys as a branch inside it), so Access is set up once; VFA account id is `68ade6e915535e84a24015c51b90317b`
  unless the dev says otherwise.
- Test case Excel template: plugin default (`templates/Testcase_template.xlsx`, VFA team layout) or the client's/project's
  own file. Own file → inspect it and write `qa/testcase-layout.json` (shape: `uv run PLUGIN/scripts/tc_xlsx.py layout`):
  template sheet, header/first row, column per field, id + trace columns (pick unused columns and hide them), result
  columns per round, and the status words the sheet uses. If it has a good filled example sheet, set it as `testcase_reference`.
  Default template + non-Japanese client → `tc_xlsx.py relabel PLUGIN/templates/Testcase_template.xlsx qa/Testcase_template.xlsx --lang <docs>`
  and set `testcase_template` to the result.

## 3. Generate in WS (never in a repo)
- Register WS: add `"<repo abs path>": "<WS abs path>"` to `~/.dev2-workflow/projects.json` (one entry per repo involved).
- `repos` in config hold **absolute** repo paths; `start.*` point to workspace scripts (e.g. `qa/start-be.sh`) that `cd` into
  the repo, load `WS/qa/<app>.local.env`, log to `WS/qa/run-<app>.log`, and restore any file the app regenerates on boot.
- Local app env (`WS/qa/<app>.local.env`): start from the repo's `.env.example`, then add **every key found in the repo's real
  `.env*` files** with a local or empty value (names only — never copy real values), point DBs/storage/mail at the local stack,
  disable notifications (check how the code treats an empty value — empty may mean "use defaults"), and add
  `HTTP_PROXY/HTTPS_PROXY=http://127.0.0.1:9` + `NO_PROXY` for local hosts. Quote values with spaces so the file can be `source`d.
- Cloud services the app calls (S3, SES, Secrets Manager, queues…): run them in LocalStack (pinned image) and point the SDK at it
  via `AWS_ENDPOINT_URL*` env (no code change); seed buckets/identities/secrets in a `WS/qa/db/*-init` script.
- `dev2-workflow.config.json` — start from `PLUGIN/templates/project/dev2-workflow.config.json` (a known profile's own config if it has one):
  `project, profile, language{client, docs}, repos, start, app_url, health_urls,
  browser{device, viewport, user_agent, locale, timezone}, db{type, source, compose, container, name, restore | migrate,
  dump_hint, max_age_days}, tests{repo, dir}, testcase_template, testcase_layout, testcase_reference, batch{run, input_dir, output_dir, logs} | null,
  cloudflare{account_id, pages_project}, profile_settings{}`.
- **Tests package in the repo**: `tests.repo` = the repo whose behaviour the tests verify (UI → FE repo, batch/API → BE repo),
  `tests.dir` = `tests/e2e-playwright` (a dedicated name, so it never collides with a project's existing `e2e/`, `test/` or `tests-e2e/`; if even that exists, ask). Copy `PLUGIN/templates/playwright/` → `<tests.repo>/tests/e2e-playwright/`
  (skip if it exists — reuse a teammate's committed one), write `tests/e2e-playwright/e2e.config.json` `browser`, then `npm install`,
  `npx playwright install chromium`. Env for it → `WS/qa/e2e.env` (from `tests/e2e-playwright/.env.example`).
- **Tooling check** (tests-in-repo rule 3): confirm the repo's unit-test runner, build tsconfig, lint and CI will not pick up
  `tests/e2e-playwright/` (list test files with the runner, e.g. `npx jest --listTests | grep e2e-playwright/` must be empty). If one would, show the
  smallest exclude change and ask; never edit repo config silently.
- **DB**:
  - `mssql` / `mysql` / `postgres` (built in): copy `PLUGIN/templates/db/<type>/docker-compose.yml` → `qa/docker-compose.db.yml`
    (set the image tag to the project's DB version), `db.ts` → `<tests.repo>/tests/e2e-playwright/helpers/db.ts`,
    `npm install -D $(cat PLUGIN/templates/db/<type>/deps.txt)`; dump source → `db.restore = "builtin:<type>"`.
  - other engines: write the same three things yourself following a built-in one as the pattern — same exported API
    (`query(sql, params)`, `snapshot(label, sql, params)`, `closeDb()`), a compose service for the same engine/version as
    the project, and `qa/restore-db.sh <container> <dump_path> <db_name>` that does a **fresh** restore and prints
    `BACKUP_FINISH_DATE=<yyyy-mm-dd hh:mm:ss>` (from dump metadata when available, else ask the dev and print the given date).
    Set `db.restore = "qa/restore-db.sh"`. Pin exact driver versions.
- **Local stack pitfalls (each one cost hours in the first pilot — check them all):**
  - *Every data source the app opens at boot* must exist locally (one DB container, one database per data source), or the
    app will not start. Read the ORM/DB config for all of them, not only the one the feature uses.
  - *Migrate from ORM entities* (no dump, no migrations): write `WS/qa/db/sync-schema.*` that imports the repo's own data-source
    configs (via `REPO_DIR`, repo `node_modules`, repo tsconfig paths), refuses non-localhost hosts, creates the databases,
    and syncs. Several entity classes mapping one table → sync the widest and ADD the other columns (union); FKs the engine
    rejects → drop FKs locally (note it). Tables reached only by raw SQL have no entity → `WS/qa/db/extra-ddl.sql`
    reconstructed from the code's SQL, marked as reconstructed, and a request to the dev for the real DDL.
  - *TLS to the local DB*: a self-signed server cert is rejected by drivers with encrypt=true. Generate a `localhost` cert,
    mount it into the DB container, and trust it for the app process only (`NODE_EXTRA_CA_CERTS`) — never the system store.
  - *Reference data the code needs* (holiday calendars — check every table the date service reads —, master codes) is
    seeded by the tests' `reset()` helper.
  - *"Now"-dependent logic* (batch dates, cutoffs, business days): preload `PLUGIN/templates/clock/fake-clock.cjs` in the
    app start script (`NODE_OPTIONS=--require …`, `QA_CLOCK_FILE=WS/qa/clock.json`) and copy `templates/clock/clock.ts` into
    the test helpers (`setClock()`); no app code change. DB-side clocks (GETDATE) are not covered — note where used.
  - *Datetimes*: the test DB helper must use the same UTC setting as the app's driver (TypeORM mssql: useUTC false) and the
    e2e env must set the app's `TZ`; send Date params as datetime2. Otherwise every seeded time is shifted.
  - *After a branch switch* install the repo's dependencies from its lockfile before booting.
  - *Call local binaries* (`./node_modules/.bin/<tool>`) in scripts and commands, not `npx` (shell wrappers can rewrite it).
  - *Files the app regenerates on boot* (e.g. GraphQL typings) are restored by the start script once the app is up.
  - *Mail*: LocalStack SES stores raw MIME — copy `PLUGIN/templates/aws/mail.ts` (decodes it, RFC 2047 subjects,
    zone-less UTC timestamps) and `templates/aws/s3.ts` into the test helpers; don't read `Subject` fields yourself.
  - *Phone / SMS / push* (AWS Connect, SNS, Twilio…): the code may hold **real phone numbers**. Before the first run,
    prove the client is pointed at the local stack (endpoint env + fake credentials) by triggering one alert and reading
    the error in the app log (e.g. LocalStack's XML reply). Never run with real credentials for these services.
- **Auth/profile helpers**: known profile → copy `PLUGIN/profiles/<name>/helpers/*` into `tests/e2e-playwright/helpers/` and append
  `PLUGIN/profiles/<name>/env.example` to `tests/e2e-playwright/.env.example` (and `WS/qa/e2e.env`). Otherwise write `helpers/auth.ts` from what step 1
  found (reuse the existing e2e helper logic) — one function that returns a logged-in page or the auth params tests need.
- `qa/profile.md` — known profile → copy its `profile.md` (and its `Testcase_reference.xlsx` → `qa/` if present); otherwise
  write one with the same sections: Auth, Extra checkpoints, Native bridge (or "none"), Error conventions, Test case style,
  Q&A language rules, Data (main tables, seed approach), Things that cannot be automated.
- `qa/common-cases.md` — known profile → its checklist; otherwise `PLUGIN/templates/project/common-cases.md` filled from
  the patterns that repeat in the existing manual test cases (ask for the file) and the spec's common error rules.
- Run the stack once and grep the app log for outbound hosts; any internet call → neutralise its env key and re-run.

## 4. Verify
- `cd <tests.repo>/tests/e2e-playwright && npx tsc --noEmit -p .` passes.
- Fill `WS/qa/e2e.env`, then run the example spec against the running app:
  `RUN_DIR=<WS>/run-setup SPEC_DIR=specs/_example npx playwright test` — it must open the app with the configured device.
- DB: `docker compose -f qa/docker-compose.db.yml up -d --wait`, then a `SELECT 1`-style check through `helpers/db.ts`.
- Batch/API projects: a smoke spec that triggers one batch/endpoint end to end (`specs/_smoke/`), and passes.
- `git status --short` of every repo is unchanged from step 1, except the new untracked `tests/e2e-playwright/` in `tests.repo`.
  Tell the dev to review and commit `tests/e2e-playwright/` (never commit for them unless asked).
- Tell the dev: what was generated, what is still empty in `.env`, Cloudflare Access must be set up once (README), and
  next step `/dev2-workflow:spec-analyze` (or `/dev2-workflow:qa-flow <feature>`).

## 5. Optional: share as a profile
If this project's auth/bridge pattern will repeat for other projects of the same client, offer to copy `qa/profile.md`,
the helpers, `env.example`, checklist and config into `PLUGIN/profiles/<name>/` as a pull request to the plugin repo
(the dev decides; never push without asking).
