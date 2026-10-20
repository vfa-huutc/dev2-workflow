# tests/e2e-playwright (dev2-workflow)

Playwright tests generated from the project's test cases by dev2-workflow. Committed with the code; secrets and runs are not.

- `specs/<feature>/*.pw.ts` — one test per test case; the title starts with the stable id `TC-<feature>-<nnnn>`.
- `helpers/` — project helpers (DB, auth, batch, storage…). `e2e.config.json` — browser/device settings.
- Env: read from the dev's dev2 workspace (`~/.dev2-workflow/projects.json`), else `./.env` (copy `.env.example`).
- Run: `npm ci && npx playwright install chromium && npx playwright test` (needs the local stack running — see the workspace).
- Files are named `*.pw.ts` on purpose: the repo's unit-test runner must not pick them up.
