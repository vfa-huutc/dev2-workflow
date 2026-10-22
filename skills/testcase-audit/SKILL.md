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

1. **Mandatory separate agent** (conventions: independent reviews) — never audit inline in this session.
   Dispatch the **testcase-auditor** agent (fresh context) (this plugin's `agents/testcase-auditor.md`) with: the current picked spec sheet
   dump files/source copies from that snapshot, spec images, finalized `cases.json`,
   `qa.json`, `qa/common-cases.md`, `coverage.md`, and `scope.md` if it exists. **Do not give it `analysis.md`** — its value is an independent reading of the spec.
   Give it file paths plus exact baseline/source-spec revision identifiers and output paths — not your analysis or opinion.
2. Give it revision-specific output paths inside TASK for `audit.md` and approval evidence `audit.json`; the agent writes its findings itself (never paste or
   paraphrase them), grouped: Missing cases · Wrong expected · Not traceable to spec ·
   Duplicates · Checklist gaps · Coverage rules (boundary trio, negatives, edges, n/a disagreements) · Proposed checklist additions. Each finding: case id or spec ref, evidence (quoted cell), fix.
3. **Checkpoint 2**: show the dev the summary in two lists — **defects** (wrong expected, wrong ref, missing case for an
   item in scope, coverage-rule gaps) first, then **scope proposals** (cases for behaviour outside `scope.md` or only
   in code) — and the auditor's "needs code knowledge" items as questions for `qa.json`, not fixes. Apply only the fixes they accept (edit `cases.json`, re-run
   `tc_xlsx.py write` for a working export). Add accepted checklist items to `qa/common-cases.md`.
   After **every** accepted case fix, ingest cases/questions/coverage and finalize; never leave trace/coverage at the
   pre-audit version. A new baseline requires a fresh independent check/attestation of that exact revision.
4. Approval evidence must be JSON:
   `{"schema_version":1,"baseline_revision":"…","source_spec_revision":"…","author":"independent reviewer",
   "findings":[{"disposition":"resolved|accepted","reason":"evidence or explicit acceptance reason"}]}`.
   Empty findings are allowed when clean. Unresolved findings stay in audit.md and block an eligible audit.json; never
   label them accepted on the user's behalf. Preserve earlier reports. The auditor author and human approver differ.
5. Show the final baseline and evidence. Only after that human approval:
   `python3 -B PLUGIN/scripts/workflow_cli.py --workspace TASK approve audit --actor <human> --revision <baseline> --evidence <audit.json>`.
   Then resume. Print **Outputs**: audit records, finalized case/trace/Excel paths, current baseline and next action.
