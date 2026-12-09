---
name: testcase-audit
description: Independently audit generated test cases against the original spec (not the analysis) and the common-case checklist; produce audit.md and proposed fixes. Step 4 of dev2-workflow.
---

# testcase-audit

Read `PLUGIN/docs/conventions.md` first.
Use explicit TASK, current baseline revision and finalized artifact paths from engine `resume`.
If cases are not finalized, ingest/finalize first. Resolve the original spec/dump/source paths from the current
`task.json.inputs.spec` snapshot; never hardcode `spec/dump/sheets/` after a spec update. An imported set with no spec:
audit against the screens and code the dev names, and say so in `audit.md`.

0. Run `uv run PLUGIN/scripts/tc_xlsx.py lint <finalized cases.json> [--qa qa.json]`; exit 1 → send the findings back to
   testcase-gen and finalize again before dispatching: the auditor's time goes to what no script can decide.
1. **Mandatory separate agent** (conventions: independent reviews) — never audit inline in this session.
   Dispatch the **testcase-auditor** agent (fresh context) (this plugin's `agents/testcase-auditor.md`) with: the current picked spec sheet
   dump files/source copies from that snapshot (`spec/dump/sheets/…` for the sheets listed in `analysis.md`) or the other spec source files in `spec/`, spec images, finalized `cases.json`,
   `qa.json`, `qa/common-cases.md`, `coverage.md`, `scope.md` if it exists, and `qa/profile.md` (for its "Spec reading" section). **Do not give it `analysis.md`** — its value is an independent reading of the spec.
   Give it file paths plus exact baseline/source-spec revision identifiers and output paths — not your analysis or opinion of the cases.
   - **Partial audit**: when testcase-gen applied a spec diff or Q&A answers since the last audit, also give it the case
     ids from those files' applied stamps (conventions): it audits those cases and the spec items they trace to, still
     reading the full spec sheets of those items. Engine task: the approval still attests the whole current baseline.
   - **Large feature** (more than 20 spec items in scope): one auditor per group of whole sheets, about 15 items each,
     all dispatched in one message. Each gets every input above, the item ids it owns and its own output
     `qa/<feature>/audit-<nn>.md` (01, 02 …); then join them in order with `cat audit-??.md > audit.md` (never rewrite them).
2. Give it revision-specific output paths inside TASK for `audit.md` and approval evidence `audit.json`; the agent writes its findings itself (never paste or
   paraphrase them), grouped: Missing cases · Wrong expected · Not traceable to spec ·
   Duplicates · Checklist gaps · Coverage rules (boundary trio, negatives, edges, n/a disagreements) · Proposed checklist additions · Dropped. Each finding: case id or spec ref, evidence (quoted cell), fix.
   A finding without a quote is a defect of the report, not of the cases: do not apply it; tell the dev and re-dispatch
   the auditor if there are more than a few.
3. **Checkpoint 2**: show the dev the summary in two lists — **defects** (wrong expected, wrong ref, missing case for an
   item in scope, coverage-rule gaps) first, then **scope proposals** (cases for behaviour outside `scope.md` or only
   in code) — and the auditor's "needs code knowledge" items as questions for `qa.json`, not fixes. Show the
   `Kept / Dropped` line; the dev may open `## Dropped` and promote an item, which then needs its quote. Apply only the fixes
   they accept in `cases.json` (testcase-gen rules: new cases take the next free id, with `kind` and `trace`; removed →
   `obsolete`), then run testcase-gen steps 4–5 — coverage gate, Excel write/finalize, `trace.json` `tc` — so a case added
   here shows in the report's coverage and in the affected cases of a code change. Add accepted checklist items to
   `qa/common-cases.md`.
   After **every** accepted case fix, ingest cases/questions/coverage and finalize; never leave trace/coverage at the
   pre-audit version. A new baseline requires a fresh independent check/attestation of that exact revision.
   **Lessons → checks.** For every accepted defect, append one line to `WS/qa/lessons.md` (create it with a header):
   `date | feature | category | pattern (one generic line, no project data) | case/finding ref`. Before appending, look
   for the same pattern from another feature. Seen in 2+ features → propose, in this order, and stop for the dev:
   (a) a rule a script can check — write it as a plugin change request in `WS/qa/plugin-requests.md` (what
   `tc_xlsx.py coverage` or the auditor should test, with the two examples);
   (b) else a line in `qa/common-cases.md`;
   (c) only if neither fits, a sentence in `qa/profile.md`.
   Mark the lesson line `→ check | → checklist | → profile | rejected` with the dev's decision, so it is not proposed again.
4. Approval evidence must be JSON:
   `{"schema_version":1,"baseline_revision":"…","source_spec_revision":"…","author":"independent reviewer",
   "findings":[{"disposition":"resolved|accepted","reason":"evidence or explicit acceptance reason"}]}`.
   Empty findings are allowed when clean. Unresolved findings stay in audit.md and block an eligible audit.json; never
   label them accepted on the user's behalf. Preserve earlier reports. The auditor author and human approver differ.
5. Show the final baseline and evidence. Only after that human approval:
   `uv run PLUGIN/scripts/workflow_cli.py --workspace TASK approve audit --actor <human> --revision <baseline> --evidence <audit.json>`.
   Then resume. Legacy feature: `uv run PLUGIN/scripts/status.py set qa/<feature> testcase-audit "dev approval"` until
   approved, then `… testcase-audit approved` (`since` records the approval time).
   Print **Outputs**: audit records, finalized case/trace/Excel paths, current baseline and next action.
