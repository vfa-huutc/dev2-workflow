# dev2-workflow — Guide for Developers

This guide takes you from installing the plugin to publishing your first test report. It covers what you type, what
Claude does, where it stops for you, and what you get. For the DM side (planning from client ideas), see
[guide-dm.md](guide-dm.md). Deeper reference: [design.md](design.md) · [conventions.md](conventions.md) ·
[tests-in-repo.md](tests-in-repo.md) · [local-workflow.md](local-workflow.md) (engine).

---

## 1. What it does

**Input:** a client spec (Excel, PDF, Word, Markdown, Figma, wiki export) or a DM's `specs/F-nn.md`.
**Output:** a client Q&A workbook, test cases in the team Excel format, an independent audit, a Playwright run on a
fresh local DB with screenshots, videos and DB snapshots as evidence, and an HTML report on Cloudflare Pages behind a
password.

```mermaid
flowchart LR
  S[spec] --> A[spec-analyze]
  A -->|✋ screenshots| A
  A --> Q[qa-questions]
  Q -->|✋ client answers| G[testcase-gen]
  G -->|coverage gate| AU[testcase-audit<br/>separate agent]
  AU -->|✋ approve fixes| R[test-run]
  R -->|✋ fresh DB dump| R
  R --> V[expectation-verifier<br/>separate agent]
  V -->|✋ local preview| D[report-deploy]
  D --> U[(report URL)]
```

Three ideas make the run trustworthy:

1. **People approve every checkpoint.** The flow stops and waits, and it never skips one on its own.
2. **Nobody grades their own work.** The audit and the result check run in *separate agents with a fresh context*.
   They get file paths only, never Claude's analysis or opinion. The auditor reads the original spec, not
   `analysis.md`.
3. **No OK without evidence.** A test that passed but whose evidence the verifier cannot confirm is shown as
   **Pending**, never OK.

### Where files live

| Where | What | Git |
|---|---|---|
| Project repo `tests/e2e-playwright/` | Playwright package: config, helpers, `specs/<feature>/*.pw.ts` | **You** review and commit it |
| Workspace outside git (default `<repo parent>/dev2-workspace/<repo>/`) | Config, profile, spec copies, analysis, Q&A, test case Excel, runs, reports, local DB scripts | Never committed |

Claude never writes anywhere else in your repo, except app code with `spec-to-code`, which it leaves uncommitted. It
never commits, pushes or opens a PR unless your latest message asks for it.

---

## 2. Install (once per machine)

**Needs:** `uv`, Node 20+, Docker (OrbStack or Docker Desktop), and for publishing, `npx wrangler login` with your
@vitalify.asia account on the **VFA** Cloudflare org (ask your manager for rights).

```bash
gh auth login && gh auth setup-git          # the repo is private; or an SSH key in ssh-agent
claude plugin marketplace add vfa-huutc/dev2-workflow
claude plugin install dev2-workflow@vfa-qa
```

**Turn on auto-update** once: `/plugin` → Marketplaces → `vfa-qa` → *Enable auto-update*. Without an SSH key, also
`export CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1`. Manual update: `claude plugin update dev2-workflow@vfa-qa`, then
`/reload-plugins`.

To give the whole team the plugin, add this to the project's `.claude/settings.json`:

```json
{
  "extraKnownMarketplaces": {
    "vfa-qa": { "source": { "source": "github", "repo": "vfa-huutc/dev2-workflow" }, "autoUpdate": true }
  },
  "enabledPlugins": { "dev2-workflow@vfa-qa": true }
}
```

---

## 3. Set up a project (once per project)

From the project repo:

```
/dev2-workflow:setup
```

