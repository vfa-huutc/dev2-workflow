# dev2-workflow Plugin — Design

> Historical pilot design, retained for rationale and legacy integration details. The current executable contract is
> [local-workflow.md](local-workflow.md), with shared skill rules in [conventions.md](conventions.md). In particular,
> the task engine is opt-in per project (`engine: true`): `task.json` then binds approvals to revisions, and local
> completion is independent of publication. Later-phase ideas below are not proof of runtime support.

Date: 2026-10-20 · Owner: HuuTC

## 1. Purpose (why)

The team receives specs from Japanese clients (multi-sheet, multi-version Excel, e.g. `ROBO BATCH_PHASE 2_20260804.xlsx`) and today does everything by hand: read spec → ask client → write Excel test cases (format of `Test_case_Robo Ad [App].xlsx`) → test manually → fill in results. Goal: **one Claude Code workflow reused for every future feature/project**, each step handled by an agent, humans only approve at checkpoints.

Success = for a new spec, a developer runs the workflow and gets: a Q&A file to send to the client, a test case Excel in the team's format, tests executed automatically against a local DB, an HTML report with evidence on Cloudflare (viewable only by `@vitalify.asia`), and the test case Excel filled with results.

**Pilot success criteria (RoboAdvisor UI)** — measured against the existing manual test case file:
- Time from spec to approved test cases vs manual.
- Coverage: generated + audited cases cover every case in the existing manual file for the same screens (or explain why not).
- Defects found by audit/automation that the manual round missed.
- No OK result later found wrong by human review.

**Plugin regression eval.** The manual RoboAdvisor test case file is the golden set. After any change to the plugin's prompts/skills, re-run `/testcase-gen` + `/testcase-audit` on the same spec and report matched / missing / extra cases vs the golden set, so plugin quality changes are measured, not guessed.

## 2. Goals / Non-goals / Anti-goals

**Goals**
- Works for any project (RoboAdvisor, PublicService, Creka, future ones). Nothing project-specific hardcoded in the plugin.
- Supports 3 feature types: **UI** (webview screens), **API**, **Batch** (DIR/HULFT files, DB).
- Final output is still Excel in the team's existing format — team and client keep their habits.
- Resumable: each step reads the previous step's output from disk, so any step can be re-run.

**Non-goals**
- No testing against staging or the client's real DB. Local docker DB only.
- The plugin does not send the Q&A file to the client (a human does).
- Does not replace existing CI in project repos.

**Anti-goals (failure even if it "works")**
- Test case agent invents behavior not in the spec without marking it as an assumption.
- Report says Pass without evidence proving it.
- Automation runs on a stale / unknown-origin DB → results can't be reconciled.
- Report reachable by anyone outside `@vitalify.asia`.
- Report deployed to a Cloudflare account other than the VFA org account.

## 3. Shape

- **Separate repo** `dev2-workflow`, packaged as a **Claude Code plugin**; any team member installs it and uses it in any project repo.
- The plugin exposes slash commands (one skill/agent each):

