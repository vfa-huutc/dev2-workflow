---
name: testcase-audit
description: Independently audit generated test cases against the original spec (not the analysis) and the common-case checklist; produce audit.md and proposed fixes. Step 4 of dev2-workflow.
---

# testcase-audit

Read `PLUGIN/docs/conventions.md` first.

1. Dispatch the **testcase-auditor** agent (this plugin's `agents/testcase-auditor.md`) with: the picked spec sheet
   dump files (`spec/dump/sheets/…` for the sheets listed in `analysis.md`) or the other spec source files in `spec/`, `spec/images/`, `cases.json`,
   `qa.json`, `qa/common-cases.md`, `coverage.md`. **Do not give it `analysis.md`** — its value is an independent reading of the spec.
2. Write its findings to `qa/<feature>/audit.md`, grouped: Missing cases · Wrong expected · Not traceable to spec ·
   Duplicates · Checklist gaps · Coverage rules (boundary trio, negatives, edges, n/a disagreements) · Proposed checklist additions. Each finding: case id or spec ref, evidence (quoted cell), fix.
3. **Checkpoint 2**: show the dev the summary. Apply only the fixes they accept (edit `cases.json`, re-run
   `tc_xlsx.py write`). Add accepted checklist items to `qa/common-cases.md`.
4. Print the **Outputs** block (conventions): `audit.md`, updated Testcase Excel / `cases.json` if fixes were applied.
5. `status.json` → `{"step": "testcase-audit", "waiting_on": "dev approval"}` until approved, then `"approved"`.
