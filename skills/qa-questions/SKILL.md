---
name: qa-questions
description: Generate or update the Q&A Excel for the client / PM (in the client's language) from analysis.md, or read their answers back into the analysis. Step 2 of dev2-workflow.
---

# qa-questions

Read `PLUGIN/docs/conventions.md` first. Needs `qa/<feature>/analysis.md` (missing → `/dev2-workflow:spec-analyze`
first). Mode B (answers came back) needs the returned `QA_<feature>.xlsx`.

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
3. `uv run PLUGIN/scripts/qa_xlsx.py write qa/<feature>/qa.json qa/<feature>/QA_<feature>.xlsx --lang <language.docs joined by ,>`
4. Each question lists the spec items it is about in `items` (`["S-01-03"]`); add its id to those items' `qa` in
   `trace.json` (cases do not exist yet — do not wait for them). `status.json` → `{"step": "qa-questions", "waiting_on": "client answers"}`.
5. Print the **Outputs** block (conventions): `QA_<feature>.xlsx`, `qa.json`.
6. **Checkpoint 1**: tell the dev the file is ready for a PM / native-speaker skim and to send it. They may continue to
   testcase-gen with questions still Open (cases become assumptions).

## Mode B — answers arrived

1. `uv run PLUGIN/scripts/qa_xlsx.py read qa/<feature>/QA_<feature>.xlsx` — work on rows with status `Answered`.
   If the client answered in their own workbook instead, read it with `uv run PLUGIN/scripts/spec_diff.py --dump <file>`
   (cells, comments, shapes, struck text) and copy each answer into `qa.json` against its Q id.
2. Classify each answer (conventions `qa-answers-<date>.md`): its `class` (decided / pending / dropped / conflict) and,
   against its `assumption`, **confirms** / **contradicts** / **partial** (quote the answer).
3. For each answered question:
   - update `analysis.md` (cite `Q-nnn` and the answer verbatim); the item is no longer in `## Unclear`;
   - find impacted cases: every case whose `trace` contains the Q id (`cases.json`) — write them to `impacted_tc`;
   - **confirms** → in `cases.json` remove the Q from the case's open questions: `assumption` becomes false when no other
     Open Q remains in its trace (keep the Q id in `trace` for history);
   - **contradicts / partial** → work out the cases whose data/expected must change and the new behaviour;
   - **pending** → the question stays Open (dependent cases stay assumptions); **conflict** → ask the dev to settle it
     before any case changes;
   - a follow-up question needed → add a new `Q-nnn` (Mode A rules).
   Write every processed answer to `qa/<feature>/qa-answers-<date>.md` (shape in conventions), with an action per
   impacted case (`none` when a confirm only clears the assumption). `/dev2-workflow:testcase-gen` applies it like a
   spec diff.
4. Set the processed rows' `status` to `Closed` in `qa.json` (human answer cells are never overwritten), then rewrite:
   `uv run PLUGIN/scripts/qa_xlsx.py write qa/<feature>/qa.json qa/<feature>/QA_<feature>.xlsx --lang <docs>`
5. `status.json` → `{"step": "qa-questions", "waiting_on": "testcase-gen", "answers": "qa-answers-<date>.md", "open": [<Q ids
   still Open, incl. new follow-ups>]}`. Follow-ups go to the client with the rewritten file; the flow continues meanwhile.
6. Print the **Outputs** block: `QA_<feature>.xlsx`, `qa.json`, `analysis.md`, `qa-answers-<date>.md`, `cases.json`;
   next step `/dev2-workflow:testcase-gen` (it applies the answers file and rewrites the Excel).