| Command | What it does | Input | Output |
|---|---|---|---|
| `/dm-plan` | *(Added)* Step 0 for the DM, before any spec exists: the DM drops chats, emails, minutes, client docs and designs into `plans/<slug>/knowledge-base/`; one reader per source extracts asks / decisions / open points with quotes; the merge flags conflicts and second-hand items, restates the client's goal (checkpoint P0), and writes a plan (features with scope, dependencies, size; decisions; risks; missing info). Client questions use the Q&A format. Approved features hand off to `/spec-analyze` as `specs/F-nn.md`. | knowledge-base files | `plan.md`, `QA_<slug>.xlsx`, `specs/F-nn.md` |
| `/spec-analyze` | Read spec, pick the right sheets/versions, summarize each function/batch: flow, DB tables, error codes, branching conditions. Classify as UI/API/Batch. Detects sheets containing images/shapes/charts (cell text alone misses them) and asks the dev for screenshots (§4 checkpoint 0). | spec file (xlsx/pdf) | `analysis.md` |
| `/spec-diff` | When the client sends a new spec version (e.g. v1.5 → v1.6): diff against the previous version, list changed items, the test cases they impact, and new Q&A questions. Updates `analysis.md` instead of starting over. | old + new spec, `analysis.md`, test cases | `spec-diff-<ver>.md` |
| `/qa-questions` | Find unclear / contradictory / missing points, generate the Q&A file. Before writing the file, a self-review pass checks the Japanese wording (natural business Japanese, correct keigo); a PM or Japanese speaker skims it before a human sends it. On re-run after answers arrive: read answers, update `analysis.md`, fill the Impacted TC column. | `analysis.md`, spec | `QA_<feature>.xlsx` |
| `/testcase-gen` | Generate test cases in the team's Excel format. Unanswered questions → case explicitly labeled "temporary assumption (Q-xxx)". Always includes the project's common-case checklist (§8a). | `analysis.md`, Q&A, checklist | `Testcase_<feature>.xlsx` |
| `/testcase-audit` | Independent agent checks test cases vs spec — it reads **only the original spec + screenshots**, never `analysis.md`, so a wrong analysis can't propagate into the audit: missing cases (boundary, error, retry, permission…), wrong expected results, duplicates, cases not traceable to the spec, and any common-case checklist item not covered. Every finding quotes the spec; one it cannot prove goes to `## Dropped` with a reason. New recurring gaps it finds are proposed as checklist additions (dev approves); accepted defects are logged in `qa/lessons.md`, and a pattern seen in 2+ features is proposed as a script check first, a checklist line second. | test cases, spec, screenshots, checklist | `audit.md` + proposed fixes |
| `/test-run` | Prepare local environment, generate & run automation scripts, collect evidence, record results. | approved test cases | results + evidence |
| `/report-deploy` | Build HTML report, deploy to Cloudflare Pages, write results back into Excel. | results + evidence | report URL, filled Excel |
| `/qa-flow` | Chains all steps above, stopping automatically at human checkpoints. Re-running resumes from `status.json` (a client answer can take days). | spec | everything |

## 4. Human checkpoints (mandatory)

0. **During `/spec-analyze`**: for every sheet/area that contains images, shapes, flowcharts or charts (detected from the xlsx drawing parts), the agent lists them (sheet + approx. cell range) and asks the dev to take screenshots and add them to `qa/<feature>/spec/images/`. Analysis of those areas waits for the screenshots; `analysis.md` marks each one as `image: provided` or `image: missing` so nothing is silently skipped. *(Added: the dev may continue without them — missing areas then become Q&A questions, like open questions at checkpoint 1.)*
1. **After `/qa-questions`**: stop, wait for the Japanese client or PM to answer in the Q&A file. The dev may choose to continue with questions still Open (related cases carry the assumption label).
2. **After `/testcase-audit`**: a human approves test cases + audit findings before automation runs.
   *(Added for `/dm-plan`, before step 0: **P0** the DM confirms the restated client goal; **P1** the DM reviews `plan.md` and sends the Q&A to the client.)*
3. **Before `/test-run`**: the agent reminds the dev to **download the latest client DB dump (dev version) from Azure**. The agent proceeds only after the dev confirms and the agent verifies the dump file exists. Dump age is read from the backup itself (`RESTORE HEADERONLY` backup date), not the local file time; older than 7 days → warn and ask the dev to confirm *(my call, configurable)*. The backup date is recorded in the report.
4. **Before calling any API that needs a real `wolfSessionKey`**: the agent reminds the dev to set the dummy-lambda URL in env (e.g. `API_WOLF_SESSION_KEY`) and stops if it is unset.

## 5. Per-feature working folder

In the project's **workspace outside git** (originally planned inside the project repo; current layout and paths:
`docs/conventions.md` "Folder layout in WS"):