| Phase | What happens | Your part |
|---|---|---|
| 1. Inspect | `detect.py` scans every repo involved: stack, start commands, ports (with a bind test), DB driver/ORM, env key **names** (never values), AWS clients, existing e2e tests | Name sibling repos (FE/BE) if they are separate |
| 2. Decide | Each item gets the value found in the code, or a default. Claude asks only what code can't answer: where the local DB comes from (a dev dump, or migrate from scratch), the client language, spec deletion marks | Answer up to 4 questions, then correct **one** confirmation table showing every value and where it came from |
| 3. Generate | In the workspace: `dev2-workflow.config.json`, `qa/profile.md`, `qa/common-cases.md`, local DB compose, start scripts, env overrides. In the repo: `tests/e2e-playwright/` | Fill `qa/e2e.env` (local test accounts only, never staging or production) |
| 4. Verify | `tsc` passes, the example spec opens the app, `SELECT 1` through the DB helper, a smoke test for batch/API projects, and `git status` unchanged except `tests/e2e-playwright/` | Review and commit `tests/e2e-playwright/` |

Re-running setup is safe: it shows a diff and asks before overwriting anything. If the project matches a known
profile in `profiles/`, setup reuses it.

**Set a report password for the project** (otherwise the guessable team default is used). `<pages_project>` is
`cloudflare.pages_project` in `dev2-workflow.config.json` (default `qa-report-<project>`), one per client project:

```bash
mkdir -p ~/.dev2-workflow/report-auth && chmod 700 ~/.dev2-workflow/report-auth
(umask 077; read -rsp 'user:password: ' a && printf '%s\n' "$a" > ~/.dev2-workflow/report-auth/<pages_project>)
```

Every dev who deploys needs the same file. Share the password through a password manager or a direct message, never
next to the report link.

---

## 4. Daily use: one command

```
/dev2-workflow:qa-flow <feature> <spec file>      # first time
/dev2-workflow:qa-flow <feature>                  # every time after: resumes where it stopped
```

`<feature>` is a short kebab-case name you choose for the feature (e.g. `user-login`). `qa-flow` is a router: `status.py next` reads the
feature's state and files, including answers that came back late, spec diffs not applied yet, and the newest run's
state, and runs the right step. At every stop it prints what was produced, what it is waiting for, and how to resume.

You can also run any step on its own (`/dev2-workflow:<step>`). Each step names the step to run first when its input
is missing.

---

## 5. Step by step

### 5.1 spec-analyze — read the spec

```
/dev2-workflow:spec-analyze <spec file> <feature>
/dev2-workflow:spec-analyze plans/<plan-slug>/specs/F-nn.md <feature>     # from a DM plan
```

- Copies the spec into `qa/<feature>/spec/` and dumps it. Excel dumps keep ~~struck~~ (removed) text, cell comments,
  shapes and embedded pictures; rows marked red or filled are flagged as likely recent changes.
- Proposes which sheets belong to the feature (highest visible version, skipping `WIP`, hidden old versions). **You
  confirm the pick.**
- Writes `analysis.md`: one item per spec point (`S-<sheet>-<nn>`) with type (UI / API / Batch / Native), flow, inputs,
  DB tables, branches, error codes and exact messages, external calls, plus `## Visuals` and `## Unclear`.

**✋ Checkpoint 0 — screenshots.** Pictures inside the workbook are extracted automatically. Shapes, flowcharts,
charts and chart sheets can't be, so Claude lists them and asks you to screenshot each into
`qa/<feature>/spec/images/<sheetNo>_<range>.png`. You can add them and resume, or continue without them; those areas
then become questions.

No client spec, only tickets, READMEs or code? Claude says so. Behaviour found only in code is **not** a requirement;
it becomes a question ("the code does X; is that intended?"). You agree the scope with Claude, and it is written to
`scope.md`.

### 5.2 qa-questions — ask the client

- Builds `QA_<feature>.xlsx` in the client's language(s): one fact per question, each with type, spec reference
  (sheet + cells), **our assumption** (so the client can answer "OK"), and priority (High = blocks test cases).
- Re-reads every question as a native business reader of the client's language before writing.
- Questions the DM already sent (`plan:Q-nnn`) are not asked again.

**✋ Checkpoint 1 — client answers.** Have a PM or native speaker skim the workbook, then send it. You may continue
without waiting: cases that depend on open questions are marked as **assumption** cases.

