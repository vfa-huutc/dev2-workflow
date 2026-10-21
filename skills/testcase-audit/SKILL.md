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
   `qa.json`, `qa/common-cases.md`, `coverage.md`, `scope.md` if it exists, and `qa/profile.md` (for its "Spec reading" section). **Do not give it `analysis.md`** — its value is an independent reading of the spec.
   Give it file paths only — not your analysis, not your opinion of the cases.
   - **Partial audit**: when testcase-gen applied a spec diff or Q&A answers since the last audit, also give it the case
     ids from those files' applied stamps (conventions): it audits those cases and the spec items they trace to, still
     reading the full spec sheets of those items.
   - **Large feature** (more than 20 spec items in scope): one auditor per group of whole sheets, about 15 items each,
     all dispatched in one message. Each gets every input above, the item ids it owns and its own output
     `qa/<feature>/audit-<nn>.md` (01, 02 …); then join them in order with `cat audit-??.md > audit.md` (never rewrite them).
2. Give it the output path `qa/<feature>/audit.md`; the agent writes its findings there itself (never paste or
   paraphrase them), grouped: Missing cases · Wrong expected · Not traceable to spec ·
   Duplicates · Checklist gaps · Coverage rules (boundary trio, negatives, edges, n/a disagreements) · Proposed checklist additions. Each finding: case id or spec ref, evidence (quoted cell), fix.
3. **Checkpoint 2**: show the dev the summary in two lists — **defects** (wrong expected, wrong ref, missing case for an
   item in scope, coverage-rule gaps) first, then **scope proposals** (cases for behaviour outside `scope.md` or only
   in code) — and the auditor's "needs code knowledge" items as questions for `qa.json`, not fixes. Apply only the fixes
   they accept in `cases.json` (testcase-gen rules: new cases take the next free id, with `kind` and `trace`; removed →
   `obsolete`), then run testcase-gen steps 4–5 — coverage gate, Excel write, `trace.json` `tc` — so a case added here
   shows in the report's coverage and in the affected cases of a code change. Add accepted checklist items to
   `qa/common-cases.md`.
4. Print the **Outputs** block (conventions): `audit.md`, updated Testcase Excel / `cases.json` / `trace.json` if fixes
   were applied.
5. `uv run PLUGIN/scripts/status.py set qa/<feature> testcase-audit "dev approval"` until approved, then
   `… testcase-audit approved` (`since` records the approval time).
