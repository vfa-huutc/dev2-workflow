---
name: qa-questions
description: Generate or update the Q&A Excel for the client / PM (in the client's language) from analysis.md, or read their answers back into the analysis. Step 2 of dev2-workflow.
---

# qa-questions

Read `PLUGIN/docs/conventions.md` first.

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
4. Link `trace.json` items to their Q ids. `status.json` → `{"step": "qa-questions", "waiting_on": "client answers"}`.
5. Print the **Outputs** block (conventions): `QA_<feature>.xlsx`, `qa.json`.
6. **Checkpoint 1**: tell the dev the file is ready for a PM / native-speaker skim and to send it. They may continue to
   testcase-gen with questions still Open (cases become assumptions).

## Mode B — answers arrived

1. `uv run PLUGIN/scripts/qa_xlsx.py read qa/<feature>/QA_<feature>.xlsx`
2. For each answered question: update `analysis.md` (cite `Q-nnn`), list impacted test cases from `trace.json`/`cases.json`,
   set `impacted_tc` in `qa.json`, rewrite → step 3 above. Answers that contradict an assumption → those cases must
   be regenerated (tell the dev to run testcase-gen).
