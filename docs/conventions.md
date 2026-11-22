# dev2-workflow conventions (read by every skill)

`PLUGIN` = the plugin root (two directories above any skill's base directory).
Read `PLUGIN/docs/local-workflow.md` for the current CLI and payload contracts. Skills orchestrate work; the core enforces
state and artifact gates. Merely reading or invoking a skill is not permission to install, log in, start a service, use
another repo, or run a real application. Honor the user's scope and secret-file policy.

## Current task contract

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
  `local-workflow.md` for impact, triage, proposal/review, retest and manual evidence intake.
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

## Legacy project integration paths

Project-specific knowledge lives in the project (`qa/profile.md`, helpers), never in the plugin's skills.
Reusable client patterns live in `$PLUGIN/profiles/<name>/`.
`WS` = the project's **workspace**, a folder **outside every git repo** that holds dev2-workflow files for one project
(config, profile, env, local stack, per-feature outputs, runs). The only thing written into a project repo is the
Playwright test package `<config.tests.repo>/<config.tests.dir>/` (default `tests/e2e-playwright/`), committed with the code —
see `docs/tests-in-repo.md` — except `/dev2-workflow:spec-to-code` (also run as qa-flow's code stage, `--code`), which
changes application code on the dev's branch.
Resolve WS: look up the current repo's absolute path in `~/.dev2-workflow/projects.json` (`{"<repo path>": "<WS path>"}`);
no entry → run `/dev2-workflow:setup`. Confirm the task workspace rather than scanning other projects. Default WS for a new project: `<parent of the repo>/dev2-workspace/<repo-name>/`
(must not be inside a git work tree — check with `git -C <dir> rev-parse` — else ask the dev for a location).
Use `uv run PLUGIN/scripts/<name>.py …`: every entry script declares its dependencies inline (`# /// script`), so uv
resolves them from its cache. That syntax is packaging, not authorization for downloads: if uv would need to fetch a
package or interpreter and the dev has not allowed that for this action, stop and explain it.

## Folder layout in WS

```
dev2-workflow.config.json          # per-project config — written by /dev2-workflow:setup
qa/profile.md                    # project specifics: auth, extra checkpoints, native bridge, errors, data
qa/common-cases.md               # project common-case checklist
qa/lessons.md                    # testcase-audit: one line per accepted defect pattern, and what it became (check / checklist / profile / rejected)
qa/plugin-requests.md            # testcase-audit: proposed script checks for the plugin, from patterns seen in 2+ features
qa/docker-compose.db.yml         # local DB for the project's engine
qa/restore-db.sh                 # only for engines without a built-in restore script: <container> <dump> <db_name> -> fresh restore, prints BACKUP_FINISH_DATE=
qa/e2e.env                       # env for the repo's tests/e2e-playwright/ tests (found via ~/.dev2-workflow/projects.json)
qa/last-dump.json                # test-run: {"path", "backup_date"} of the last restored dump, offered for reuse

# in the project repo (committed): <tests.repo>/<tests.dir>/ = tests/e2e-playwright/
#   package.json · playwright.config.ts · e2e.config.json (browser) · helpers/ · specs/<feature>/*.pw.ts
qa/<feature>/
  status.json                    # flow state — written only by status.py (see "Flow state" below); with the engine on it mirrors the pointer, never an approval source
  task.json                      # engine state (opt-in); explicit TASK root
  *.xlsx.dev2-meta.json          # revision/history sidecar of a workbook (never shipped with it)
  snapshots/                     # versioned canonical input snapshots
  artifacts/                     # finalized per-baseline cases, trace, Excel, Q&A and TS titles
  spec/                          # input spec copy; spec/images/ = screenshots from the dev
  spec/dump/                     # spec_xlsx.py output: index.json, sheets/*.txt (row lines + shapes/pictures), images/
  analysis.md
  trace.json
  QA_<feature>.xlsx  qa.json
  Testcase_<feature>.xlsx  cases.json
  audit.md
  spec-diff-<ver>.md
  run-<yyyymmdd-hhmm>/           # pw-report*.json, results.json, meta.json, verdicts*.json, fix-plan.md, notes.md, state.json, timing.json, report/
  dry-<group>/                   # test-run parallel authoring: one agent's dry runs (not a run; never read by status.py)
  code-review-<date>.md          # spec-to-code: the code-spec-reviewer's findings
plans/<slug>/                    # dm-plan (a DM with no repo uses any folder outside git as WS)
  knowledge-base/                # the DM's sources, in folders 01_meetings … 07_internal + links.md; never edited by the skill
  sources.md                     # index: nn → path, sha256, kind, author, date, internal flag
  extracts/<nn>.md  items.md  plan.md  qa.json  QA_<slug>.xlsx   # plan.md: Status line + a state per feature
  specs/F-nn.md                  # approved features, input for spec-analyze (questions cited plan:Q-nnn)
  specs/F-nn-sources/            # the knowledge-base files that F-nn quotes
golden/<case>/                   # golden-check: inputs/ (frozen feature inputs), golden.json, case.json, history.jsonl
qa/_golden-<case>/               # golden-check scratch feature, recreated every run
```

`<feature>` is a short kebab-case slug (e.g. `additional-buy`).

## IDs (stable, never renumbered)

- Spec item: `S-<sheetNo>-<nn>` (sheetNo from `spec/dump/index.json`), e.g. `S-06-03`.
- Question: `Q-001`…
- A question from a DM plan (`plans/<slug>/qa.json`) is cited `plan:Q-nnn` in a feature's files; a bare `Q-nnn` is
  always the feature's own `qa.json`, so the two never clash. The engine ignores `plan:Q-nnn` in a trace. An **open**
  plan question that the feature's cases depend on gets a mirror question in the feature's `qa.json`
  (`type: Confirm assumption`, `upstream: "plan:Q-nnn"`, question text 「計画Q&AのQ-nnnと同じ件です。そちらでご回答済みであれば記入不要です。」
  in the client's language); cases trace the mirror, so they are `assumption: true` and pass the assumptions approval.
  When the plan answer arrives, copy it into the mirror (qa-questions Mode B).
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
- `qa-answers-<date>.md` (qa-questions Mode B): one entry per processed answer: `Q-nnn`, spec items, the answer verbatim,
  `class` (`decided` = a decision to build and test · `pending` = no decision yet · `dropped` = item removed or current
  behaviour kept · `conflict` = contradicts the spec text, both quoted, a human settles it), `vs assumption`
  (`confirms | contradicts | partial`), and per impacted case an action (`update expected` / `update data` /
  `new case (kind)` / `obsolete` / `none`). One file serves the test side (testcase-gen applies the actions) and anyone
  changing code from the same answers (the classes and Q ids).
- Applied stamp: once testcase-gen applies a `spec-diff-<ver>.md` or `qa-answers-<date>.md`, the file starts with
  `Status: applied <date> — cases: TC-…, TC-…` (every case added, changed or made obsolete). That list scopes a partial
  audit and a subset test run.

## Flow state

- `status.json` is written only by `uv run PLUGIN/scripts/status.py set qa/<feature> <step> [<waiting_on>] [key=value …]`:
  it merges (other keys such as `imported`, `answers`, `run` survive), stamps `since`, keeps a `history`, and refuses a
  step / waiting_on pair the flow does not have (the list is `STATES` in the script). Never write the file by hand.
- Review and deploy belong to a **run**, not the feature: `status.py run <run> reviewed | deployed <url>` records them
  in `<run>/state.json`, bound to that run's `results.json` content — a re-run pass needs a new review and deploy.
  `deployed` is refused while OK/Flaky results have no applied verdicts, and on an engine task until `resume` says
  `close_local`/`done_local`. The feature of a run is the nearest ancestor holding `status.json` or `task.json`, so
  engine runs under `TASK/runs/` update the task's `status.json` too.
- `status.py next qa/<feature>` is the **one router** qa-flow follows: it reads the status and the files (answers not
  processed, diffs / answers not applied, cases changed since the audit, the newest full run's state and fix plan) and,
  on a feature with `task.json`, the engine's `resume` — `next` is the engine's action in the flow's vocabulary
  (`facts.engine` has the raw action, baseline, unresolved questions and changes). Its open-question count follows the
  engine's rule (`Withdrawn`/`Superseded` are resolved).
- **Round** = a result block of the test case Excel (1ST TEST, 2ND TEST …, `meta.json` `round`); a new round is a new
  full run after the devs fixed the app. **Pass** = one Playwright pass inside a run (`PW_PASS=-pass<n>`, test-run
  "Re-run pass") that re-runs some cases after test-script fixes; the run's report merges its passes. **Chunk** = one
  Playwright command of pass 1 when the dev chose to overlap writing and running (test-run step 5): it writes
  `chunks/pw-report-c<n>.json`, each case runs in exactly one chunk, and `run_results.py chunks` merges them into
  `pw-report.json` before collect.
- `<run>/timing.json` (`estimate.py`): the step 0 estimate and the phase stamps (`author` / `run` / `verify`), which
  later estimates learn from.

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
- **Spec hints** (`config.spec_hints`, opt-in per client): some clients mark removed or not-required items with a grey
  cell fill or white text instead of strikethrough. When set, every `spec_xlsx.py` / `spec_diff.py` call on a client spec
  adds `--hints <spec_hints joined by ,>`, and the dumps show ` [fill grey RRGGBB]` and `<white>…</white>`. The same greys
  also style headings, so read each one with `qa/profile.md` "Spec reading", which says what they mean for this client.
  A marked item is handled like struck text unless the profile says otherwise: no case, `n/a` in `coverage.md` with the
  reason, no question. A cell that turns grey in a new version is a requirement dropped (`obsolete` for its cases).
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
- evidence check of automated results → `expectation-verifier` agent (`/dev2-workflow:test-run` step 7);
- spec conformance of a code change → `code-spec-reviewer` agent (`/dev2-workflow:spec-to-code` step 3);
- golden set matching → `golden-matcher` agent (`/dev2-workflow:golden-check`).
Rules: dispatch with **file paths only** (spec dumps, cases, evidence folders) — no summaries, opinions or expected
answers from the main session; provide source paths and exact machine identifiers, not proposed verdicts. Save the agent's
output to a file (`audit.json` plus optional `audit.md`, `<run>/verdicts.json`); apply it with a
script (`run_results.py verdicts`) or as listed fixes the dev approves — never re-judge or hand-edit the verdicts.
If the agent cannot be dispatched (no agent tool / it fails), stop and tell the dev; do not review inline instead.
**Reviewer model**: when `config.review_model` is set (`opus` | `sonnet` | `haiku`), dispatch every agent above with that
model; unset = the session's model. Pick a model other than the one that generated the work, so the reviewer does not
share its blind spots. A change of `review_model` is a prompt change: run `/dev2-workflow:golden-check run` before and
after and keep it only if recall and audit catch do not drop. Name the reviewer model in `audit.md` and verdicts.
Do not claim dispatch compatibility or independence was tested merely because the host loaded the skill. Runtime
verdicts must use schema v2 with matching run, case and result revisions; see `agents/expectation-verifier.md`.

One exception to "never re-judge": `code-spec-reviewer` findings are suggestions about code. spec-to-code checks each
against the spec line and the code and classifies it FIX / SKIP / ASK, leaving the report file as written.

## User rules written for code changes

Devs often have global rules or skills such as "after any code change run the full test suite / lint / build", "TDD first",
"request a code review", or "verify before completion". They are written for **application code**, which only
`/dev2-workflow:spec-to-code` changes (alone or as qa-flow `--code`) — there they apply in full. Every other skill writes only WS files (outside git) and
`tests/e2e-playwright/`. So, for those:
- for WS files (config, env, scripts, JSON, Excel, reports), run only the checks the current skill lists;
- for `tests/e2e-playwright/`, the check is the skill's own Playwright run and its tooling check (tests-in-repo rule 3) —
  not the app's unit/e2e suite, lint or build;
- a rule that still clearly applies (it names this plugin, WS or `tests/e2e-playwright`, or the dev asks for it) → follow it;
- unsure → ask the dev once per session ("your rule X asks for Y; skip it for dev2-workflow files?") and remember the answer
  for the session. Never skip a rule silently, and never skip this plugin's own checkpoints or independent reviews.
- One exception, also in spec-to-code: a rule or skill that commits, pushes, opens or merges a PR on its own ("commit
  after each change", "open a PR when done") does not run on the rule alone — ask the dev first (next section).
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

- **Never commit without the dev's permission.** No `git commit`, `git push`, PR creation or merge in any repo unless
  the dev's latest message asks for it, for those changes. An OK given for an earlier commit, a dev rule or skill that
  commits by itself, or the flow reaching a step that needs committed code is not permission: stop, list the
  uncommitted files and ask. Every step leaves its repo changes uncommitted.
- Never write into a project repo except `tests.dir` (`tests/e2e-playwright/`) — and application code in
  `/dev2-workflow:spec-to-code`, left uncommitted for the dev. Files the app regenerates at runtime (e.g. Nest `graphql.schema.ts`) are restored by the
  workspace start script; `git status` of every repo in `config.repos` must be identical before and after a run.
- Never inspect secret files or dump environment values. For an authorized legacy runtime, obtain required variable names
  from approved example/schema files or redacted user input; local credentials and stubs remain user-controlled.
  Proxy variables alone do not establish isolation; unsupported external calls block the runner.

- Never invent behaviour not in the spec: if unsure, write a question and mark dependent cases `assumption: true`.
- Never mark OK without an asserted expectation and evidence.
- Never test against staging or production. Local docker DB only, fresh each run (restored dump, or migrated from scratch).
- Never deploy outside the VFA Cloudflare account, never share a report URL that failed the Basic Auth check, never
  put a project's own report password in a repo, config, chat or log (only the shared default lives in `deploy.sh`).
- One Cloudflare Pages project per client project (`config.cloudflare.pages_project`); features and runs are branches
  (`<feature>-<run>`) inside it — never create a project per run or per feature.
- Never overwrite Excel cells a human filled.
