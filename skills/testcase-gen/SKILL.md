---
name: testcase-gen
description: Generate or update test cases in the team Excel format (Testcase_template.xlsx) from analysis.md, Q&A and the common-case checklist. Step 3 of dev2-workflow.
---

# testcase-gen

Read `PLUGIN/docs/conventions.md` and `qa/profile.md` ("Test case style") if supplied. Use explicit TASK and current
spec/questions/cases snapshots; documents-only needs no runtime setup. If `config.testcase_reference` is set,
dump it and read its example sheets so the wording matches:
`python3 -B PLUGIN/scripts/spec_xlsx.py <config.testcase_reference> qa/<feature>/spec/ref-dump`

Inputs: current spec snapshot, `analysis.md`, `qa.json` (answers + open questions), optional project profile/common-case
checklist (otherwise the plugin's generic checklist), finalized trace if available, existing `cases.json`
(if any), any `spec-diff-*.md` not yet applied. `qa.json` missing → generate without it (open points become assumption cases).

**Existing test cases instead of generating** (a hand-written sheet from the team or client): import them —
`python3 -B PLUGIN/scripts/tc_xlsx.py import "<their.xlsx>" qa/<feature>/Testcase_<feature>.xlsx --sheet "<sheet>" --feature <feature> [--layout qa/testcase-layout.json] > qa/<feature>/cases.json`
(the VFA layout is the default; another layout → `qa/testcase-layout.json` as in setup). The original file is never
touched; results go into the working copy. Then set `kind` on every case, `trace` to spec items when a spec exists,
mark cases you cannot automate, ingest and finalize through the engine, and run coverage as information (an imported set
may not cover every kind — list the gaps for the dev rather than inventing cases). The engine still requires the
independent audit approval before any run is recorded.

1. **Coverage rules (mandatory — `tc_xlsx.py coverage` enforces them).** For every spec item write:
   - **happy** — the normal successful flow(s); one per distinct successful outcome.
   - **boundary** — boundary-value analysis for **every** limit the item has: numbers, amounts, lengths, counts, dates,
     times, ids, formats. For each limit test the trio **just below / exactly at / just above** (min−1, min, min+1 and
     max−1, max, max+1; cutoff−1 unit, cutoff, cutoff+1 unit, using the smallest unit the data type stores — e.g. ms for
     datetime2, 3.33 ms for SQL `datetime`, 1 for integers, 1 char for strings). Include 0 / 1 / many for counts and
     the leading-zero / month-end / year-end / leap-day forms of dates when the item formats or computes dates.
   - **edge** — unusual but valid situations: empty / NULL / missing optional data, no target rows, duplicates and
     re-runs (idempotency), several records per entity, consecutive holidays / non-working days, full-width or max-length
     text, decimal amounts and rounding, records from other dates or statuses that must be ignored.
   - **negative** — every condition evaluated false (one case per condition, varying one factor at a time — equivalence
     partitions), every error code / message, invalid input, missing auth / permission, external call failure.
   Expand every applicable common-case checklist item (`qa/common-cases.md`) per process/screen as well.
   Set `kind` on every case (`happy | edge | boundary | negative`). A kind that truly cannot apply to an item goes in
   `qa/<feature>/coverage.md` as `- <S-id> <kind>: n/a — <reason>` (or `<S-id> all: n/a — …` for informational items).
2. Each case: `kind`, `type` (UI/API/Batch/Native, from the spec item), `large` (Process / screen flow), `medium` (Step / check group), `small` (the condition, with error code),
   `pre`, `data` (concrete values), `steps`, `expected` = list of **atomic** expectations (each one checkable on the
   screen, response, DB or log; copy on-screen text and messages verbatim from the spec), `trace` (`S-…; Q-…`), `assumption`.
3. **Stable ids**: keep existing ids for the same case; new cases take the next `TC-<feature>-nnnn`; removed → `obsolete: true`.
   **Spec diffs and Q&A answers**: apply every `spec-diff-*.md` and `qa-answers-*.md` not marked `applied` — do each proposed action (update expected/data, new
   case with its kind, obsolete), add the version to the case `trace` (`S-…; v1.5`), then add `Status: applied <date>` at
   the top of that file. Re-run coverage afterwards (a changed limit needs its boundary trio again).
4. Write working `qa/<feature>/cases.json`, then check coverage against the current normalized spec — fix every gap
   (add cases or justify n/a) until it exits 0:
   `python3 -B PLUGIN/scripts/tc_xlsx.py coverage qa/<feature>/cases.json --na qa/<feature>/coverage.md --trace <current-spec.json>`.
   Finalize below performs the authoritative export. Custom template/layout paths must be configured relative to TASK
   at init; the engine pins their bytes and preserves the client layout. Never replace a pinned template silently.
5. Ingest cases/questions and coverage reasons (`{"text":"<coverage.md contents>"}`) through
   `python3 -B PLUGIN/scripts/workflow_cli.py --workspace TASK ingest <kind> <input.json>`, then `finalize`.
   The engine rebuilds trace links/coverage/Excel together; use the returned finalized artifact paths. This is required
   after **every** change, including audit fixes, assumption-only edits and partial regeneration. A stable ID does not
   make its previous approval/result valid after semantic changes. An impacted unchanged case requires a justified
   reconcile keep decision against the changed input revision. Regenerate `cases.gen.ts` from finalized cases when a
   runner is configured; it includes case revisions as well as exact titles/Expected lines.
6. Call engine `resume` and show its current baseline/next action; legacy status.json is informational only.
7. Optional: summarise user-level scenarios in the `User cases` sheet only if the dev asks.

Report: the coverage matrix (spec item × kind), assumption cases (with Q ids), n/a entries with reasons, checklist items
not applicable (and why), then the **Outputs** block (conventions): Testcase Excel, `cases.json`, `coverage.md`,
   finalized `trace.json` and TASK baseline (absolute paths).

**Continue to the independent audit** when the overall flow is already authorized; otherwise suggest it after standalone
generation. This also applies after spec-diff or Q&A regeneration:
> Next: run `/dev2-workflow:testcase-audit` — an independent agent re-reads the original spec (not my analysis) and checks
> these cases for missing / wrong / untraceable cases and coverage gaps. Run it now?
Do not move on to `/dev2-workflow:test-run` before the audit has run and the dev has approved its fixes
(after a partial re-generation, the audit may be limited to the changed and new cases).
