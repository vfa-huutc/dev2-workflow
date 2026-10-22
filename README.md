# dev2-workflow

## Start with a local task

The current workflow defaults to **documents-only**: choose a goal (`analyze`, `cases`, `verify`, or `change`) and an
explicit task workspace. It does not log in, dispatch skills, or start apps/DBs automatically, and it installs nothing
into the project. One exception to know: plugin scripts run with `uv run`, and the first run of one fetches its declared
Python dependency (openpyxl) into uv's cache — one-time, needs network, nothing lands in the project. On a machine that
must stay offline, run any script once with network to warm the cache, then use `uv run --offline …`.
The deterministic Python core tracks input revisions, approvals, case coverage, result evidence and local completion;
skills guide the human/agent work around those gates. Read [Local workflow](docs/local-workflow.md) for commands and schemas.

```bash
uv run scripts/workflow_cli.py --workspace /absolute/path/to/task init feature-name --goal cases
uv run scripts/workflow_cli.py --workspace /absolute/path/to/task resume
```

Use `/dev2-workflow:qa-flow <feature>` with that workspace to resume. A new spec, a late client answer or edited cases
is ingested before choosing the next step. Every case change requires `finalize`; approvals and results belong to exact
revisions. Goals `analyze` and `cases` can finish without an application; `verify` and `change` require verified results
or explicit manual evidence. Local completion includes report/Excel exports and does not require publication.

`attach-existing-local` and `managed-local` are opt-in integration modes. They reuse the legacy runner material
below, only within the user's authorized scope; no setup mode itself grants permission to install, log in or run an app.
Mock contract tests validate the core; they do not establish host agent dispatch or real project E2E compatibility.

## Legacy automation integration (opt-in)

The following installation/runtime requirements apply to the original full runner integration, not documents-only tasks.

Claude Code plugin: **spec → Q&A → test cases → audit → Playwright run → HTML report on Cloudflare**, reusable for any VFA project.
Design: [docs/design.md](docs/design.md) · Conventions every step follows: [docs/conventions.md](docs/conventions.md).

## Install (each dev, once)

The repo is private: git must reach it without a prompt (installs and background updates never ask for a password).

```bash
gh auth login && gh auth setup-git          # or an SSH key loaded in ssh-agent
claude plugin marketplace add vfa-huutc/dev2-workflow
claude plugin install dev2-workflow@vfa-qa
```

**Auto-update** is off by default for this (non-official) marketplace. Turn it on once: `/plugin` → Marketplaces →
`vfa-qa` → *Enable auto-update*. Claude Code then pulls new commits a few minutes after a session starts and says
"Plugin updated … run /reload-plugins". No SSH key → also `export CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1` (updates do not
fall back to HTTPS). Manual update: `claude plugin update dev2-workflow@vfa-qa`, then `/reload-plugins`.

`plugin.json` deliberately has **no `version`**: the version is the commit SHA, so every pushed commit reaches users.
(A pinned version would hide every commit until the number changes.)

For a whole team, the project's `.claude/settings.json` can declare it (each dev still needs git access and accepts the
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
| `/dev2-workflow:setup` | **once per project**: inspects the repo, asks what code can't tell, generates config, `qa/profile.md`, auth/DB helpers, local DB, checklist; documents-only by default, legacy runtime setup opt-in |
| `/dev2-workflow:qa-flow <feature>` | whole flow, stops at checkpoints; resumes from the task engine (`task.json`: exact-revision approvals and local completion) or, for a feature without a TASK, from `qa/<feature>/status.json`; add `--code <ticket>` to implement the spec in the app too (spec → cases → audit → code → run → report) |
| `/dev2-workflow:spec-analyze` | spec → `analysis.md`, `trace.json`; asks for screenshots of images/shapes |
| `/dev2-workflow:qa-questions` | Q&A Excel for client/PM in the client's language(s); re-run to read answers |
| `/dev2-workflow:testcase-gen` | test cases in the team Excel format (stable `TC-` ids) |
| `/dev2-workflow:testcase-audit` | independent audit vs the original spec + checklist |
| `/dev2-workflow:test-run` | fresh local DB (dev dump or migrate) → Playwright UI/API/batch (video, trace, DB, logs) → verifier |
| `/dev2-workflow:report-deploy` | HTML report → Excel results → Cloudflare Pages (VFA, behind Access) |
| `/dev2-workflow:spec-diff` | new spec version → changed items, impacted cases, new questions |
| `/dev2-workflow:spec-to-code` | spec change → plan (`--plan`: approve it first; any open question always stops to ask) → app code on your branch → independent spec review → unit tests + the affected test cases → PR description (uncommitted) |
| `/dev2-workflow:golden-check` | plugin regression: freeze a feature + a trusted manual test case sheet once, then re-run testcase-gen + audit after prompt changes and compare matched / missed / extra with the last run |

