---
name: report-deploy
description: Build the HTML report for a test run, write results back into the test case Excel, and deploy the report to Cloudflare Pages on the VFA account behind HTTP Basic Auth (a shared report password). Step 6 of dev2-workflow.
---

# report-deploy

Read `PLUGIN/docs/conventions.md` (skip if already in context this session) first. Input: the run dir (default: latest `qa/<feature>/run-*`). No run with a
`results.json` → `/dev2-workflow:test-run` first. A run whose `results.json` has no `verifier` block (verdicts never
applied) → its OKs are unverified: `status.py run … deployed` refuses it; apply the verdicts first.

**Engine task** (`TASK/task.json` exists): publish only what the engine has accepted — `uv run PLUGIN/scripts/workflow_cli.py
--workspace TASK resume` must return `close_local` or `done_local`; anything else → stop and route through
`/dev2-workflow:qa-flow`. `status.py run <run> deployed` enforces the same gate; `status.json` never stands in for it.

0. A subset run (`only` in its `results.json`) is never deployed or written to the Excel: tell the dev and stop.
   Review is a fact about this run, not the feature: `uv run PLUGIN/scripts/status.py next qa/<feature>` shows it for the
   newest full run (`facts.run.reviewed`); for an older run being re-published, `<run>/state.json` `reviewed.results`
   must equal the sha256 of its `results.json` (a re-run pass since the review = not reviewed).
   Deploying publishes the report, so it needs the dev's OK in this conversation — one question covers both:
   - reviewed, and the dev already said "publish" in this conversation (test-run step 8) → go on;
   - otherwise serve the preview (test-run step 8) and ask **"Reviewed — publish now?"**; yes →
     `uv run PLUGIN/scripts/status.py run <run> reviewed` and go on; anything else → stop.
1. Results → Excel (round from `<run>/meta.json`):
   `uv run PLUGIN/scripts/tc_xlsx.py results <run>/results.json qa/<feature>/Testcase_<feature>.xlsx --sheet <cases.json sheet> --round <n>`
   (+ `--layout <config.testcase_layout>` when set)
   Report `skipped_human` (cells a human already filled — left untouched) and `missing_id`.
2. Rebuild the report with that Excel attached, so reviewers download the test cases with this run's results from the
   report itself (results may also have changed since the preview):
   `uv run PLUGIN/scripts/run_results.py report <run> --trace qa/<feature>/trace.json --attach qa/<feature>/Testcase_<feature>.xlsx`
   Attach the workbook only — never its `.dev2-meta.json` sidecar or other workspace files.
3. Deploy (the dev running this has Cloudflare rights; wrangler must be logged in to the VFA org):
   `PLUGIN/scripts/deploy.sh <run>/report <config.cloudflare.pages_project> <config.cloudflare.account_id> <feature>-<run dir name>`
   **One Pages project per client project** — always `config.cloudflare.pages_project` (never a name made from the
   feature or run). Each run is a preview deployment on branch `<feature>-<run>`:
   `https://<feature>-<run>.<pages_project>.pages.dev`; re-publishing the run after a re-run pass updates the same URL.
   The project is created on the first deploy only. Every deploy uploads the Basic Auth middleware and sets the
   project's password secrets from `REPORT_AUTH`, else `~/.dev2-workflow/report-auth/<pages_project>`, else the shared,
   guessable team default (README "Report password (Basic Auth)" — tell the dev when the default is in use, so they
   can set a project password); never read, print or ask for the password in the conversation.
   - exit 2 → wrong account: tell the dev to `npx wrangler login` with their @vitalify.asia account. Stop.
   - exit 3 → the URL loads without the password (or not with it): **do not share it**; point the dev to README
     "Report password (Basic Auth)". Stop.
4. Print: counts per status, the `REPORT_URL` (this run, permanent) and `PRODUCTION_URL` (`https://<pages_project>.pages.dev`:
   replaced on every deploy by the report just published, with `runs.html` — every deployed run per feature, newest
   first — linked from its header as "All reports"), and the **Outputs** block (local `report/index.html`, Excel with results,
   `fix-plan.md`), and the fix plan rows (NG / Pending / Not test with cause and next action). NG / Pending do not block
   a deploy; the next re-run pass starts from the fix plan (test-run "Re-run pass").
5. `uv run PLUGIN/scripts/status.py run <run> deployed <REPORT_URL>` — records it in `<run>/state.json` and sets the
   feature `done` (with `report_url`) only when `status.json` is about this run, so re-publishing an older run never
   overwrites a newer run's state.
