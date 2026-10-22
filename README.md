# dev2-workflow

## Start with a local task

The current workflow defaults to **documents-only**: choose a goal (`analyze`, `cases`, `verify`, or `change`) and an
explicit task workspace. It does not install dependencies, log in, dispatch skills, or start apps/DBs automatically.
The deterministic Python core tracks input revisions, approvals, case coverage, result evidence and local completion;
skills guide the human/agent work around those gates. Read [Local workflow](docs/local-workflow.md) for commands and schemas.

```bash
python3 -B scripts/workflow_cli.py --workspace /absolute/path/to/task init feature-name --goal cases
python3 -B scripts/workflow_cli.py --workspace /absolute/path/to/task resume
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
| `/dev2-workflow:setup` | choose goal, workspace and capabilities; documents-only by default, legacy runtime setup opt-in |
| `/dev2-workflow:qa-flow <feature>` | resume from the task engine; route new inputs, exact-revision approvals and local completion |
| `/dev2-workflow:spec-analyze` | spec → `analysis.md`, `trace.json`; asks for screenshots of images/shapes |
| `/dev2-workflow:qa-questions` | Q&A Excel for client/PM in the client's language(s); re-run to read answers |
| `/dev2-workflow:testcase-gen` | test cases in the team Excel format (stable `TC-` ids) |
| `/dev2-workflow:testcase-audit` | independent audit vs the original spec + checklist |
| `/dev2-workflow:test-run` | fresh local DB (dev dump or migrate) → Playwright UI/API/batch (video, trace, DB, logs) → verifier |
| `/dev2-workflow:report-deploy` | HTML report → Excel results → Cloudflare Pages (VFA, behind Access) |
| `/dev2-workflow:spec-diff` | new spec version → changed items, impacted cases, new questions |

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
agents/               testcase-auditor, expectation-verifier (independent reviewers)
scripts/              spec_xlsx.py · spec_diff.py · qa_xlsx.py · tc_xlsx.py · run_results.py · restore_{mssql,mysql,postgres}.sh · deploy.sh
templates/            Testcase_template.xlsx (VFA layout) · playwright/ (generic core) · db/{mssql,mysql,postgres}/ · project/
tests/                one runnable check per script
```

## Develop

```bash
for t in tests/test_*.py; do uv run -q --with openpyxl python -W ignore "$t"; done; bash tests/test_deploy.sh
```

Plugin regression eval (after changing any skill prompt): pick a project with a trusted manual test case file, re-run `testcase-gen` + `testcase-audit` on its spec and compare matched / missing / extra cases with that
file (golden set).

## Credits

`scripts/spec_diff.py` — workbook diff engine (row alignment by content, strikethrough / comment / shape / picture
awareness, sheet rename detection) by Long, from spec-to-pr; dev2-workflow added `--sheets`, `--json`, `--trace`.
