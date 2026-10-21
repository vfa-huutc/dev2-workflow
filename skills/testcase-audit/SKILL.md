---
name: testcase-audit
description: Independently audit generated test cases against the original spec (not the analysis) and the common-case checklist; produce audit.md and proposed fixes. Step 4 of dev2-workflow.
---

# testcase-audit

Read `PLUGIN/docs/conventions.md` first. Needs `qa/<feature>/cases.json` and the spec in `qa/<feature>/spec/` (missing →
`/dev2-workflow:testcase-gen` / `spec-analyze` first). An imported set with no spec: audit against the screens and code
the dev names, and say so in `audit.md`.

1. **Mandatory separate agent** (conventions: independent reviews) — never audit inline in this session.
   Dispatch the **testcase-auditor** agent (fresh context) (this plugin's `agents/testcase-auditor.md`) with: the picked spec sheet
   dump files (`spec/dump/sheets/…` for the sheets listed in `analysis.md`) or the other spec source files in `spec/`, `spec/images/`, `cases.json`,
   `qa.json`, `qa/common-cases.md`, `coverage.md`, and `scope.md` if it exists. **Do not give it `analysis.md`** — its value is an independent reading of the spec.
   Give it file paths only — not your analysis, not your opinion of the cases.
2. Give it the output path `qa/<feature>/audit.md`; the agent writes its findings there itself (never paste or
   paraphrase them), grouped: Missing cases · Wrong expected · Not traceable to spec ·
   Duplicates · Checklist gaps · Coverage rules (boundary trio, negatives, edges, n/a disagreements) · Proposed checklist additions. Each finding: case id or spec ref, evidence (quoted cell), fix.
3. **Checkpoint 2**: show the dev the summary in two lists — **defects** (wrong expected, wrong ref, missing case for an
   item in scope, coverage-rule gaps) first, then **scope proposals** (cases for behaviour outside `scope.md` or only
   in code) — and the auditor's "needs code knowledge" items as questions for `qa.json`, not fixes. Apply only the fixes they accept (edit `cases.json`, re-run
   `tc_xlsx.py write`). Add accepted checklist items to `qa/common-cases.md`.
4. Print the **Outputs** block (conventions): `audit.md`, updated Testcase Excel / `cases.json` if fixes were applied.
5. `status.json` → `{"step": "testcase-audit", "waiting_on": "dev approval"}` until approved, then `"approved"`.
