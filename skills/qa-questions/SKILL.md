---
name: qa-questions
description: Generate or update the Q&A Excel for the client / PM (in the client's language) from analysis.md, or read their answers back into the analysis. Step 2 of dev2-workflow.
---

# qa-questions

Read `PLUGIN/docs/conventions.md` first. Needs `qa/<feature>/analysis.md` (missing → `/dev2-workflow:spec-analyze`
first). Mode B (answers came back) needs the returned `QA_<feature>.xlsx` or the client's own workbook.
Use explicit TASK and the current spec/cases snapshots (`PLUGIN/docs/local-workflow.md`). New answers are ingested at
any stage, including after audit, run or closure. Do not wait for the old qa-questions status to become active again.

## Mode A — ask (no answers yet, or new unclear points)

1. From `analysis.md` (`## Unclear`, missing branches, contradictions between sheets/versions, undefined
   messages/codes/limits, visuals marked missing) build questions in `qa/<feature>/qa.json`:
   `no` (next `Q-nnn`), `target` (batch/screen + version), `spec_ref` (sheet + cells), `type`
   (Unclear | Contradiction | Missing | Confirm assumption), `question` = `{lang: text}` for every language in
   `config.language.docs` (client language first, full; others one line),
   `assumption` (our tentative reading so the client can answer "OK"), `priority` (High = blocks test cases).
   One question per row, one fact per question. Do not ask what the spec already answers.
2. **Client-language review pass**: re-read every question as a native business reader of `config.language.client`:
   natural, polite register for a client, no word order carried over from the team's language, spec terms copied
   exactly. Apply any extra rules in `qa/profile.md` (e.g. the client's politeness conventions). Fix, then:
3. `python3 -B PLUGIN/scripts/qa_xlsx.py write qa/<feature>/qa.json qa/<feature>/QA_<feature>.xlsx --lang <language.docs joined by ,>`
4. Each question lists the spec items it is about in `items` (`["S-01-03"]`). Ingest questions into TASK; finalize generates
   their trace links when cases exist. If the task has never had questions, `questions: []` proceeds without a client-answer
   checkpoint. Keep every previously ingested Q ID; withdrawal/supersession uses engine `retire-question` with actor,
   reason and current baseline (plus `--superseded-by` for an existing active successor). Retain its answer/history.
5. Print the **Outputs** block (conventions): `QA_<feature>.xlsx`, `qa.json`.
6. **Checkpoint 1**: tell the dev the file is ready for a PM / native-speaker skim and to send it. They may continue to
   testcase-gen with questions still Open (cases become assumptions). Before run/closure, record the human's assumptions
   approval against the exact finalized baseline through the engine; never infer that approval from a stale message.

## Mode B — answers arrived

1. `python3 -B PLUGIN/scripts/qa_xlsx.py read qa/<feature>/QA_<feature>.xlsx` — work on rows with status `Answered`.
   If the client answered in their own workbook instead, read it with `python3 -B PLUGIN/scripts/spec_diff.py --dump <file>`
   (cells, comments, shapes, struck text) and copy each answer into `qa.json` against its Q id. When that Q already has an
   answer cell in `QA_<feature>.xlsx`, add `answer_update: {actor, reason}` to the question so the writer replaces the cell
   with history instead of refusing the conflict.
2. Classify each answer against its `assumption`: **confirms** / **contradicts** / **partial** (quote the answer), stored as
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
     `obsolete`), for `/dev2-workflow:testcase-gen` to apply (it reads unapplied `qa-answers-*.md` like spec diffs);
   - **partial** remains `status: Partial` and unresolved; retain its Q link and assumption flag. Add any follow-up
     `Q-nnn` and link it to the same affected items/cases; do not lose the unresolved part when closing other facts.
4. Fully resolved `confirms/contradicts` rows with current answers may become `Closed`; partial/stale answers may not.
   Human answer cells are retained. Rewrite:
   `python3 -B PLUGIN/scripts/qa_xlsx.py write qa/<feature>/qa.json qa/<feature>/QA_<feature>.xlsx --lang <docs>`
5. Read the writer's current statuses/revision metadata back and merge by ID into the original JSON, preserving
   `items`, `resolution` and `retirement` (not workbook columns), then ingest questions through the
   engine. If case assumption/data/expected/trace changed, ingest cases and finalize too; contradicted cases go through
   testcase-gen first. An impacted unchanged case needs an explicit reconcile keep decision. Then resume.
   Canonical multilingual question fields live in `_dev2_meta`; unchanged display text restores the original language
   map. Any changed translation requires reconfirmation, including a language not displayed. Legacy multilingual
   workbooks without that metadata need one explicit reconfirmation. Retiring a Q does not clear case assumption flags.
   A retired Q comes back only through engine `reinstate-question` (actor, reason, current baseline).
   Print **Outputs**: Excel, questions/analysis/change proposals, finalized artifacts if any, current baseline/next action.