**When answers come back** (at any step, even after a run): save the returned workbook over
`qa/<feature>/QA_<feature>.xlsx` and run `qa-flow <feature>`. It notices the answers and classifies each one as
*confirms*, *contradicts* or *partial* against our assumption. It writes `qa-answers-<date>.md` with an action per
impacted case (update expected / update data / new case / obsolete). testcase-gen applies them, and the audit re-checks
those cases.

### 5.3 testcase-gen — write the test cases

Cases go into the team Excel template (or the client's own, configured in setup), with stable ids
`TC-<feature>-nnnn` that are never renumbered. Removed cases become `obsolete`.

**Coverage rules (enforced by script):** every spec item gets cases of each kind.

| Kind | What it covers |
|---|---|
| `happy` | Each distinct successful outcome |
| `boundary` | **Every** limit (numbers, lengths, counts, dates, times, formats) tested as a trio: just below, exactly at, and just above, using the smallest unit the data type stores. Plus 0 / 1 / many, month-end, year-end, leap day |
| `edge` | Empty / NULL, no target rows, duplicates and re-runs, several records per entity, holidays, max-length text, rounding, records that must be ignored |
| `negative` | Every condition false (one factor at a time), every error code and message, invalid input, missing permission, external call failure |

A kind that truly can't apply is written in `coverage.md` with a reason. The **coverage gate**
(`tc_xlsx.py coverage`) must exit 0 before the audit starts; otherwise Claude adds the missing cases.

Each `expected` is a list of **atomic** checks, each one verifiable on the screen, a response, the DB or a log, with
on-screen text copied verbatim from the spec.

**The team already has test cases?** Choose "Existing test cases": `tc_xlsx.py import` brings them in (the original
file is never touched). Coverage is then shown for information only.

### 5.4 testcase-audit — independent check

A separate **testcase-auditor** agent with a fresh context reads the original spec dump, the images, the cases, the
Q&A and the checklist. It never sees `analysis.md`. It reports, grouped: missing cases · wrong expected · not
traceable to spec · duplicates · checklist gaps · coverage-rule gaps · proposed checklist additions · Dropped.

**Every finding must quote the spec.** A finding without a quote is listed under *Dropped* and is not applied. Large
features (more than 20 items) are split across several auditors running in parallel.

**✋ Checkpoint 2 — approve the audit.** Claude shows **defects** first, then **scope proposals** (behaviour outside
`scope.md`, or found only in code). Accept the fixes you agree with; Claude applies them and runs the coverage gate
again.

**Lessons become checks.** Each accepted defect adds one line to `qa/lessons.md`. When the same pattern appears in two
or more features, Claude proposes turning it into a script check (`qa/plugin-requests.md`), a checklist line, or a
profile note. You decide which.

### 5.5 test-run — run with evidence

```
/dev2-workflow:test-run      (or let qa-flow route here)
```

1. **Estimate.** Prints the time for writing tests, the Playwright pass and the verifiers. Over 20 minutes, it offers
   speed-ups once, in two groups. *Same quality:* parallel authoring, overlapping chunks, shorter stub timeouts,
   workers. *Faster but something is lost:* retries 0, video only on failures, fewer cases. Never offered: skipping
   the verifier, weaker assertions, less evidence, skipping the fresh DB.
2. **✋ Checkpoint 3 — fresh local DB, every run.** Claude asks for the latest **dev** DB dump (or offers to reuse the
   last one if it is recent enough), restores it, and warns when it is older than `max_age_days` (default 7). With
   `migrate`, it rebuilds the schema from scratch. **You confirm the app points at the local DB**, never staging or
   production.
3. **Start the apps** and apply any extra checkpoint in `qa/profile.md` (e.g. a stub URL for an external service).
4. **Write the Playwright specs** in `tests/e2e-playwright/specs/<feature>/`. Titles and Expected lines come from the
   case data, never retyped. Every action is a `step()`, which becomes *How to reproduce* in the report. Every
   Expected line is an `expectation()` with real assertions plus a `shot()` of the element that proves it. DB
   snapshots are taken before and after. A line that can't be automated becomes `notTest('<why>')`, never a fake
   assertion.
5. **One pass, results as they are.** A failure is a result. Claude does not loop fix → re-run inside the pass. The
   only exception is a broken environment (app not up, every test failing the same way).
6. **Verify.** A separate **expectation-verifier** agent gets paths only (results and evidence folders), never which
   cases Claude thinks passed. An OK it can't see in the evidence becomes **Pending**.
7. **Fix plan.** `fix-plan.md`, one row per non-OK case:

   | Cause | Who / next |
   |---|---|
   | `app / spec mismatch` | A real finding: report to the devs or the client; re-test in the next full run |
   | `test script` | Locator, wait or seed issue: fixed in a *re-run pass* |
   | `evidence gap` | Verifier Pending: add a `shot()` or snapshot in a re-run pass |
   | `environment` | Stub, data or service missing: re-run pass |
   | `question` | Needs a Q&A answer |
   | `not automatable` | How to check it by hand |

**✋ Checkpoint 5 — local preview.** The report is served at `http://127.0.0.1:<port>/` and Claude asks one question:
**"Reviewed — publish now?"** Look at the NG / Pending / Not test reasons and the evidence of a few OK cases. A report
with NG or Pending can be published; the fix plan says what happens next.

At the end, Claude lists the changed files in `tests/e2e-playwright/`. **Review the assertions against the Expected
column and commit them on your branch.**

### 5.6 report-deploy — publish

1. Writes the results into the test case Excel, in the result round you picked when the run started (1ST TEST,
   2ND TEST …). Cells a human already filled are never overwritten.
2. Rebuilds the report with that Excel attached, so readers can download it.
3. Deploys to Cloudflare Pages: one Pages project per client project, and each run as a branch at
   `https://<feature>-<run>.<pages_project>.pages.dev`. Every URL, image and video asks for the password.
   `https://<pages_project>.pages.dev` always shows the latest report, with *All reports* listing every run.

`deploy.sh` checks it gets **401 without the password and 200 with it** before it reports the URL. Nothing is
published without your explicit OK in the conversation.

---

## 6. Result statuses

| Status | Meaning |
|---|---|
| **OK** | Assertions passed **and** the verifier confirmed every Expected line from the evidence |
| **NG** | An assertion failed. See the fix plan for the cause |
| **Pending** | Passed, but the verifier could not confirm it from the evidence. Never counted as OK |
| **Flaky** | Failed, then passed on the retry |
| **Not test** | Not automatable, with the reason (e.g. native app screens, a fault inside one run) |

---

## 7. Common situations

| Situation | Command |
|---|---|
| New feature with a spec | `qa-flow <feature> <spec>` |
| DM handed off `specs/F-nn.md` | `spec-analyze plans/<plan-slug>/specs/F-nn.md <feature>`, then `qa-flow <feature>` |
| Client sent a new spec version | `qa-flow <feature> <new spec>`. It runs `spec-diff` (changed items, impacted cases, new questions), then testcase-gen, the audit of the changed cases, and the run |
| Client answers came back | Save the workbook over `QA_<feature>.xlsx`, then `qa-flow <feature>` |
| The team already has test cases | `testcase-gen` → "Existing test cases" (import), then `test-run` |
| Only a Q&A list is needed | `spec-analyze` → `qa-questions` |
| Fix test scripts from the fix plan | `test-run` → "Re-run pass": same run folder, only the fix-plan cases, one report |
| The devs fixed the app | A new full run (next result round) |
| Re-publish an existing run | `report-deploy` |
| Implement a spec change in the app too | `spec-to-code [old spec] <new spec> <ticket>`, or in one go: `qa-flow <feature> <new spec> --code <ticket>` |

**spec-to-code** is the only step that changes app code. It plans (`--plan` = you approve the plan first), implements
on your branch, has a separate **code-spec-reviewer** agent compare the diff with the spec, runs the unit tests and the
affected test cases, and leaves everything **uncommitted** with a PR description. Your code-change rules (tests, lint,
build) apply in full.

---

## 8. Engine tracking (optional)

`/dev2-workflow:setup --engine` (or `engine: true` in the config) puts each feature under a local task engine:
`qa/<feature>/task.json` records input revisions, approvals, run selections, verdicts and issues. Every approval is
tied to an exact revision, so a changed spec or case automatically needs a new approval. You still use the same
`qa-flow` command. Without the engine, the flow runs on `status.json` as usual. Details:
[local-workflow.md](local-workflow.md).

---

## 9. Rules that never bend

- Never commit, push or open a PR without your explicit ask in your latest message.
- Never write into the repo except `tests/e2e-playwright/` (and app code in `spec-to-code`, left uncommitted).
  `git status` must be the same before and after a run.
- Never invent behaviour that is not in the spec. When unsure, Claude writes a question and marks the dependent cases
  as assumptions.
- Never mark OK without an asserted expectation and evidence.
- Never test against staging or production. Local Docker DB only, fresh on every run.
- Never change an expectation just to make a test pass.
- Never deploy outside the VFA Cloudflare account, and never share a URL that failed the password check.
- Never overwrite Excel cells a human filled.
- Never read secret values; setup works with env key names only.

---

## 10. Troubleshooting

| Symptom | Fix |
|---|---|
| `deploy.sh` exit 2 | Wrong Cloudflare account: `npx wrangler login` with your @vitalify.asia account |
| `deploy.sh` exit 3 | The URL opens without the password (or not with it). **Don't share it.** Check the report password file (§3) and deploy again |
| Report says the team default password is in use | Set the project password file (§3) |
| Coverage gate fails | Claude adds the missing kinds, or you justify `n/a` in `coverage.md` |
| Many OKs come back Pending | Evidence gap: the screenshot doesn't show the asserted element. Add `shot()` or snapshots in a re-run pass |
| Port `BUSY` / `privileged` in setup | Change it in the overrides before starting anything |
| App can't start locally | Every data source the app opens at boot must exist locally; check the Node version the project declares; see the pitfalls list in `skills/setup/SKILL.md` |
| Times shifted by hours | DB helper UTC setting and `TZ` must match the app's driver (setup pitfalls) |
| Dump older than `max_age_days` | Download a newer dev dump, or confirm the old one explicitly |
| `git status` changed after a run | Claude reports it and restores only files the app regenerated, never your own changes |
| Plugin update not showing | `claude plugin update dev2-workflow@vfa-qa`, then `/reload-plugins` |

---

## 11. FAQ

**Can I skip the audit?**
Only for an imported test case set on a feature without the engine, and only when you say so. Generated cases are
always audited, and the audit always runs in a separate agent.

**Why is my passed test "Pending"?**
The verifier couldn't see proof of one of its Expected lines in the evidence. Pending is honest: it means "not
proven", not "failed".

**Do I have to wait for client answers?**
No. Continue at checkpoint 1; open questions become assumption cases. When answers arrive, `qa-flow` picks them up at
any step.

**Can the reviewer use another model?**
Yes: `review_model` in the config (`opus` / `sonnet` / `haiku`). A model other than the one that wrote the work
avoids shared blind spots. Measure with `/dev2-workflow:golden-check` before and after the change.

**Native mobile screens?**
Recorded as `Not test` until a native runner profile exists. Web UI (mobile or desktop viewport), API and batch are
supported.

**Which databases?**
MSSQL, MySQL and Postgres are built in; others work through a project helper that setup writes.

---

*Videos: [overview](https://github.com/vfa-huutc/dev2-workflow/releases/download/videos-v1/dev2-workflow-overview.mp4) (2:15) · [developer flow demo](https://github.com/vfa-huutc/dev2-workflow/releases/download/videos-v1/dev-flow-demo.mp4) (13:09).*
