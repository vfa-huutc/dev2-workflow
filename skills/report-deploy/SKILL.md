---
name: report-deploy
description: Build the HTML report for a test run, write results back into the test case Excel, and deploy the report to Cloudflare Pages on the VFA account behind Cloudflare Access. Step 6 of dev2-workflow.
---

# report-deploy

Read `PLUGIN/docs/conventions.md` first. Input: the run dir (default: latest `qa/<feature>/run-*`). No run with a
`results.json` → `/dev2-workflow:test-run` first. A run whose `results.json` has no `verifier` block (verdicts never
applied) → its OKs are unverified: say so to the dev before deploying.

0. A subset run (`only` in its `results.json`) is never deployed or written to the Excel: tell the dev and stop.
   Precondition: status.json `step: test-run`, `waiting_on: reviewed` (the dev looked at the local preview). If not, build/serve
   the preview as in test-run step 8 and stop. Deploying publishes the report: confirm with the dev in this conversation.
1. Rebuild the report (results may have changed since the preview): `uv run PLUGIN/scripts/run_results.py report <run> --trace qa/<feature>/trace.json`
2. Results → Excel (round from `<run>/meta.json`):
   `uv run PLUGIN/scripts/tc_xlsx.py results <run>/results.json qa/<feature>/Testcase_<feature>.xlsx --sheet <cases.json sheet> --round <n>`
   (+ `--layout <config.testcase_layout>` when set)
   Report `skipped_human` (cells a human already filled — left untouched) and `missing_id`.
3. Deploy (the dev running this has Cloudflare rights; wrangler must be logged in to the VFA org):
   `PLUGIN/scripts/deploy.sh <run>/report <config.cloudflare.pages_project> <config.cloudflare.account_id> <feature>-<run dir name>`
   **One Pages project per client project** — always `config.cloudflare.pages_project` (never a name made from the
   feature or run). Each run is a preview deployment on branch `<feature>-<run>`:
   `https://<feature>-<run>.<pages_project>.pages.dev`. The project is created on the first deploy only.
   - exit 2 → wrong account: tell the dev to `npx wrangler login` with their @vitalify.asia account. Stop.
   - exit 3 → the URL is reachable without Access: **do not share it**; point the dev to README "Cloudflare Access setup". Stop.
4. Print: counts per status, the `REPORT_URL`, and the **Outputs** block (local `report/index.html`, Excel with results,
   `fix-plan.md`), and the fix plan rows (NG / Pending / Not test with cause and next action). NG / Pending do not block
   a deploy; the next round starts from the fix plan.
5. `status.json` → `{"step": "done", "report_url": "…"}`.
