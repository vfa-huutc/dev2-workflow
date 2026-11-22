---
name: spec-analyze
description: Analyze a client spec (Excel, PDF, Word, Markdown, Figma, wiki pages) for one feature into analysis.md + trace.json, flagging images/shapes that need screenshots. Step 1 of dev2-workflow. Use when the user gives a spec file and a feature to test.
---

# spec-analyze

Read `PLUGIN/docs/conventions.md` first (PLUGIN = two directories above this skill's base directory).

Input: spec path, feature slug, explicit TASK workspace and optional sheet names. Resolve only missing values.
Engine on and no task → initialize documents-only via setup; engine off → legacy `status.json`; no source repo, app or DB is needed. Use the engine commands in
`PLUGIN/docs/local-workflow.md`; paths below are working documents inside WS, not an approval source.

**Resume after screenshots** (`analysis.md` present and the dev added screenshots): keep the dump and the sheet
pick at the top of `analysis.md` — do not re-ask it. Read the screenshots now in `spec/images/`, analyse only the areas
they cover (step 5: their items, `image: provided`), add new items, then step 7.

1. **Set up** `qa/<feature>/spec/`, copy the spec under a unique version/file name; never overwrite a pinned source copy.
   Read `qa/profile.md` if supplied (project conventions).
2. **Dump / read the spec** by source:
   - Excel: `uv run PLUGIN/scripts/spec_xlsx.py qa/<feature>/spec/<file> qa/<feature>/spec/dump` (+ `--hints` when
     `config.spec_hints` is set, here and on every `spec_diff.py` call — conventions "Spec hints")
     The dump keeps `~~struck~~` (removed) text and ` [comment: …]` (conventions), and extracts embedded pictures to
     `spec/dump/images/` — read them directly. To see what the client deleted in a sheet:
     `uv run PLUGIN/scripts/spec_diff.py qa/<feature>/spec/<file>` (lists struck text only); what the latest version
     changed (client version tags): `uv run PLUGIN/scripts/spec_diff.py qa/<feature>/spec/<file> --tag v1.5 --sheet "<sheet>"`.
     Rows marked `[red]` / `[fill …]` are likely recent changes — check them first and quote them in `analysis.md`.
   - PDF / images: Read tool, page by page. Word (.docx): the `docx` skill if available, else ask for a PDF export.
   - Markdown / text: copy each file with line numbers (`nl -ba f.md > spec/excerpts/<docNo>_<name>.txt`, docNo 01, 02 …);
     items and refs cite `<docNo> L<n>` so the auditor can quote them.
   - Figma: the Figma connector if connected (frames + text), else ask for exported PNG/PDF of each frame.
   - Wiki / ticket pages (Confluence, Backlog, Redmine…): the matching connector if connected, else ask for a PDF export.
   Copy every source file into `qa/<feature>/spec/`; record source + version/date in `analysis.md`.
3. **Pick sheets/pages** for this feature (Excel: from `dump/index.json`): prefer visible sheets with the highest `_vX.Y`;
   skip `WIP*`, `SheetN`, `*_BỎ`, hidden older versions. Show the list (sheet, version, why) and get the dev's OK.
   Record the pick at the top of `analysis.md` (`Sheets: <sheetNo> <name> …`): the auditor, golden-check and a resume read it.
4. **Visuals = checkpoint 0.** For every picked sheet with `visuals`, list each (sheet, `from`–`to` range, kind, any text
   inside the shape). Shape text is spec content too (often notes or open questions) — include it.
   Pictures with a `file` were extracted automatically: read them (they often hold file layouts or tables). Ask the dev
   to screenshot only what has no file — shapes, flowcharts, charts, groups, and a whole chart sheet (`"chartsheet":
   true` in `index.json`: a chart alone, no cells, no dump file) — into `qa/<feature>/spec/images/` named
   `<sheetNo>_<range>.png` (`<sheetNo>.png` for a chart sheet). Also look at pictures on hidden draft sheets of the same batch: they may fill gaps the
   picked sheet leaves blank.
   Read any screenshots provided. Do not analyse an area whose screenshot is missing — mark it.
   **No client spec** (only developer docs, tickets, READMEs, or the code): say so at the top of `analysis.md` and to the
   dev. Requirements come only from the written docs; behaviour found only in code (validation limits, messages) is
   **not** a requirement — list it under `## Unclear` as a question ("the code does X; is that intended?"). Agree the
   scope with the dev (which endpoints / screens, in or out) and write it to `qa/<feature>/scope.md` (in scope / out of scope lists);
   the auditor gets that file. Any feature may have one; with no client spec it is required.
   **From dm-plan** (`plans/<slug>/specs/F-nn.md`; also a "No client spec" feature): skip the step 3 pick — the
   inputs are the spec and its `F-nn-sources/`. Its `Scope` section is the scope the DM approved — write it to
   `scope.md` and only show it, do not ask again. Copy the spec and every file in `F-nn-sources/` into `spec/` (docNo
   01 = the spec, then the sources); its `Client quotes` cite those files by title, so map them to your docNos at the top
   of `analysis.md`. List its `Open questions` under `## Unclear` as `plan:Q-nnn — already with the client, do not ask`;
   its `Answered questions` are requirements, cited as `plan:Q-nnn`.
5. **Write `analysis.md`**: per spec item `S-<sheetNo>-<nn>` (PDF: `S-<pageNo>-<nn>`, Markdown/text: `S-<docNo>-<nn>`): title, source ref (sheet + cells),
   type `UI | API | Batch | Native` (native mobile app screens), flow/steps, inputs & params, DB tables (read/write, keys), branches & conditions, error codes + exact messages,
   external calls & retries. End with `## Visuals` (each: `image: provided|missing`) and `## Unclear` (raw notes for qa-questions).
   Quote on-screen text and messages verbatim in the spec's language.
6. **Write normalized `spec.json`** with every item. Record the selected version and `sources` containing TASK-relative
   paths to copied source/dump/image files; ingestion pins their bytes. Files must be inside TASK (`WS/qa/<feature>`).
   Later audit resolves this exact source; preserve sheet + full cell rectangle, not only row numbers.
   `UNCALCULATED FORMULA` / `requires_formula_review` means the value is unknown: retain the formula and ask for a
   recalculated/exported source or record the unresolved question. Never silently treat it as an empty requirement.
7. Engine task: `uv run PLUGIN/scripts/workflow_cli.py --workspace TASK ingest spec <spec.json>`, then `resume`;
   `trace.json` with testcase links is generated by finalize later. Legacy feature: write `trace.json` with every item
   (`qa`/`tc` empty for now) and `uv run PLUGIN/scripts/status.py set qa/<feature> spec-analyze screenshots` while
   screenshots are missing, else `… spec-analyze ""`. Missing screenshots → ask the dev: add them and resume, or continue
   now — the areas stay `image: missing` and qa-questions asks about them (legacy: `… spec-analyze "" notes="continued
   without screenshots: <ranges>"`). A legacy status.json may describe missing screenshots but cannot grant approval.
   Goal `analyze` proceeds to exact-revision analysis review and local closure.

Report: items found by type, visuals/formulas unresolved, and the engine's next action for the selected goal.
End with the **Outputs** block: `analysis.md`, `spec.json`, selected dump/source paths, TASK and engine next action.
