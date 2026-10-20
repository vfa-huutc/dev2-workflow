---
name: spec-diff
description: Compare a new spec version against the previous one for a feature, list changed items, impacted test cases and new questions, and update analysis without starting over. Use when the client sends a new spec version.
---

# spec-diff

Read `PLUGIN/docs/conventions.md` first.

Input: feature slug, new spec file (and which sheet replaces which, e.g. `_v1.5` → `_v1.6`).

1. Dump the new spec: `uv run PLUGIN/scripts/spec_xlsx.py <new> qa/<feature>/spec/dump-<ver>`.
2. Diff old vs new sheet text files cell by cell (`diff` on the `sheets/*.txt` pair) and compare their `visuals`
   (new/changed shapes → ask for screenshots as in spec-analyze step 4).
3. Map every changed cell range to spec items in `analysis.md` / `trace.json`; new content → new `S-` ids.
4. Write `spec-diff-<ver>.md`: per changed item — before/after (quote), impact, test cases affected (`trace.json`),
   proposed action (update case / new case / obsolete case), new questions.
5. Update `analysis.md` and `trace.json` in place (keep ids). Do **not** edit `cases.json`; the next
   `/dev2-workflow:testcase-gen` run applies the actions (it reads `spec-diff-<ver>.md`).
6. New questions → append to `qa.json` and run `/dev2-workflow:qa-questions` write step.
