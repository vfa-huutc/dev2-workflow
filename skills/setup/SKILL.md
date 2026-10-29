---
name: setup
description: Set up dev2-workflow for the project repo it is run in - inspects the codebase, asks the dev only what the code can't answer (every item covered; values taken from the code, one confirmation table), and generates dev2-workflow.config.json, qa/profile.md, auth/DB helpers, local DB compose and the common-case checklist. Run once per project (re-run to update). Engine tracking (task.json per feature) is opt-in with --engine; a documents-only task is an option, not the default. Use when the user says setup / init dev2-workflow for this project.
---

# setup

Read `PLUGIN/docs/conventions.md` (skip if already in context this session) first (PLUGIN = two directories above this skill's base directory).
Run it from a project repo. WS = the workspace outside git (see conventions; default `<repo parent>/dev2-workspace/<repo-name>/`,
confirm with the dev). The only repo write is the Playwright package `<tests.repo>/tests/e2e-playwright/` (see `PLUGIN/docs/tests-in-repo.md`). Re-running is safe: show a diff and ask before overwriting any file.
Record `git status --short` of every repo involved now; it must be the same at the end of setup.

**Engine tracking (opt-in).** `setup --engine`, or `engine: true` in the config, puts every feature under the task
engine (`PLUGIN/docs/local-workflow.md`): per feature `uv run PLUGIN/scripts/workflow_cli.py --workspace WS/qa/<feature>
init <feature> --goal <analyze|cases|verify|change>` (default mode `managed-local`, the runtime this setup prepares);
`status.py next` then routes from the engine's revision-bound records. Without it the flow runs on `status.json` alone,
exactly as before. **Documents-only** is an option of that engine (`init … --mode documents-only`: spec, questions,
cases, audit and local exports with no DB / app / browser), never the default. Already initialized → `resume`; never
overwrite task state. Plugin scripts run with `uv run`: the first run of one fetches its declared Python dependency
(openpyxl) into uv's cache — one-time, needs network — and nothing is installed into the project; on a machine that
must stay offline, warm the cache once, then use `uv run --offline …`.

## 1. Inspect (read-only, report findings before asking anything)
Start with **one** command over every repo involved — it answers most of the list below in seconds:
`uv run PLUGIN/scripts/detect.py <repo> [<repo> …] --json WS/qa/detect.json`
(stack and commands, Node version sources, DB driver / ORM, AWS clients, env key names grouped by what make_env will do,
CORS/origin keys, ports with a bind test, compose services, build tsconfig include, lint/test runners, CI steps,
existing e2e). It reads key NAMES only and never prints values: hosts found in config values or source appear as
`<redacted host N>` with scheme, port, count and file. Then read only what it cannot tell: the auth/entry code,
device guards, and the feature's own files.
A port it reports `BUSY`, `privileged` or `invalid` must be changed in the overrides before anything starts; `unknown`
means the bind test could not run (sandbox) — check the port by hand.
Its **Gaps** list is what it could not settle: work through **every** line (read the code it points at) and record
the outcome in the confirmation table — an env key read in code but in no env file goes into the overrides with a local
or dead value (else the code's default, maybe a real URL, is used); a hard-coded host is either never reached by the
feature or gets a local stub; "always by hand" items are never skipped. Unchecked gaps = setup is not done.
Look across the current repo and sibling repos the dev names (FE/BE often live in separate repos):
- **Stack**: `package.json` / `composer.json` / `go.mod` / `pom.xml`…; FE framework, dev command and port (vite/next/nuxt config), BE start command and port.
- **DB**: driver deps (`mssql`, `mysql2`, `pg`, `prisma`, `typeorm`, `sequelize`), ORM/DB config, `docker-compose*.yml` DB services, migrations/seed folders.
- **Auth / entry**: how a user gets in (login form, token header, signed URL params, SSO, webview params); grep router guards, axios/apollo interceptors, auth guards in BE.
- **Device**: mobile-only guards / user-agent checks / webview bridges (custom URL schemes, `webkit.messageHandlers`, `window.Android…`).
- **Existing tests**: Cypress/Playwright/Jest e2e — reuse their auth/seed helpers as the source of truth.
- **Existing manual test cases / specs** in the repo or paths the dev gives (for the checklist and the Excel template).
- **Known profile**: if it matches a `PLUGIN/profiles/<name>/profile.md` (same auth/entry mechanism, bridge, error conventions), propose that profile.

**One mode: complete and fast.** Setup always covers every item below and every file in step 3 — nothing is skipped —
but it does not ask what it can work out: each item gets the value found in step 1, else the recommended default.
Ask only what the code cannot answer at all (local DB source, client language when no client file exists), in as few prompts as possible
(up to 4 questions per prompt). Then show **one** table of every decided value with where it came from (file:line or
"default") and let the dev correct any of them in a single reply before generating. The dev's code-change rules do not
apply to setup's files — see conventions, "User rules written for code changes"; offer the CLAUDE.md note once if such a
rule slowed setup down. A project that only needs documents (no app to run) skips the DB/browser/batch items with an
explicit reason and uses the engine's documents-only mode.

## 2. Items to decide (from the code first; ask only the unanswerable ones)
- Project display name (Cover sheet), and which repos are FE / BE.
- **Client language** and the languages of client-facing files (Q&A, test case headers), e.g. `ja` + `en`, `en`, `vi`.
- **Spec deletion marks** beyond strikethrough (`spec_hints`): run `uv run PLUGIN/scripts/spec_diff.py <a client spec> --hints
  grey-fill,white-text` and ask the dev what the grey / white items it lists mean (removed, not required, or only
  styling). A meaning → set the hints and write it, with where it applies, in `qa/profile.md` "Spec reading"; only styling → `[]`.
- **Local DB source**: a dev dump (where from, e.g. a cloud backup; format `.bak` / `.sql(.gz)` / `pg_dump`; max age, default 7 days)
  or **migrate** (the command that builds the schema + base seed from scratch).
- **Batches** (if the project has them): the command to run one batch locally, input/output folders, log location.
- Test accounts / how to obtain valid credentials or tokens **locally** (never production credentials; never staging).
- Anything external the app calls that needs a dummy/stub (lambda URLs, payment, SMS…).
- Cloudflare Pages project name (default `qa-report-<project-slug>`) — **one per client project**, shared by every feature
  and run (each run deploys as a branch inside it), so one report password covers them all; VFA account id is `68ade6e915535e84a24015c51b90317b`
  unless the dev says otherwise.
- Test case Excel template: plugin default (`templates/Testcase_template.xlsx`, VFA team layout) or the client's/project's
  own file. Own file → inspect it and write `qa/testcase-layout.json` (shape: `uv run PLUGIN/scripts/tc_xlsx.py layout`):
  template sheet, header/first row, column per field, id + trace columns (pick unused columns and hide them), result
  columns per round, and the status words the sheet uses. If it has a good filled example sheet, set it as `testcase_reference`:
  a copy cut down to two or three example sheets of different features, without environment sheets (URLs, accounts,
  PINs), so generation learns the wording without copying old cases of the feature it writes.
  Default template + non-Japanese client → `tc_xlsx.py relabel PLUGIN/templates/Testcase_template.xlsx qa/Testcase_template.xlsx --lang <docs>`
  and set `testcase_template` to the result.

## 3. Generate in WS (never in a repo)
- Register WS: add `"<repo abs path>": "<WS abs path>"` to `~/.dev2-workflow/projects.json` (one entry per repo involved).
- `repos` in config hold **absolute** repo paths. Copy the stack scripts from `PLUGIN/templates/stack/` (they read the config;
  edit only what the project needs):
  - `start-app.sh` → `WS/qa/` — `qa/start-app.sh <name>` boots `start_apps.<name>` (cd repo, load its local env, project
    Node, fake clock, log to `WS/qa/run-<name>.log`, restore files the app regenerates on boot);
  - migrate source, by stack: **Node + TypeORM** → `migrate-typeorm.sh` as `WS/qa/migrate.sh`, `sync-schema.ts` →
    `WS/qa/db/` (schema from the entities); **an app with its own migrate/seed commands** (Go, Rails, Laravel, Prisma,
    Django…) → `migrate-cmds.sh` as `WS/qa/migrate.sh` + `db.migrate_cmds` in config + the engine's
    `PLUGIN/templates/db/<type>/docker-compose.yml` as `WS/qa/docker-compose.db.yml` (fill `<project-slug>`);
  - `localstack-init.cjs` → `WS/qa/db/` only if the app uses AWS (buckets, SES, Secrets Manager, SSM from `parameters.json`);
  - `make_env.py` builds each `WS/qa/<app>.local.env` from `WS/qa/<app>.overrides.env`; it is self-contained (stdlib
    only), so run it from `PLUGIN/templates/stack/` or from a copy in `WS/qa/` — both work, no plugin import needed;
  - **which DB container**: SQL Server and LocalStack are heavy, so they run once per machine in the **shared stack**
    (`docker-compose.yml`, `mssql.conf`, `stack-certs.sh`, `stack.env.example` → `<WS parent>/_stack/`, skip if it
    exists; fill `stack.env` (chmod 600), run `stack-certs.sh`; each project uses its own databases on it). Every other
    engine (Postgres, MySQL, Redis…) gets the project's own compose project `qa-<project-slug>` in
    `WS/qa/docker-compose.db.yml` (ports bound to 127.0.0.1, free ports chosen so nothing clashes — check a port with a
    bind test, `python3 -c "import socket;socket.socket().bind(('127.0.0.1',PORT))"`; `lsof` misses ports held by launchd). Never reuse a
    container the dev runs for development (e.g. their own `*-dev` DB).
- Local app configuration: variable names come from step 1 (`detect.py` reads key NAMES only and never prints values,
  also over `.env*` / `*.tfvars`), approved example/schema files or redacted user input; never dump environment values
  or copy a real value by hand. The user supplies isolated runtime values.
  Apps that keep endpoints in config files (.NET `appsettings*.json`, Spring `application*.yml|properties`) also pass
  those files to `make_env.py --config`: their keys are neutralised through the env vars that override them (key names
  only, never values), and every DB connection key it warns about goes into the overrides.
  Point DBs/storage/mail at the local stack,
  disable notifications (check how the code treats an empty value — empty may mean "use defaults"), and add
  `HTTP_PROXY/HTTPS_PROXY=http://127.0.0.1:9` + `NO_PROXY` for local hosts. Quote values with spaces so the file can be `source`d.
  Neutralising also empties the BE's CORS allow-list (e.g. Nest `enableCors({origin: [process.env.*_DOMAIN]})`, an
  `ALLOWED_ORIGINS` list in Go/Express): override the
  FE's entry with the local FE origin (e.g. `<FE>_DOMAIN=http://127.0.0.1:<fe port>`), or the UI fails with a generic error.
- Cloud services the app calls (S3, SES, Secrets Manager, queues…): run them in LocalStack (pinned image) and point the SDK at it
  via `AWS_ENDPOINT_URL*` env (no code change); seed buckets/identities/secrets in a `WS/qa/db/*-init` script.
- `dev2-workflow.config.json` — start from `PLUGIN/templates/project/dev2-workflow.config.json` (a known profile's own config if it has one):
  `project, profile, engine (true = task engine per feature, default false), language{client, docs}, spec_hints, repos, start_apps{<name>{repo, env, cmd, port, health, restore[], clock, node}},
  app_url, health_urls, browser{device, viewport, user_agent, locale, timezone}, db{type, source, compose, container, name,
  restore | migrate, app_env, config_module, node, dump_hint, max_age_days}, tests{repo, dir}, testcase_template, testcase_layout, testcase_reference, batch{run, input_dir, output_dir, logs} | null,
  cloudflare{account_id, pages_project}, profile_settings{}`.
- **Tests package in the repo**: `tests.repo` = the repo whose behaviour the tests verify (UI → FE repo, batch/API → BE repo;
  a feature with both UI and API cases → the FE repo, API cases use Playwright `request` against the BE),
  `tests.dir` = `tests/e2e-playwright` (a dedicated name, so it never collides with a project's existing `e2e/`, `test/` or `tests-e2e/`; if even that exists, ask). Copy `PLUGIN/templates/playwright/` → `<tests.repo>/tests/e2e-playwright/`
  (skip if it exists — reuse a teammate's committed one), write `tests/e2e-playwright/e2e.config.json` `browser`.
  Check already available dependencies/browser; missing ones block this capability and are reported for the user to
  prepare, not installed automatically. `templates/aws/s3.ts` additionally requires `@aws-sdk/client-s3`.
  User-owned runtime configuration stays in WS; do not read secret values.
- **Tooling check** (tests-in-repo rule 3): confirm the repo's unit-test runner, **build** (the tsconfig `include` that
  `next build` / `tsc` / `vite build` type-checks — `**/*.ts` takes the tests too and breaks CI, where the tests'
  `node_modules` do not exist), lint and CI will not pick up
  `tests/e2e-playwright/` (list test files with the runner, e.g. `./node_modules/.bin/jest --listTests | grep e2e-playwright/` must be empty; lint: `eslint` globs too). If one would, show the
  smallest exclude change and ask; never edit repo config silently.
- **DB**:
  - `mssql` / `mysql` / `postgres` (built in): the DB container follows "which DB container" above (mssql → shared
    stack; mysql / postgres → the project's own `WS/qa/docker-compose.db.yml` from `PLUGIN/templates/db/<type>/docker-compose.yml`,
    image tag = the project's DB version), `db.ts` → `<tests.repo>/tests/e2e-playwright/helpers/db.ts`,
    declare dependencies from `PLUGIN/templates/db/<type>/deps.txt` without installing them; dump source → `db.restore = "builtin:<type>"`.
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
  - *TLS to the local DB*: a self-signed server cert is rejected by drivers with encrypt=true. The shared stack mounts the
    `localhost` cert from `stack-certs.sh`; trust it for the app process only (`NODE_EXTRA_CA_CERTS=<stack>/certs/mssql.pem`)
    — never the system store. (A code flag like `trustServerCertificate: NODE_ENV==='x'` is an option only if that
    `NODE_ENV` changes nothing else — check every use first.)
  - *Reference data the code needs* (holiday calendars — check every table the date service reads —, master codes) is
    seeded by the tests' `reset()` helper.
  - *"Now"-dependent logic* (batch dates, cutoffs, business days): preload `PLUGIN/templates/clock/fake-clock.cjs` in the
    app start script (`NODE_OPTIONS=--require …`, `QA_CLOCK_FILE=WS/qa/clock.json`) and copy `templates/clock/clock.ts` into
    the test helpers (`setClock()`); no app code change. DB-side clocks (GETDATE) are not covered — note where used.
  - *Datetimes*: the test DB helper must use the same UTC setting as the app's driver (TypeORM mssql: useUTC false) and the
    e2e env must set the app's `TZ`; send Date params as datetime2. Otherwise every seeded time is shifted.
  - *After a branch switch* verify the prepared dependencies match the lockfile; report missing prerequisites before booting.
  - *Dead proxy side effects*: build-time downloads fail (e.g. `next/font/google` falls back to a system font — harmless,
    note it); a missing module/package cache is a prerequisite for the user to prepare, not a reason to download
    automatically. Distinguish dependency traffic from app traffic when reviewing an authorized runtime.
  - *Apps that migrate/seed on boot*: still run `qa/migrate.sh` before the app so the schema exists when tests seed.
  - *Node version*: run each app (and the schema sync) with the Node the project declares (`engines`, `.nvmrc`, Dockerfile,
    CI) — set `"node": "24"` per app / for `db` in the config; the stack scripts put `~/.nvm/versions/node/v24.*/bin` first
    in PATH. A newer Node breaks old transitive deps (pilot: Node 26 removed SlowBuffer → mssql could not even load).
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
  write one with the same sections: Spec reading (deletion/change marks beyond strikethrough), Auth, Extra checkpoints, Native bridge (or "none"), Error conventions, Test case style,
  Q&A language rules, Data (main tables, seed approach), Reset hooks (state outside the DB a test must clear, with the
  command — e.g. `docker exec qa-<slug>-redis redis-cli FLUSHDB` for rate limits), Things that cannot be automated.
- `qa/common-cases.md` — known profile → its checklist; otherwise `PLUGIN/templates/project/common-cases.md` filled from
  the patterns that repeat in the existing manual test cases (ask for the file) and the spec's common error rules.
- Run the stack once and grep the app log for outbound hosts; any internet call → neutralise its env key and re-run.

## 4. Verify
- `cd <tests.repo>/tests/e2e-playwright && ./node_modules/.bin/tsc --noEmit -p .` passes.
- Fill `WS/qa/e2e.env`, then run the example spec against the running app:
  `RUN_DIR=<WS>/run-setup SPEC_DIR=specs/_example ./node_modules/.bin/playwright test` — it must open the app with the configured device.
- DB: `qa/migrate.sh` (migrate source) or the shared stack `up -d --wait` + restore (dump source), then a `SELECT 1`-style check through `helpers/db.ts`.
- Batch/API projects: a smoke spec that triggers one batch/endpoint end to end (`specs/_smoke/`), and passes.
- `git status --short` of every repo is unchanged from step 1, except the new untracked `tests/e2e-playwright/` in `tests.repo`.
  Tell the dev to review and commit `tests/e2e-playwright/` (never commit for them unless asked).
- Tell the dev: what was generated, what is still empty in `.env`, the report password must be set once (README "Report password (Basic Auth)"), and
  next step `/dev2-workflow:spec-analyze` (or `/dev2-workflow:qa-flow <feature>`).

## 5. Optional: share as a profile
If this project's auth/bridge pattern will repeat for other projects of the same client, offer to copy `qa/profile.md`,
the helpers, `env.example`, checklist and config into `PLUGIN/profiles/<name>/` as a pull request to the plugin repo
(the dev decides; never push without asking).
