---
name: qa-questions
description: Generate or update the Q&A Excel for the client / PM (in the client's language) from analysis.md, or read their answers back into the analysis. Step 2 of dev2-workflow.
---

# qa-questions

Read `PLUGIN/docs/conventions.md` first. Needs `qa/<feature>/analysis.md` (missing → `/dev2-workflow:spec-analyze`
first). Mode B (answers came back) needs the returned `QA_<feature>.xlsx`, saved over the one in `qa/<feature>/`, or the
client's own workbook; it runs at any step of the flow — answers often arrive after the cases or even a run exist.
Engine tasks: use explicit TASK and the current spec/cases snapshots (`PLUGIN/docs/local-workflow.md`); new answers are
ingested at any stage, including after audit, run or closure. Do not wait for the old qa-questions status to become active again.

## Mode A — ask (no answers yet, or new unclear points)

1. From `analysis.md` (`## Unclear`, missing branches, contradictions between sheets/versions, undefined
   messages/codes/limits, visuals marked missing) build questions in `qa/<feature>/qa.json`:
   `no` (next `Q-nnn`), `target` (batch/screen + version), `spec_ref` (sheet + cells), `type`
   (Unclear | Contradiction | Missing | Confirm assumption), `question` = `{lang: text}` for every language in
   `config.language.docs` (client language first, full; others one line),
   `assumption` (our tentative reading so the client can answer "OK"), `priority` `High | Mid | Low` (High = blocks test cases). A
   `## Unclear` line marked `plan:Q-nnn` (already with the client through the DM plan) is not asked again: write its
   mirror question as conventions "IDs" says. `spec_ref` of a feature from a DM plan: the client quote's date and
   document title, or 「計画Q&A Q-nnn」 — never the plan file or `plan:` notation.
   One question per row, one fact per question. Do not ask what the spec already answers.
2. **Client-language review pass**: re-read every question as a native business reader of `config.language.client`:
   natural, polite register for a client, no word order carried over from the team's language, spec terms copied
   exactly. Apply any extra rules in `qa/profile.md` (e.g. the client's politeness conventions). Fix, then:
3. `uv run PLUGIN/scripts/qa_xlsx.py write qa/<feature>/qa.json qa/<feature>/QA_<feature>.xlsx --lang <language.docs joined by ,>`
4. Each question lists the spec items it is about in `items` (`["S-01-03"]`). Engine task: ingest questions into TASK;
   finalize generates their trace links when cases exist. Legacy feature: add its id to those items' `qa` in `trace.json`
   (cases do not exist yet — do not wait for them) and `uv run PLUGIN/scripts/status.py set qa/<feature> qa-questions "client answers"`.
   Keep every previously ingested Q ID; withdrawal/supersession uses engine `retire-question` with actor,
   reason and current baseline (plus `--superseded-by` for an existing active successor). Retain its answer/history.
5. Print the **Outputs** block (conventions): `QA_<feature>.xlsx`, `qa.json`.
6. **Checkpoint 1**: tell the dev the file is ready for a PM / native-speaker skim and to send it. Legacy feature: when
   the dev continues with questions still Open, `uv run PLUGIN/scripts/status.py set qa/<feature> qa-questions testcase-gen`. They may continue to
   testcase-gen with questions still Open (cases become assumptions). Before run/closure, record the human's assumptions
   approval against the exact finalized baseline through the engine; never infer that approval from a stale message.
**No questions** (the spec answers everything): write no file, say so and go on to `/dev2-workflow:testcase-gen` — there is
nothing to wait for (engine: `questions: []` proceeds without a client-answer checkpoint; legacy:
`status.py set qa/<feature> qa-questions testcase-gen`).

## Mode B — answers arrived

1. `uv run PLUGIN/scripts/qa_xlsx.py read qa/<feature>/QA_<feature>.xlsx` — work on rows whose answer `qa.json` does not
   hold yet (new or changed; the client may leave the status `Open`) — `status.py next` lists them as `answers_new`.
   If the client answered in their own workbook instead, read it with `uv run PLUGIN/scripts/spec_diff.py --dump <file>`
   (cells, comments, shapes, struck text) and copy each answer into `qa.json` against its Q id. When that Q already has an
   answer cell in `QA_<feature>.xlsx`, add `answer_update: {actor, reason, replaces: "<the workbook answer being replaced>"}`
   to the question so the writer replaces the cell with history instead of refusing the conflict. It is one-shot: once
   applied it is a no-op, and if the client has since typed a newer answer the same update is refused again — read first.
   The writer also refuses an export when the client cleared an answer cell or edited a question cell: read the workbook,
   merge, then export. Columns are found by header text, so a client may add columns; a missing header is refused.
2. Classify each answer (conventions `qa-answers-<date>.md`): its `class` (decided / pending / dropped / conflict) and,
   against its `assumption`, **confirms** / **contradicts** / **partial** (quote the answer), stored as
   `resolution`. A workbook's `artifact_metadata.needs_reconfirmation` means the answer belongs to an older question:
   retain its visible answer/history, request explicit reconfirmation, and supply matching `reconfirmed_revision` to the
   writer only after that decision. Do not close the question merely because an old answer says “OK”.
3. For each answered question:
   - update `analysis.md` (cite `Q-nnn` and answer verbatim); remove only fully resolved facts from `## Unclear`;
   - find impacted cases: every case whose `trace` contains the Q id (`cases.json`) — write them to `impacted_tc`;
   - **confirms** → in `cases.json` remove the Q from the case's open questions: `assumption` becomes false when no other
     Open Q remains in its trace (keep the Q id in `trace` for history);
   - **contradicts / partial** → list the cases whose data/expected must change and the new behaviour, in
     `qa/<feature>/qa-answers-<date>.md` with action per case (`update expected` / `update data` / `new case` /
     `obsolete`; `none` when a confirm only clears the assumption), for `/dev2-workflow:testcase-gen` to apply (it reads
     unapplied `qa-answers-*.md` like spec diffs);
   - **partial** remains `status: Partial` and unresolved; retain its Q link and assumption flag. Add any follow-up
     `Q-nnn` and link it to the same affected items/cases; do not lose the unresolved part when closing other facts.
   - **pending** → the question stays Open (dependent cases stay assumptions); **conflict** → ask the dev to settle it
     before any case changes; a conflict not settled yet is not processed: leave its answer out of `qa.json`, so it shows up again.
4. Fully resolved `confirms/contradicts` rows with current answers may become `Closed`; partial/stale answers may not.
   Record each processed answer verbatim in `answer` (that is how `status.py` tells processed answers from new ones).
   Human answer cells are retained. Rewrite:
   `uv run PLUGIN/scripts/qa_xlsx.py write qa/<feature>/qa.json qa/<feature>/QA_<feature>.xlsx --lang <docs>`
5. Engine task: read the writer's current statuses/revision metadata back and merge by ID into the original JSON, preserving
   `items`, `resolution` and `retirement` (not workbook columns), then ingest questions through the
   engine. If case assumption/data/expected/trace changed, ingest cases and finalize too; contradicted cases go through
   testcase-gen first. An impacted unchanged case needs an explicit reconcile keep decision. Then resume.
   Legacy feature: `uv run PLUGIN/scripts/status.py set qa/<feature> qa-questions testcase-gen answers=qa-answers-<date>.md`
   (questions still open, incl. new follow-ups, are read from `qa.json`); follow-ups go to the client with the rewritten
   file, the flow continues meanwhile.
   Canonical multilingual question fields live in the workbook's sidecar `QA_<feature>.xlsx.dev2-meta.json` (in WS, never
   sent to the client); unchanged display text restores the original language
   map. Any changed translation requires reconfirmation, including a language not displayed. Legacy multilingual
   workbooks without that metadata need one explicit reconfirmation. Retiring a Q does not clear case assumption flags.
   A retired Q comes back only through engine `reinstate-question` (actor, reason, current baseline).
   Print **Outputs**: Excel, questions/analysis/change proposals, `qa-answers-<date>.md`, finalized artifacts if any, current baseline/next action.
