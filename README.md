# dev2-workflow

Claude Code plugin: **spec → Q&A → test cases → audit → Playwright run with evidence → HTML report on Cloudflare**, reusable
for any VFA project. Running the automation with screenshots, videos and DB checks is the point; the test cases, the
Q&A workbook and the independent audit are what make the run honest.
Design: [docs/design.md](docs/design.md) · Conventions every step follows: [docs/conventions.md](docs/conventions.md).

**New here? Start with a guide:** [for DMs](docs/guide-dm.md) (client ideas → plan → Q&A → specs) ·
[for developers](docs/guide-dev.md) (install → setup → qa-flow → report).

**Videos** (English voice-over, 1080p; click a picture to play it in the browser · download copies on the [release page](https://github.com/vfa-huutc/dev2-workflow/releases/tag/videos-v1)):

| Overview · 2:15 | dm-plan demo · 7:40 | Developer flow demo · 13:09 |
|---|---|---|
| [![Overview](docs/videos/overview.jpg)](https://pub-4164d2fab581433ea8008647cb69a918.r2.dev/dev2-workflow-overview.mp4) | [![dm-plan demo](docs/videos/dm-plan-demo.jpg)](https://pub-4164d2fab581433ea8008647cb69a918.r2.dev/dm-plan-demo.mp4) | [![Developer flow demo](docs/videos/dev-flow-demo.jpg)](https://pub-4164d2fab581433ea8008647cb69a918.r2.dev/dev-flow-demo.mp4) |
| Everyone: the whole flow at a glance | DMs: a real `dm-plan` session, client ideas → plan → Q&A → spec | Developers: a real `qa-flow` session, spec → test cases → audit → run → report |

**Engine tracking (opt-in).** `setup --engine` (config `engine: true`) puts each feature under a deterministic local
task engine: `qa/<feature>/task.json` records input revisions, approvals, run selections, verdicts, issues and local
completion, and every gate is bound to an exact baseline revision ([Local workflow](docs/local-workflow.md)). There is
still one router — `status.py next` — which translates the engine's next action into the same steps. A feature
without the engine runs on `status.json` as before. Documents-only (`init … --mode documents-only`: analysis, Q&A,
cases, audit, local exports, no app) is an option of the engine, not the default.
Plugin scripts run with `uv run`; the first run of one fetches its declared Python dependency (openpyxl) into uv's cache
— one-time, needs network, nothing lands in the project (offline machine: warm the cache once, then `uv run --offline …`).

## Install (each dev, once)

```bash
claude plugin marketplace add vfa-huutc/dev2-workflow
claude plugin install dev2-workflow@vfa-qa
```

**Auto-update** is off by default for this (non-official) marketplace. Turn it on once: `/plugin` → Marketplaces →
`vfa-qa` → *Enable auto-update*. Claude Code then pulls new commits a few minutes after a session starts and says
"Plugin updated … run /reload-plugins". No SSH key → also `export CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1` (updates do not
fall back to HTTPS). Manual update: `claude plugin update dev2-workflow@vfa-qa`, then `/reload-plugins`.

`plugin.json` deliberately has **no `version`**: the version is the commit SHA, so every pushed commit reaches users.
(A pinned version would hide every commit until the number changes.)

For a whole team, the project's `.claude/settings.json` can declare it (each dev accepts the
folder's trust prompt once):

```json
{
  "extraKnownMarketplaces": {
    "vfa-qa": { "source": { "source": "github", "repo": "vfa-huutc/dev2-workflow" }, "autoUpdate": true }
  },
  "enabledPlugins": { "dev2-workflow@vfa-qa": true }
}
```

Supports: specs in Excel / PDF / Word / Markdown / Figma / wiki exports · any client language (`language` in config) ·
the VFA test case Excel or the client's own template (column layout in config) · DB MSSQL / MySQL / Postgres built in
(others via a project helper) · web UI (mobile or desktop), API and batch tests. Native mobile app screens are recorded as
`Not test` until a native runner profile exists.

Needs: `uv`, Node 20+, Docker (OrbStack/Docker Desktop), `wrangler` login to the **VFA** Cloudflare org (`npx wrangler login`).

## Use (in any project repo)

| Command | Step |
|---|---|
| `/dev2-workflow:setup` | **once per project**: inspects the repo, asks what code can't tell, generates config, `qa/profile.md`, auth/DB helpers, local DB, checklist; `--engine` opts into task-engine tracking per feature |
| `/dev2-workflow:qa-flow <feature>` | whole flow, stops at checkpoints; one router (`status.py next`) — with the engine on it follows `task.json` (exact-revision approvals, verified results, local completion), otherwise `qa/<feature>/status.json`; add `--code <ticket>` to implement the spec in the app too (spec → cases → audit → code → run → report) |
| `/dev2-workflow:dm-plan` | **step 0 for the DM**: client ideas from scattered sources → restated goal, features with scope/dependencies/size, decisions, risks, Q&A Excel; approved features hand off to `spec-analyze` |
| `/dev2-workflow:spec-analyze` | spec → `analysis.md`, `trace.json`; asks for screenshots of images/shapes |
| `/dev2-workflow:qa-questions` | Q&A Excel for client/PM in the client's language(s); re-run to read answers |
| `/dev2-workflow:testcase-gen` | test cases in the team Excel format (stable `TC-` ids) |
| `/dev2-workflow:testcase-audit` | independent audit vs the original spec + checklist; every finding quotes the spec (unproven ones are listed as Dropped); repeated defects go to `qa/lessons.md` and become checks |
| `/dev2-workflow:test-run` | time estimate + optional speed-ups → fresh local DB (dev dump or migrate) → Playwright UI/API/batch (video, trace, DB, logs) → verifier |
| `/dev2-workflow:report-deploy` | HTML report → Excel results → Cloudflare Pages (VFA, behind Basic Auth) |
| `/dev2-workflow:spec-diff` | new spec version → changed items, impacted cases, new questions |
| `/dev2-workflow:spec-to-code` | spec change → plan (`--plan`: approve it first; any open question always stops to ask) → app code on your branch → independent spec review → unit tests + the affected test cases → PR description (uncommitted) |
| `/dev2-workflow:golden-check` | plugin regression: freeze a feature + a trusted manual test case sheet once, then re-run testcase-gen + audit after prompt changes and compare matched / missed / extra with the last run |

**For DMs (planning from client ideas):** run `/dev2-workflow:dm-plan <slug>` once; it creates
`<WS>/plans/<slug>/knowledge-base/` with folders (meetings, chat, email, client docs, designs, other, internal) and a
checklist ([knowledge-base-template/README.md](skills/dm-plan/knowledge-base-template/README.md)). Drop every file there, run the same
command again: you get `plan.md`, `QA_<slug>.xlsx` and, per approved feature, `specs/F-nn.md` for `spec-analyze`.
Re-run whenever new files or client answers arrive; only new files are read.

Each step also runs on its own; it names the step to run first when its input is missing. Common entry points:
- **client ideas, no spec yet (DM)**: `dm-plan <slug>` → fill `knowledge-base/` → `dm-plan <slug>` again → per approved feature `spec-analyze plans/<slug>/specs/F-nn.md`;
- **full flow from a spec**: `qa-flow <feature>` (or the steps in order);
- **the team already has test cases**: `testcase-gen` → "Existing test cases" (`tc_xlsx.py import`, original file untouched), then `test-run`;
- **only a Q&A list from a spec**: `spec-analyze` → `qa-questions`;
- **the client sent a new spec version**: `spec-diff` → `testcase-gen` → `test-run`;
- **client answers came back** (at any step): `qa-flow <feature>` notices them → `qa-questions` (Mode B) → `testcase-gen` → audit;
- **fix test scripts from a run's fix plan**: `test-run` "Re-run pass" (same run folder, then re-publish);
- **re-publish an existing run**: `report-deploy`;
- **implement a spec change in the app**: `spec-to-code` (reuses the feature's spec-diff, then runs the affected cases);
- **spec → test cases → audit → code → run → report in one command**: `qa-flow <feature> <new spec> --code <ticket>`.

First run in a repo: `/dev2-workflow:setup`. Everything goes to a **workspace outside git** (default
`<repo parent>/dev2-workspace/<repo-name>/`, mapped in `~/.dev2-workflow/projects.json`) — the project repo only gets the Playwright tests in `tests/e2e-playwright/` (plus your app changes from `spec-to-code`, left uncommitted), which you review and commit
([docs/tests-in-repo.md](docs/tests-in-repo.md)). It reuses a known **profile** from `profiles/` when the
project matches one (each profile's `profile.md` says what it covers), otherwise writes the project's own `qa/profile.md` +
helpers, and can offer them back as a new profile.

Checkpoints (the flow stops and waits for you): DM plan (goal restated, plan review) · screenshots of spec visuals · client/PM answers · audit approval ·
**latest dev DB dump** (or a fresh migrate) · local report preview before deploy · any extra checkpoint in the project's
`qa/profile.md` (e.g. a stub URL for an external auth service).

## Report password (Basic Auth)

One Pages project per client project (`cloudflare.pages_project`, e.g. `qa-report-robo-batch`); every run of every feature
deploys as a branch inside it: `https://<feature>-<run>.<project>.pages.dev`. Reports are protected by HTTP Basic Auth
(no Zero Trust / Access needed): `scripts/pages/functions/_middleware.js` is uploaded with every deploy and asks for a
user and password on every URL of the project — the production URL, every run/preview URL, and every image, video and
trace. Without the Pages secrets `REPORT_USER` / `REPORT_PASSWORD` it lets nobody in.

**Default:** with nothing set, `deploy.sh` uses the team default `vitalify:production`. It is shared by every project
and easy to guess, so it only keeps out people who don't know it; set a project's own password when its reports need
more than that.

**Override the default (per project, per dev who deploys):** one line `user:password` in a file outside any repo:

```bash
mkdir -p ~/.dev2-workflow/report-auth && chmod 700 ~/.dev2-workflow/report-auth
```

```bash
(umask 077; read -rsp 'user:password: ' a && printf '%s\n' "$a" > ~/.dev2-workflow/report-auth/qa-report-robo-batch)
```

(or export `REPORT_AUTH=user:password` for one run; it wins over the file, the file wins over the default). `deploy.sh` sets both secrets for production and preview before
each deploy, deploys an empty placeholder to `access-check`, and refuses (exit 3) unless it gets 401 without the
password and 200 with it; then it checks the report URL the same way. The password is never printed.

**Share it** with the people who read reports through a password manager or a direct message — never with the report
link in the same message, never in a ticket, chat channel or repo. Devs who deploy need the same file.

**Rotate it** (someone left, the password leaked): write the new `user:password` to the file and deploy again. Pages
binds secrets per deployment, so older run URLs keep the old password until re-published (`report-deploy` on that run)
or deleted in the Pages dashboard.

VFA account id: `68ade6e915535e84a24015c51b90317b`. Never reuse existing Workers in that account.

## Layout

```
.claude-plugin/       plugin.json, marketplace.json
skills/<step>/        one SKILL.md per command (generic — no project knowledge)
profiles/<name>/      reusable client patterns: profile.md, helpers/, env.example, common-cases.md, config
agents/               testcase-auditor, expectation-verifier, code-spec-reviewer, golden-matcher (independent reviewers;
                      config `review_model` runs them on another model — measure with golden-check first)
scripts/              workflow_cli.py · workflow.py · contracts.py · result_state.py · task_lifecycle.py (engine) · detect.py · spec_xlsx.py ·
                      spec_diff.py · qa_xlsx.py · tc_xlsx.py · cases_ts.py · run_results.py · estimate.py · status.py · golden_compare.py ·
                      restore_{mssql,mysql,postgres}.sh · deploy.sh · pw_lock.sh
templates/            Testcase_template.xlsx (VFA layout) · playwright/ (generic core) · db/{mssql,mysql,postgres}/ · stack/ (make_env.py, start-app.sh …) · project/
tests/                test_<script>.py per script plus engine journeys (workflow, lifecycle, results, integrity), test_deploy.sh and test_pw_lock.sh
```

## Develop

```bash
uvx ruff check --isolated --select F,E9 scripts tests
for t in tests/test_*.py; do python3 -B "$t"; done; bash tests/test_deploy.sh; bash tests/test_pw_lock.sh; node tests/test_report_auth.mjs
```

CI (`.github/workflows/ci.yml`) runs the same on every push and pull request.

Plugin regression eval (after changing any skill prompt): `/dev2-workflow:golden-check run` in a project with a frozen golden
case (`golden-check freeze` once, from a trusted manual test case file). Golden cases hold client specs, so they stay in
the workspace and CI can't run them: a pull request that changes `skills/` or `agents/` must carry a
`golden-check: recall … audit_catch … rev …` line (or `golden-check: n/a — <reason>`) in its description, or CI fails.
Prompt changes therefore go through a pull request, not a direct push to `main`. `claude plugin eval` does not fit this check: it has
no script graders, and its runs start in an empty sandbox that can't hold client specs or read the workspace.

## Credits

`scripts/spec_diff.py` — workbook diff engine (row alignment by content, strikethrough / comment / shape / picture
awareness, sheet rename detection) by Long, from spec-to-pr; dev2-workflow added `--sheets`, `--json`, `--trace`, `--tag`,
`--hints` (opt-in grey-fill / white-text deletion marks per client, `config.spec_hints`).
