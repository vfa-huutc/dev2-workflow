---
name: testcase-gen
description: Generate or update test cases in the team Excel format (Testcase_template.xlsx) from analysis.md, Q&A and the common-case checklist. Step 3 of dev2-workflow.
---

# testcase-gen

Read `PLUGIN/docs/conventions.md` and `qa/profile.md` ("Test case style") first. If `config.testcase_reference` is set,
dump it and read its example sheets so the wording matches:
`uv run PLUGIN/scripts/spec_xlsx.py <config.testcase_reference> qa/<feature>/spec/ref-dump`

Inputs: `qa/profile.md`, `analysis.md`, `qa.json` (answers + open questions), `qa/common-cases.md`, `trace.json`, existing `cases.json`
(if any), any `spec-diff-*.md` not yet applied.

1. For each spec item, write cases covering: happy path, every branch/condition, every error code, boundaries
   (lengths, amounts, dates, counts), retries/timeouts, DB effects; plus every applicable common-case checklist item
   expanded per process/screen.
2. Each case: `type` (UI/API/Batch/Native, from the spec item), `large` (Process / screen flow), `medium` (Step / check group), `small` (the condition, with error code),
   `pre`, `data` (concrete values), `steps`, `expected` = list of **atomic** expectations (each one checkable on the
   screen, response, DB or log; copy on-screen text and messages verbatim from the spec), `trace` (`S-…; Q-…`), `assumption`.
3. **Stable ids**: keep existing ids for the same case; new cases take the next `TC-<feature>-nnnn`; removed → `obsolete: true`.
4. Write `qa/<feature>/cases.json`, then
   `uv run PLUGIN/scripts/tc_xlsx.py write qa/<feature>/cases.json qa/<feature>/Testcase_<feature>.xlsx --project "<config.project>"`
   (add `--template <config.testcase_template>` and `--layout <config.testcase_layout>` when set)
5. Update `trace.json` (`tc` per item, `assumption_only` when every case of the item is an assumption).
6. Optional: summarise user-level scenarios in the `User cases` sheet only if the dev asks.

Report: cases per spec item, assumption cases (with Q ids), checklist items not applicable (and why), then the **Outputs**
block (conventions): Testcase Excel, `cases.json`, `trace.json` (absolute paths). Next: `/dev2-workflow:testcase-audit`.
