---
name: spec-diff
description: Compare a new spec version against the previous one for a feature, list changed items, impacted test cases and new questions, and update analysis without starting over. Use when the client sends a new spec version.
---

# spec-diff

Read `PLUGIN/docs/conventions.md` and `qa/profile.md` first. Resolve WS (conventions); all paths are inside WS.

Input: feature slug, new spec file, and which sheet replaces which (e.g. `…_v1.4` → `…_v1.5`; ask if unclear).
Needs the earlier `analysis.md` + `trace.json` of the feature; none → this is a first analysis: run `/dev2-workflow:spec-analyze` instead.

1. Copy the new file into `qa/<feature>/spec/` and dump it:
   `uv run PLUGIN/scripts/spec_xlsx.py qa/<feature>/spec/<new file> qa/<feature>/spec/dump-<ver>` (+ `--hints` when
   `config.spec_hints` is set, here and in step 2 — conventions "Spec hints"; a cell that only turned grey or white is
   tagged `[white text only]` or shows the new ` [fill grey …]` marker: check it against profile "Spec reading")
   (non-Excel specs: read old and new side by side page by page instead of steps 2–3's script).
2. **Content diff** with `spec_diff.py` (engine by Long: rows aligned by content, strikethrough-, comment-, shape- and
   picture-aware; never diff by cell coordinate):
   - versions side by side in one workbook: `uv run PLUGIN/scripts/spec_diff.py <book.xlsx> --sheets "<old sheet>" "<new sheet>" --json qa/<feature>/spec/diff-<ver>.json --trace qa/<feature>/trace.json`
   - old and new workbooks: `uv run PLUGIN/scripts/spec_diff.py <old.xlsx> <new.xlsx> [--sheets "<old>" "<new>"] --json … --trace …`
     (without `--sheets` it diffs every sheet and reports added / removed / **renamed** sheets by content)
   - add `--pictures` to extract changed pictures (old and new) and read them.
   Each change is annotated with the spec item(s) whose `ref` ranges contain it (old coordinates); `(new item?)` = outside
   every item. `[strikethrough only]` = the client deleted that requirement; `[new strikethrough]` = partly deleted.
   Read every CHANGED / ADDED / REMOVED cell in context (open the new sheet dump around it). Version notes the client added
   (e.g. `【v1.5】…` rows) explain intent — quote them.
   Compare the two sheets' `visuals` in `index.json`: new/changed shapes or images → ask for screenshots as in
   spec-analyze step 4.
3. Check the item annotation of each change in context; content outside every existing item → a new item `S-<sheetNo>-<next nn>` (keep the old sheetNo prefix so ids stay stable).
4. Write `qa/<feature>/spec-diff-<ver>.md`: for each change — item id, before / after (quoted verbatim), meaning,
   impacted test cases (from `trace.json`), proposed action per case: `update expected` / `update data` / `new case (kind)`
   / `obsolete` / `none` (wording-only change), and new questions. Also list Q&A answers that this version settles.
5. Update `analysis.md` and `trace.json` in place: new wording, new items, refs moved by `row_shift`, source = new file +
   version. Keep every id. Do **not** edit `cases.json`; `/dev2-workflow:testcase-gen` applies the actions (it reads
   `spec-diff-*.md` not yet applied and marks the file `applied` at the end).
6. New questions → append to `qa.json` and run the `/dev2-workflow:qa-questions` write step.
7. `uv run PLUGIN/scripts/status.py set qa/<feature> spec-diff testcase-gen version=<ver>` — or `… spec-diff screenshots
   version=<ver>` while step 2's screenshots are missing: list them and ask the dev to add them (then finish the
   changes they cover) or continue without them (those changes become new questions; `… spec-diff testcase-gen`
   with `notes=`). Print the **Outputs** block
   (conventions): `spec-diff-<ver>.md`, `spec/diff-<ver>.json`, `spec/dump-<ver>/`, updated `analysis.md`, `trace.json`.