Each step also runs on its own; it names the step to run first when its input is missing. Common entry points:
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

Checkpoints (the flow stops and waits for you): screenshots of spec visuals · client/PM answers · audit approval ·
**latest dev DB dump** (or a fresh migrate) · local report preview before deploy · any extra checkpoint in the project's
`qa/profile.md` (e.g. a stub URL for an external auth service).

## Cloudflare Access setup (once per Pages project, manual)

One Pages project per client project (`cloudflare.pages_project`, e.g. `qa-report-robo-batch`); every run of every feature
deploys as a branch inside it: `https://<feature>-<run>.<project>.pages.dev`.


1. Zero Trust → Access → Applications → **Add** → Self-hosted.
2. Domains: `<project>.pages.dev` **and** `*.<project>.pages.dev` (preview URLs — every run is a preview).
3. Policy: Allow · Include · *Emails ending in* `@vitalify.asia`. Login: one-time PIN (and/or Google).
4. Deploy once, then open the run URL in a private window: it must show the Access login.
   `deploy.sh` checks this automatically and refuses (exit 3) if the page is public.

VFA account id: `68ade6e915535e84a24015c51b90317b`. Never reuse existing Workers in that account.

## Layout

```
.claude-plugin/       plugin.json, marketplace.json
skills/<step>/        one SKILL.md per command (generic — no project knowledge)
profiles/<name>/      reusable client patterns: profile.md, helpers/, env.example, common-cases.md, config
agents/               testcase-auditor, expectation-verifier, code-spec-reviewer, golden-matcher (independent reviewers)
scripts/              workflow_cli.py · workflow.py · contracts.py · result_state.py · task_lifecycle.py (engine) · detect.py · spec_xlsx.py ·
                      spec_diff.py · qa_xlsx.py · tc_xlsx.py · cases_ts.py · run_results.py · status.py · golden_compare.py ·
                      restore_{mssql,mysql,postgres}.sh · deploy.sh
templates/            Testcase_template.xlsx (VFA layout) · playwright/ (generic core) · db/{mssql,mysql,postgres}/ · stack/ (make_env.py, start-app.sh …) · project/
tests/                test_<script>.py per script plus engine journeys (workflow, lifecycle, results, integrity) and test_deploy.sh
```

## Develop

```bash
for t in tests/test_*.py; do python3 -B "$t"; done; bash tests/test_deploy.sh
```

Plugin regression eval (after changing any skill prompt): `/dev2-workflow:golden-check run` in a project with a frozen golden
case (`golden-check freeze` once, from a trusted manual test case file). `claude plugin eval` does not fit this check: it has
no script graders, and its runs start in an empty sandbox that can't hold client specs or read the workspace.

## Credits

`scripts/spec_diff.py` — workbook diff engine (row alignment by content, strikethrough / comment / shape / picture
awareness, sheet rename detection) by Long, from spec-to-pr; dev2-workflow added `--sheets`, `--json`, `--trace`, `--tag`,
`--hints` (opt-in grey-fill / white-text deletion marks per client, `config.spec_hints`).
