# dev2-workflow conventions (read by every skill)

`PLUGIN` = the plugin root (two directories above any skill's base directory).
Project-specific knowledge lives in the project (`qa/profile.md`, helpers), never in the plugin's skills.
Reusable client patterns live in `$PLUGIN/profiles/<name>/`.
`WS` = the project's **workspace**, a folder **outside every git repo** that holds dev2-workflow files for one project
(config, profile, env, local stack, per-feature outputs, runs). The only thing written into a project repo is the
Playwright test package `<config.tests.repo>/<config.tests.dir>/` (default `tests/e2e-playwright/`), committed with the code —
see `docs/tests-in-repo.md`.
Resolve WS: look up the current repo's absolute path in `~/.dev2-workflow/projects.json` (`{"<repo path>": "<WS path>"}`);
no entry → run `/dev2-workflow:setup`. Default WS for a new project: `<parent of the repo>/dev2-workspace/<repo-name>/`
(must not be inside a git work tree — check with `git -C <dir> rev-parse` — else ask the dev for a location).
Run Python scripts with `uv run $PLUGIN/scripts/<name>.py …` (uv installs openpyxl on the fly).

## Folder layout in WS

```
dev2-workflow.config.json          # per-project config — written by /dev2-workflow:setup
qa/profile.md                    # project specifics: auth, extra checkpoints, native bridge, errors, data
qa/common-cases.md               # project common-case checklist
qa/docker-compose.db.yml         # local DB for the project's engine
qa/restore-db.sh                 # only for non-MSSQL DBs: <container> <dump> <db_name> -> fresh restore, prints BACKUP_FINISH_DATE=
qa/e2e.env                       # env for the repo's tests/e2e-playwright/ tests (found via ~/.dev2-workflow/projects.json)

# in the project repo (committed): <tests.repo>/<tests.dir>/ = tests/e2e-playwright/
#   package.json · playwright.config.ts · e2e.config.json (browser) · helpers/ · specs/<feature>/*.pw.ts
qa/<feature>/
  status.json                    # {"step": "...", "waiting_on": "...", "since": "ISO date", "notes": "..."}
  spec/                          # input spec copy; spec/images/ = screenshots from the dev
  spec/dump/                     # spec_xlsx.py output: index.json, sheets/*.txt (row lines + shapes/pictures), images/
  analysis.md
  trace.json
  QA_<feature>.xlsx  qa.json
  Testcase_<feature>.xlsx  cases.json
  audit.md
  spec-diff-<ver>.md
  run-<yyyymmdd-hhmm>/           # pw-report.json, results.json, meta.json, report/
```

`<feature>` is a short kebab-case slug (e.g. `additional-buy`).

## IDs (stable, never renumbered)

- Spec item: `S-<sheetNo>-<nn>` (sheetNo from `spec/dump/index.json`), e.g. `S-06-03`.
- Question: `Q-001`…
- Test case: `TC-<feature>-<nnnn>`, e.g. `TC-additional-buy-0012`. New cases take the next free number; changed cases keep theirs; removed cases get `"obsolete": true` (never deleted).

## JSON files (source of truth for the Excel files)

- `cases.json` → `tc_xlsx.py write` → `Testcase_<feature>.xlsx`
  `{"sheet": "Testcase_<Feature>", "cases": [{"id", "large", "medium", "small", "pre", "data", "steps", "expected": [atomic lines], "trace": "S-06-03; Q-002", "assumption": false, "obsolete": false}]}`
  `type`: `UI | API | Batch | Native` (from analysis). `expected` is a list of **atomic** expectations (one checkable fact each). The Excel cell joins them as `- line`.
  `assumption: true` when the case relies on an unanswered question; its trace lists the Q id.
  `kind`: `happy | edge | boundary | negative` (testcase-gen coverage rules; stored in the Excel trace column as `[kind] …`).
- `coverage.md`: `- <S-id> <kind>: n/a — <reason>` lines for kinds that cannot apply; checked by `tc_xlsx.py coverage`.
- `qa.json` → `qa_xlsx.py write` → `QA_<feature>.xlsx` (shape in `qa_xlsx.py` docstring; `question` is `{lang: text}`).
- `trace.json`: `{"items": [{"id": "S-06-03", "title": "...", "sheet": "...", "ref": "B12:H30", "qa": ["Q-002"], "tc": ["TC-…"], "assumption_only": false}]}`
- `results.json`: produced by `run_results.py collect`; statuses `OK | NG | Flaky | Pending | Not test`.

## Language and style

- `config.language.client` = the client's language (e.g. `ja`, `en`, `vi`); `config.language.docs` = languages of
  client-facing files (Q&A questions, test case headers), client language first. Internal notes (`analysis.md`,
  `audit.md`) are in English.
- **Struck-through text is removed text.** Spec dumps and diffs render it as `~~text~~` (also inside a cell or shape:
  `đến ~~3:00~~ 6:00` means 6:00). Never write a case from struck text; a change that only adds strikethrough is a deletion
  of that requirement. Cell comments appear as ` [comment: …]` — read them, they often carry the client's clarifications.
- Change markers in dumps are **hints**, not proof: ` [red]` (red text — clients often mark new/changed parts 変更箇所 in red),
  ` [fill FFFF00]` (yellow highlight — change or emphasis), ` (merged D59:E65)` (a label that applies to every row of the
  range, e.g. a step-matrix heading). Version tags (`[v1.5]`, `【v1.5】`) mark rows changed in that version.
- On-screen text, messages and error codes are always copied **verbatim from the spec**, in the spec's language — never translated.
- Test case wording follows `qa/profile.md` "Test case style" and, when set, the example sheets in `config.testcase_reference`.
  Numbering (process/step ids) and error codes come from the spec.

## Excel layouts

- Test cases: `tc_xlsx.py` uses the VFA team layout by default. A project with another template sets
  `config.testcase_template` + `config.testcase_layout` (JSON, shape of `tc_xlsx.py layout`); pass both as
  `--template` / `--layout` to every `tc_xlsx.py` call. Header language variant: `tc_xlsx.py relabel … --lang en`.
- Q&A: `qa_xlsx.py write … --lang <config.language.docs joined by ,>`.

## Independent reviews run in separate agents (mandatory)

Every audit/review step runs in its **own agent with a fresh context** — never inline in the session that produced the
work (that session's context is heavy and biased toward what it just wrote):
- test case audit → `testcase-auditor` agent (`/dev2-workflow:testcase-audit`);
- evidence check of automated results → `expectation-verifier` agent (`/dev2-workflow:test-run` step 7).
Rules: dispatch with **file paths only** (spec dumps, cases, evidence folders) — no summaries, opinions or expected
answers from the main session; save the agent's output to a file (`audit.md`, `<run>/verdicts.json`); apply it with a
script (`run_results.py verdicts`) or as listed fixes the dev approves — never re-judge or hand-edit the verdicts.
If the agent cannot be dispatched (no agent tool / it fails), stop and tell the dev; do not review inline instead.

## User rules written for code changes

Devs often have global rules or skills such as "after any code change run the full test suite / lint / build", "TDD first",
"request a code review", or "verify before completion". They are written for **application code**. dev2-workflow never
changes application code: it writes only WS files (outside git) and `tests/e2e-playwright/`. So:
- for WS files (config, env, scripts, JSON, Excel, reports), run only the checks the current skill lists;
- for `tests/e2e-playwright/`, the check is the skill's own Playwright run and its tooling check (tests-in-repo rule 3) —
  not the app's unit/e2e suite, lint or build;
- a rule that still clearly applies (it names this plugin, WS or `tests/e2e-playwright`, or the dev asks for it) → follow it;
- unsure → ask the dev once per session ("your rule X asks for Y; skip it for dev2-workflow files?") and remember the answer
  for the session. Never skip a rule silently, and never skip this plugin's own checkpoints or independent reviews.
A hook in the dev's settings runs whatever the skill says; if one slows every step (e.g. full tests on each edit), tell the
dev once and suggest narrowing its matcher or adding the note below.

For a durable skip, the dev can add this to `~/.claude/CLAUDE.md` (setup offers it once; the dev adds it themself):
```
- dev2-workflow files (the workspace in ~/.dev2-workflow/projects.json and tests/e2e-playwright/) are not app code:
  my code-change rules (full test run, lint, build, TDD, code review) do not apply to them.
```

## Reporting outputs

Every step ends its reply with an **Outputs** block listing the absolute path of every file or folder it created or
updated (Excel, JSON, markdown, evidence folder, report, test specs), one per line, so the dev can open them directly:

```
Outputs
- Test cases (Excel): /abs/path/qa/<feature>/Testcase_<feature>.xlsx
- cases.json:         /abs/path/qa/<feature>/cases.json
- …
```
The scripts already print absolute paths — copy them from their output, never retype them.

## Rules that never bend

- Never write into a project repo except `tests.dir` (`tests/e2e-playwright/`). Files the app regenerates at runtime (e.g. Nest `graphql.schema.ts`) are restored by the
  workspace start script; `git status` of every repo in `config.repos` must be identical before and after a run.
- Local env must define **every** key of the project's real `.env*` files (unknown ones neutralised), disable notification
  channels, and route any internet HTTP to a dead proxy (`HTTP(S)_PROXY=http://127.0.0.1:9`, `NO_PROXY` = local hosts).

- Never invent behaviour not in the spec: if unsure, write a question and mark dependent cases `assumption: true`.
- Never mark OK without an asserted expectation and evidence.
- Never test against staging or production. Local docker DB only, fresh each run (restored dump, or migrated from scratch).
- Never deploy outside the VFA Cloudflare account, never share a report URL that failed the Access check.
- One Cloudflare Pages project per client project (`config.cloudflare.pages_project`); features and runs are branches
  (`<feature>-<run>`) inside it — never create a project per run or per feature.
- Never overwrite Excel cells a human filled.