```
qa/common-cases.md      # project-level common-case checklist (§8a)
qa/<feature-slug>/
  spec/            # copy of input spec
  analysis.md
  QA_<feature>.xlsx
  Testcase_<feature>.xlsx
  audit.md
  spec-diff-<ver>.md
  trace.json           # spec item ↔ Q&A ↔ TC ↔ result
  status.json          # where /qa-flow stopped (step, waiting on what, since when)
  run-<yyyymmdd-hhmm>/   # one folder per run — gitignored (videos/traces are heavy; the deployed report is the archive)
    results.json
    evidence/<TC-No>/...
    report/              # static HTML to deploy
```

## 6. Per-project configuration

**Setup & profiles (added).** `/dev2-workflow:setup` runs once per project: it inspects the codebase (stack, DB driver,
auth/entry mechanism, mobile/webview guards, existing e2e helpers), asks the dev only what code can't answer (dump source
and format, local test credentials, stubs for external calls, Cloudflare project name), then generates
`dev2-workflow.config.json`, `qa/profile.md` (auth, extra checkpoints, native bridge, error conventions, data),
`<repo>/tests/e2e-playwright/` (committed, see docs/tests-in-repo.md) with `helpers/auth.ts` + `helpers/db.ts`, `qa/docker-compose.db.yml`, and `qa/common-cases.md`.
Skills are generic and read `qa/profile.md` for project specifics. Known client patterns live in `profiles/<name>/`
(first: `connect`); setup reuses a matching profile and can offer a new one back to the plugin repo. MSSQL, MySQL and
Postgres restores are built in (`scripts/restore_{mssql,mysql,postgres}.sh`); only engines without a built-in restore
script get a project-local helper + `qa/restore-db.sh` with the same contract, written by setup.

Each project has one config file (`dev2-workflow.config.json` in its workspace; keys listed in `skills/setup/SKILL.md`) holding project-specific parts; the plugin only reads this:
- paths to related repos (FE, BE)
- how to start the local environment (BE docker-compose, FE start command)
- how to restore the DB dump into the container (DB type: currently MSSQL 2022)
- endpoint / method for the encrypt API to generate `id80` and obtain `wolfSessionKey`
- paths to the test case Excel template and Q&A template
- Cloudflare: VFA org `account_id` and Pages project name

## 7. Q&A file format (decided)

Excel, 1 file per feature, 1 row per question. Columns:

| Column | Content |
|---|---|
| No. | Q-001… |
| 対象 / Target | sheet, batch or screen + version |
| 参照箇所 / Spec ref | sheet + cell/row in the spec |
| 分類 / Type | Unclear / Contradiction / Missing / Confirm assumption |
| 質問 / Question | Japanese + one English line |
| 当方の想定 / Our assumption | team's tentative interpretation |
| 優先度 / Priority | High (blocks test case writing) / Mid / Low |
| 回答 / Answer | filled by client/PM |
| 回答者・回答日 | answerer + date |
| ステータス / Status | Open / Answered / Closed |
| 影響TC / Impacted TC | filled by agent after reading answers |

## 8. Test case format (from existing template)

