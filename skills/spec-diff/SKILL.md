---
name: spec-diff
description: Compare a new spec version against the previous one for a feature, list changed items, impacted test cases and new questions, and update analysis without starting over. Use when the client sends a new spec version.
---

# spec-diff

Read `PLUGIN/docs/conventions.md` (skip if already in context this session) and an available `qa/profile.md`. Resolve WS/TASK explicitly; source copies stay inside TASK.

Input: feature slug, explicit TASK, new spec file, and which sheet replaces which (e.g. `…_v1.4` → `…_v1.5`; ask if unclear).
Resolve the old spec and source paths from TASK's current `inputs.spec` snapshot; no spec snapshot in TASK → this is a
first analysis: run `/dev2-workflow:spec-analyze` instead. A new spec may arrive at any stage,
including after approval/run/closure; ingest it before resume and never reuse prior approval by filename or stable TC id.

1. Copy the new file into `qa/<feature>/spec/` with a unique version/file name (keep prior source bytes) and dump it:
   `uv run PLUGIN/scripts/spec_xlsx.py qa/<feature>/spec/<new file> qa/<feature>/spec/dump-<ver>` (+ `--hints` when
   `config.spec_hints` is set, here and in step 2 — conventions "Spec hints"; a cell that only turned grey or white is
   tagged `[white text only]` or shows the new ` [fill grey …]` marker: check it against profile "Spec reading")
   (non-Excel specs: read old and new side by side page by page instead of steps 2–3's script).
2. **Content diff** with `spec_diff.py` (engine by Long: rows aligned by content, strikethrough-, comment-, shape- and
   picture-aware; never diff by cell coordinate):
   - versions side by side in one workbook: `uv run PLUGIN/scripts/spec_diff.py <book.xlsx> --sheets "<old sheet>" "<new sheet>" --json qa/<feature>/spec/diff-<ver>.json --trace <current-old-spec-snapshot.json>`
   - old and new workbooks: `uv run PLUGIN/scripts/spec_diff.py <old.xlsx> <new.xlsx> [--sheets "<old>" "<new>"] --json … --trace …`
     (without `--sheets` it diffs every sheet and reports added / removed / **renamed** sheets by content)
   - add `--pictures` to extract changed pictures (old and new) and read them.
   Each change is annotated with matching **old sheet and cell rectangle**; sheet removals/renames are explicit records.
   Missing sheet metadata in trace produces `annotation_warnings`: resolve it, never treat unrelated sheets as matches.
   Each change is annotated with the spec item(s) whose `ref` ranges contain it (old coordinates); `(new item?)` = outside
   every item. `[strikethrough only]` = the client deleted that requirement; `[new strikethrough]` = partly deleted;
   `[strikethrough removed]` = the strike was taken off, the requirement is back (reinstated, not deleted);
   `[strikethrough moved]` = same text but another part is struck now — re-read which part is deleted.
   A cell's text also carries ` [formula: =…]` (the calc rule behind a cached value), ` [list: …]` (dropdown choices),
   ` [link: …]` and ` [hidden format]`, so a changed rule, choice list or link is a change even when the shown value is not.
   `sheet X: hidden -> visible` = a version was reinstated by unhiding it. A line starting `!` … `paired by position`
   means that block was too large to align by content: an inserted row shifts the changes after it — read them with care.
   Read every CHANGED / ADDED / REMOVED cell in context (open the new sheet dump around it). Version notes the client added
   (e.g. `【v1.5】…` rows) explain intent — quote them.
   Compare the two sheets' `visuals` in `index.json`: new/changed shapes or images → ask for screenshots as in
   spec-analyze step 4. `sheet X: chart sheet — needs screenshot` (index.json `"chartsheet": true`) cannot be diffed:
   ask for a screenshot of the old and the new chart.
3. Check the item annotation of each change in context; content outside every existing item → a new item `S-<sheetNo>-<next nn>` (keep the old sheetNo prefix so ids stay stable).
4. Write `qa/<feature>/spec-diff-<ver>.md`: for each change — item id, before / after (quoted verbatim), meaning,
   impacted test cases (from `trace.json`), proposed action per case: `update expected` / `update data` / `new case (kind)`
   / `obsolete` / `none` (wording-only change), and new questions. Also list Q&A answers that this version settles.
5. Update working `analysis.md` and normalized `spec.json`: new wording/items, verified moved refs, source = new file +
   version + current TASK-relative `sources` list. Keep every id; preserve the old snapshot. Ingest spec through the engine; generated
   trace belongs to finalize, not an in-place edit. Do **not** edit `cases.json`; `/dev2-workflow:testcase-gen` applies the actions (it reads
   `spec-diff-*.md` not yet applied and marks the file `applied` at the end).
6. New questions → append to `qa.json` and run the `/dev2-workflow:qa-questions` write step.
7. Engine task: call `resume`; route impacted cases to testcase-gen. An impacted case retained unchanged needs an explicit
   `reconcile` keep decision with reason and matching `input_revision` (local-workflow.md); a Markdown `applied` marker
   alone is not proof. If another spec arrives before finalize, edits/keep decisions for the intermediate spec do not
   reconcile the latest input. Finalize after current case updates. Refresh proposal and patch reviews against the new
   baseline before any issue retest. Issues whose primary cases are all obsolete have an explicit `retire-issue` route;
   obsolete smoke IDs require `configure-selection`, actor/reason/current revision, then finalize and reapprove.
   Legacy feature: `uv run PLUGIN/scripts/status.py set qa/<feature> spec-diff testcase-gen version=<ver>` — or
   `… spec-diff screenshots version=<ver>` while step 2's screenshots are missing: list them and ask the dev to add them
   (then finish the changes they cover) or continue without them (those changes become new questions; `… spec-diff
   testcase-gen` with `notes=`).
   Print **Outputs**: diff report/JSON, new dump, analysis, spec input, TASK baseline and impacted case IDs.
