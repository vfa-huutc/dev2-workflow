# dev2-workflow

Claude Code plugin: **spec → Q&A → test cases → audit → Playwright run → HTML report on Cloudflare**, reusable for any VFA project.
Design: [docs/design.md](docs/design.md) · Conventions every step follows: [docs/conventions.md](docs/conventions.md).

## Install (each dev, once)

```bash
claude plugin marketplace add <git-url-of-this-repo>
claude plugin install dev2-workflow@vfa-qa
```

Supports: specs in Excel / PDF / Word / Markdown / Figma / wiki exports · any client language (`language` in config) ·
the VFA test case Excel or the client's own template (column layout in config) · DB MSSQL / MySQL / Postgres built in
(others via a project helper) · web UI (mobile or desktop), API and batch tests. Native mobile app screens are recorded as
`Not test` until a native runner profile exists.

Needs: `uv`, Node 20+, Docker (OrbStack/Docker Desktop), `wrangler` login to the **VFA** Cloudflare org (`npx wrangler login`).

## Use (in any project repo)

| Command | Step |
|---|---|
| `/dev2-workflow:setup` | **once per project**: inspects the repo, asks what code can't tell, generates config, `qa/profile.md`, auth/DB helpers, local DB, checklist |
| `/dev2-workflow:qa-flow <feature>` | whole flow, stops at checkpoints, resumes from `qa/<feature>/status.json` |
| `/dev2-workflow:spec-analyze` | spec → `analysis.md`, `trace.json`; asks for screenshots of images/shapes |
| `/dev2-workflow:qa-questions` | Q&A Excel for client/PM in the client's language(s); re-run to read answers |
| `/dev2-workflow:testcase-gen` | test cases in the team Excel format (stable `TC-` ids) |
| `/dev2-workflow:testcase-audit` | independent audit vs the original spec + checklist |
| `/dev2-workflow:test-run` | fresh local DB (dev dump or migrate) → Playwright UI/API/batch (video, trace, DB, logs) → verifier |
| `/dev2-workflow:report-deploy` | HTML report → Excel results → Cloudflare Pages (VFA, behind Access) |
| `/dev2-workflow:spec-diff` | new spec version → changed items, impacted cases, new questions |
| `/dev2-workflow:spec-to-code` | spec change → plan → app code on your branch → independent spec review → unit tests + the affected test cases → PR description (uncommitted) |
| `/dev2-workflow:golden-check` | plugin regression: freeze a feature + a trusted manual test case sheet once, then re-run testcase-gen + audit after prompt changes and compare matched / missed / extra with the last run |

First run in a repo: `/dev2-workflow:setup`. Everything goes to a **workspace outside git** (default
`<repo parent>/dev2-workspace/<repo-name>/`, mapped in `~/.dev2-workflow/projects.json`) — the project repo only gets the Playwright tests in `tests/e2e-playwright/`, which you review and commit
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
scripts/              spec_xlsx.py · spec_diff.py · qa_xlsx.py · tc_xlsx.py · run_results.py · golden_compare.py · restore_{mssql,mysql,postgres}.sh · deploy.sh
templates/            Testcase_template.xlsx (VFA layout) · playwright/ (generic core) · db/{mssql,mysql,postgres}/ · project/
tests/                one runnable check per script
```

## Develop

```bash
for t in tests/test_*.py; do uv run -q --with openpyxl python -W ignore "$t"; done; bash tests/test_deploy.sh
```

Plugin regression eval (after changing any skill prompt): `/dev2-workflow:golden-check run` in a project with a frozen golden
case (`golden-check freeze` once, from a trusted manual test case file). `claude plugin eval` does not fit this check: it has
no script graders, and its runs start in an empty sandbox that can't hold client specs or read the workspace.

## Credits

`scripts/spec_diff.py` — workbook diff engine (row alignment by content, strikethrough / comment / shape / picture
awareness, sheet rename detection) by Long, from spec-to-pr; dev2-workflow added `--sheets`, `--json`, `--trace`, `--tag`,
`--hints` (opt-in grey-fill / white-text deletion marks per client, `config.spec_hints`).