**Template file.** The plugin ships `templates/Testcase_template.xlsx`, a cleaned copy of `Test_case_Robo Ad [App].xlsx`:
- **Keep**: `Cover` (project-specific values replaced by placeholders); a blank `_TEMPLATE` sheet (header rows 1–3 + column styles/widths/merges copied from `(NEW) Testcase_Contract + First Buy`), which `/testcase-gen` duplicates per feature; `Feedback list` (headers only: FB type / Task / Ticket / PIC / Fix status / Retest status).
- **Keep as reference (read-only examples for the agent)**: `(NEW) Testcase_Contract + First Buy` (latest format; process/step/API-heavy) and `Testcase_Additional Buy` (screen flow + common parameter errors). 1ST/2ND TEST result columns cleared so they read as examples, not results.
- **Delete**: hidden/OLD sheets (`Testcase_Contract + First Buy v`, `(OLD)…`, `OLDTestcase_Admin…`), all other feature sheets, scratch sheets `Sheet2/4/9` (test data / SQL), and `Refer info` — it holds environment URLs and a PIN and must not live in the plugin repo (that kind of info goes in the project's local config/env).
- `User cases` (UC-xxx list with conditions + sample data) *(my call)*: kept as an optional sheet; `/testcase-gen` may fill it as an intermediate layer between spec items and test cases.

Follows the `(NEW) Testcase_...` sheets in `Test_case_Robo Ad [App].xlsx`: a Cover sheet, one sheet per feature; Summary header (Test runs/Pass/Fail/NT/Not yet); columns `No. | 大項目 Large item | 中項目 Medium item | 小項目 Small item | 条件 Pre-condition | データ Data | ステップ Step | 期待される返却結果 Expected result`, then 1ST TEST / 2ND TEST blocks (確認日 Test date, 確認者 Tester, 比較結果 Test result, Note). Result values: OK / NG / Pending / Not test. The agent produces the file by **copying the template and filling it**, preserving styles/merged cells — never re-building the format.

Each case has a **stable id** `TC-<feature>-<nnnn>` in a hidden column; re-generation (or `/spec-diff`) only adds/updates/marks-obsolete cases and never renumbers, so `trace.json`, Q&A Impacted TC and past results stay valid. Each case also carries (in Note or a hidden column) a trace to the spec (sheet + location) and the Q&A id if based on an assumption.

**Traceability.** `/spec-analyze` gives every spec item a stable id (e.g. `S-<sheet>-<n>`). `trace.json` links spec item → Q&A ids → TC Nos → latest result. The report shows **coverage**: spec items with no test case, items covered only by assumption-based cases, and items whose cases are all `Not test`.

**Auto vs manual results.** The agent owns the Excel until the whole flow is done; only then it is handed to humans for review and fixes, so there is no concurrent editing. When re-running on a file humans have already filled (e.g. 2ND TEST round), the agent writes Tester = `Auto` and **never overwrites a cell a human has filled**. Cases it records as `Not test` stay open for manual testing.

## 8a. Common-case checklist (per project)

`qa/common-cases.md` lists the cases every feature in the project must have, seeded from the existing test case file — e.g. for RoboAdvisor: id80 missing / empty / length ≠ 80 / decrypt fails / issued > 48h ago, wolfSessionKey missing / empty, error screen + error log for `CO-990`/`CO-991`/`CO-994`, token retry ×3. `/testcase-gen` expands it per screen/process; `/testcase-audit` checks it is fully covered. Gaps found by audit that recur are proposed as new checklist items; the dev approves before they are added, so the checklist grows with use.

## 9. Automation

- **Environment**: fully local — docker DB (restored from the Azure dump), BE running locally against that DB, FE running locally. Encrypt API called locally.
- **Pilot stack**: RoboAdvisor FE + `PublicService_BE` (`robo-advisor` module, MSSQL). The BE compose has no DB service, so the plugin ships `templates/db/mssql/docker-compose.yml` (`mcr.microsoft.com/mssql/server:2022-latest`, same as PublicService_FE e2e CI; now run once per machine in the shared stack `templates/stack/`).
- **Dump format** *(my call)*: SQL Server `.bak`, restored by `scripts/restore_mssql.sh` (MOVE via FILELISTONLY; backup date read from `msdb` after restore). `.bacpac` not supported yet.
- **Runner**: **Playwright** (`@playwright/test`, TypeScript). Chosen over Cypress because it records **video per test** (Cypress records per spec file), produces **trace files** (steps, DOM snapshots, network, console) usable as evidence, has built-in mobile device emulation and an API `request` fixture, and can run SQL directly from Node. Config: mobile device profile (e.g. iPhone, ~375x812, mobile UA to pass RoboAdvisor's mobile-only guard), `video: 'on'`, `trace: 'on'`, `screenshot: 'on'`. Port the useful bits of the existing Cypress setup in `PublicService_FE/cypress` as plain helpers: `generateAuthParam()` (encrypt API call) and MSSQL seed helpers (`mssql` driver). Existing Cypress suites in `PublicService_FE`/`Creka_FE` stay untouched. The plugin ships this skeleton as a template and installs it as `<repo>/tests/e2e-playwright/` (committed with the code; specs `tests/e2e-playwright/specs/<feature>/*.pw.ts`, never `*.spec.ts`) — see docs/tests-in-repo.md. `tests/e2e-playwright/` has its **own `package.json`** so Playwright never touches the app's dependencies. Not wired into the repo's existing CI *(my call)*.
- **Per type**:
  - UI: Playwright opens the app with the mobile device profile; generate a valid `id80` via the encrypt API, then error variants (missing, empty, 79/81 chars, tampered, older than 48h). Evidence: video + trace + final screenshot + DB before/after.
  - API: Playwright `request` fixture. Evidence: request/response + DB before/after.
  - Batch: test runs the batch from Node (child process / docker exec), places input files, reads output files + logs. Evidence: input/output files, logs, DB before/after.
- **DB per run** *(my call)*: every `run-<ts>` restores the dump fresh into the container, then seeds test data on top. No cleanup against dump rows is needed because the next run restores again.
- **Auth params**: locally `wolfSessionKey` may be any value. APIs that need a real one go through a **dummy lambda** whose URL the dev sets in env (see checkpoint 4). `id80` comes from the encrypt API; the plaintext layout (where branch/account/timestamp sit) is derived by the agent from the BE decrypt code in `PublicService_BE` `robo-advisor` module, to build variants like tampered / older-than-48h.
- Per case: seed data → run → query DB to compare with Expected → record OK/NG + actual.
- **Selectors & routes**: the script-writing agent reads the FE code (router, the screen's `.vue` files) to find routes and element selectors for steps like "Tap [追加購入]". If it can't locate an element with confidence → `Not test` + reason, never a guessed selector.
- **Every Expected line must be asserted.** The test case's Expected result is split into atomic expectations (e.g. "error screen displayed", "message = エラーが発生しました…", "no button", "error log CO-990 recorded"). Each generated script carries a mapping `expectation → assertion(s)`; a script with an unmapped expectation cannot be marked OK (it becomes `Not test` with the reason "expectation not automatable: …").
- **Expectation verifier.** After the run, a separate agent (not the one that wrote the script) checks each OK case: it reads the Expected text and the evidence (final screenshot, DB diff, response, log) and confirms every expectation is visibly satisfied. Disagreement → case downgraded to `Pending` with the reason, for human review. Only cases passing both the assertions and the verifier are written as OK.
- **Flaky guard**: every NG case is re-run once automatically. NG twice → `NG`; NG then OK → `Flaky` (shown separately in the report, both runs' evidence kept). Never reported to the client as NG without the second run.
- **Native bridge**: RoboAdvisor runs inside a native webview and calls native via `communicateWebviewNative`. Tests inject a stub for the bridge and record the calls made (call = evidence). Flows that truly need the native app → `Not test` + reason.
- Cases that can't be automated (e.g. need the real native app, need server logs that aren't accessible) → record `Not test` + reason, never guess.

## 10. Report & deploy

- Static HTML: Pass/Fail/NT/Flaky totals per feature; spec coverage from `trace.json`; status filter chips and a search over id / case / note / Expected (both filter the table and the details; the URL keeps the filter); drill-down per case: steps, expected, actual, evidence (inline video, images, JSON, DB diff). Records the DB dump date and the FE/BE commits tested.
- Write results back into the test case Excel (1ST or 2ND TEST block, chosen at run time).
- **Who deploys**: the developer running the workflow. Devs already have Cloudflare permissions.
- **How**: `wrangler pages deploy` (or Cloudflare CLI) **under the VFA org account only**. Before deploying, the agent runs `wrangler whoami` and checks the active account matches the VFA `account_id` from config; on mismatch it stops and tells the dev to switch account — never deploys to a personal account. Each run gets its own preview URL.
- **One Pages project per client project** *(my call)*; config holds its name.
- **VFA org account_id**: `68ade6e915535e84a24015c51b90317b` (confirmed by owner). Pilot Pages project: new `qa-report-roboadvisor`, created on first deploy — never reuse existing Workers in the account (e.g. `orange-cake-…`).
- **HTTP Basic Auth** protects the whole Pages project **including preview URLs** (`*.<project>.pages.dev`): a Pages Functions middleware uploaded with every deploy checks a shared user/password held in the project's Pages secrets, and denies everything if they are unset. *(Changed from Cloudflare Access: devs get no Zero Trust permission on the VFA account.)* Password setup, sharing and rotation are in the plugin README.
- **Auth self-check**: before the report goes up, a placeholder is deployed and must answer 401 without credentials and 200 with them; the report URL is checked the same way. Otherwise the agent stops and never hands out the link.
- **Size limit**: Cloudflare Pages caps files at 25 MiB; oversized videos are re-encoded (lower bitrate) and oversized traces split or linked as "available locally".
- **Evidence data**: the dump is a dev version, not production, so no masking is required.

## 11. Left to the builder

- Plugin internals (skill vs agent vs command), Excel parsing approach, HTML generation library.
- Exact schemas of `dev2-workflow.config.json` and `results.json`.
- How to pick the latest sheet/version in a spec (skip WIP/SheetN sheets) — suggestion: agent proposes a list, dev confirms during analyze.
- **Batch** (how batches run locally, DIR/HULFT folders, logs) is designed in phase 2 together with `ROBO BATCH_PHASE 2`; config gets a `batch` section then.
- Rollout order: build end-to-end first with **RoboAdvisor (UI)** since it has a test case sample and portable auth/DB helpers, then extend to Batch with `ROBO BATCH_PHASE 2`.

## 12. Later phases (not in v1)

- **Regression**: keep generated Playwright specs, re-run all of them on the next release; report highlights cases that went from OK to NG.
- **Bug drafts from NG cases**: title, repro steps, expected/actual, evidence link, ready to paste into the team's ticket system. Draft only — the agent never creates tickets.
- **Run index page** on Cloudflare: all runs per feature and date, with Pass/Fail trend.
- **Google Chat notification** with the report link after deploy (Google Chat connector needs to be authorized first).
- **Model per step**: cheaper model for Excel parsing / result filling, strongest model for spec analysis and audit.
- **Ask FE to add `data-testid`** on key buttons/screens so tests don't break on CSS/text changes (app code change — proposal to FE team only).

## 13. Multi-client generalisation (added)

Not every client is Japanese or uses the VFA Excel format, so nothing client-specific stays in skills or core templates:
- `language{client, docs}` drives Q&A languages, header labels (`tc_xlsx.py relabel`) and the review pass; on-screen text is
  always copied verbatim from the spec, never translated.
- `testcase_template` + `testcase_layout` (column map) let a project use the client's own Excel; default = VFA layout.
  Style examples (`testcase_reference`) and writing conventions live in the profile (`connect`: RoboAdvisor REF sheets).
- DB: MSSQL, MySQL, Postgres built in (restore scripts tested in docker); `db.source = dump | migrate`.
- Spec sources: Excel (script), PDF, Word, Markdown, Figma and wiki pages (connector or export).
- Test types: UI (mobile/desktop from config), API, Batch (`config.batch` + `helpers/run.ts`); Native app screens → `Not test`
  until a native runner profile is added.
