# Test code in the project repo

dev2-workflow splits a project's files in two places:

| Where | What | Git |
|---|---|---|
| **Project repo** `<config.tests.repo>/<config.tests.dir>/` (default `tests/e2e-playwright/`) | Playwright package: `package.json`, `playwright.config.ts`, `e2e.config.json` (browser/device), `tsconfig.json`, `helpers/`, `specs/<feature>/*.pw.ts`, `README.md`, `.env.example` | **committed** with the code |
| **Workspace** (outside git, see `docs/conventions.md`) | config, `profile.md`, checklist, local env files, local stack scripts (`migrate.sh`, `start-*.sh`, docker compose, certs), spec copies, `analysis.md`, Q&A, test case Excel, `cases.json`, `trace.json`, runs (video/trace/report) | never committed |

Why: the tests are code that must evolve with the app (regression on every release, review in PRs, reproducible at any
commit). Everything else is either a secret, a heavy artefact, or a client-facing document that already has its own home.

Default folder name `tests/e2e-playwright/` is deliberately specific: many projects already have `e2e/`, `test/e2e`,
`tests-e2e/` (Cypress, Jest e2e…). Never reuse or write into an existing test folder; if `tests/e2e-playwright/` itself exists
and was not created by dev2-workflow (no `e2e.config.json`), ask the dev for another name (`config.tests.dir`).

## Rules

1. **Only `tests.dir` is written in the repo.** No other repo file is created or changed by dev2-workflow (files the app
   regenerates at runtime are restored by the workspace start scripts).
2. **Name specs `*.pw.ts`** and set `testMatch: '**/*.pw.ts'`. Most repos run jest/vitest with a `*.spec.ts` / `*.test.ts`
   pattern from the repo root — Playwright files with those names would run (and fail) in the repo's CI.
3. **Check the repo's tooling before the first commit** (`setup` does this):
   - unit-test runner patterns (`jest.testRegex` / `testMatch` / `roots`, `vitest include`): `tests/e2e-playwright/**` must not match;
   - `tsconfig` used by the build (`include` / `exclude`): `tests/e2e-playwright/**` must not be compiled into the app;
   - lint globs and CI steps (`.github/workflows`, `.gitlab-ci.yml`): `tests/e2e-playwright/` must not break them.
   If something would pick `tests/e2e-playwright/` up, propose the smallest exclude change and let the dev decide — never edit it silently.
4. **No secrets in the repo.** `tests/e2e-playwright/.gitignore` ignores `.env`, `node_modules/`, `run-local/`, `test-results/`. Env is read
   from the dev's workspace (`<WS>/qa/e2e.env`, found via `~/.dev2-workflow/projects.json`) or `tests/e2e-playwright/.env`.
5. **Runs never land in the repo.** `RUN_DIR` is always inside the workspace.
6. **Helpers are generic over env**: anything machine-specific (URLs, passwords, buckets) comes from env, so a teammate
   with their own workspace runs the same tests.

## Commit flow

- `test-run` generates/updates `specs/<feature>/*.pw.ts` (and helpers if needed), runs them, and leaves the changes
  **uncommitted**. It reports which files changed.
- The dev reviews the diff (assertions vs the Expected column), then commits on their feature branch, e.g.
  `test(e2e): <feature> TC-<feature>-0001..0042 from dev2-workflow` — following the repo's own commit conventions.
- Re-generation keeps test titles keyed by stable TC ids, so the diff shows only changed cases.
- Obsolete cases (`obsolete: true` in `cases.json`) → their tests are deleted in the same change.

## Teammates

A teammate who clones the repo gets the tests. To run them they need the local stack: run `/dev2-workflow:setup` once in
their checkout (it reuses the committed `tests/e2e-playwright/` and only creates their workspace), or follow `tests/e2e-playwright/README.md` with `tests/e2e-playwright/.env`.

## Several repos

For FE + BE in separate repos, put the tests in the repo whose behaviour they verify (`config.tests.repo`): UI tests in the
FE repo, batch/API tests in the BE repo. One workspace still serves both.
