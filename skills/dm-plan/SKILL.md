---
name: dm-plan
description: Turn a client's ideas from scattered sources (chats, emails, meeting notes, docs, screenshots) into a plan for the DM - restated goal, feature list with scope and dependencies, decisions to make, client questions (Q&A Excel), risks/assumptions and a rough size - before any spec exists. Step 0 of dev2-workflow; each approved feature then goes to spec-analyze. Use when a DM or PM asks to plan, scope or organise client requests.
---

# dm-plan

Read `PLUGIN/docs/conventions.md` first (PLUGIN = two directories above this skill's base directory); its engine,
run and deploy parts do not apply here, and `local-workflow.md` is not needed.

Input: a plan slug (kebab-case) and optionally extra files, links or pasted text. Output folder `PLAN = WS/plans/<slug>/`.
The DM drops sources into `PLAN/knowledge-base/`, one place per plan; the skill never edits or deletes anything there.
**WS**: inside a project repo with a `~/.dev2-workflow/projects.json` entry → that WS. Otherwise ask the DM once for a
folder, check it is outside git (`git -C <dir> rev-parse` fails), and if it has no `dev2-workflow.config.json`, write
`{"project": "<name>", "language": {"client": "<code>", "docs": ["<client>", "<DM language>"]}}` after asking the
project name, the client's language and the DM's language (one question).
Talk to the DM, and write every PLAN file, in the DM's language; quotes stay in the source language.

**Rule for every step: nothing becomes a requirement unless a source says it.** Our reading is an assumption, a gap is a
question. Never invent a feature, a number or a date. A proposal we make (a send time, a default) is allowed only as a
labelled assumption in a question, never as a fact in the plan.

**Status** (first line under the title of `plan.md`): `knowledge-base` · `P0` · `planning` · `review`. Per feature,
the `## Features` table has a `state` column: `review | approved | handed-off`. Step 0 writes `plan.md` with
`Status: knowledge-base`; steps 1-3 keep it until P0. **Resume** reads both: new knowledge-base files → step 1 for those
only, then redo steps 3-7, list what changed and ask again for any `approved` / `handed-off` feature they change; a
returned Q&A workbook → step 7; features `approved` → step 8; otherwise continue the step the Status names. A DM's
approval in chat sets the feature's `state` to `approved`.

0. **Knowledge base.** `PLAN/knowledge-base/` missing → create it from `knowledge-base-template/` next to this skill:
   its `README.md`, the empty folders it lists and an empty `links.md`. Copy any files or pasted text the DM already gave
   into the matching folder. Tell the DM the path and the README checklist (translated), print Outputs with only the
   knowledge-base path, and stop until they say it is filled.
1. **Index.** Files stay where the DM put them; nothing is copied. `README.md` and an empty `links.md` are not sources.
   Every other knowledge-base file whose `sha256` is not yet in `PLAN/sources.md` gets the next `nn` (`01`…; an edited
   file gets a new `nn` — warn the DM, its old extract stays). `PLAN/sources.md` is a table:
   `nn | path (relative to PLAN) | sha256 | kind | author | date | internal`. `author`: the writer, or every participant
   for minutes and chats; `date`: the day, or the first – last day for a thread. Files in `07_internal/` get `internal: yes`.
   `links.md` entries: the matching connector (Slack, Google Chat, Gmail, Confluence, Backlog, Figma, meeting
   transcripts) if connected, else ask for an export into the knowledge base. Images and PDFs are read page by page.
   Report to the DM what the knowledge base lacks against its README checklist, plus anything visibly cut (a thread
   that starts mid-conversation, a meeting referred to but missing), and ask once whether to go on.
2. **Extract.** One reader per source, same schema. Use parallel subagents (general-purpose, each given only its file
   and this step) when the sources total more than about 1,500 lines or 6 files; otherwise read them yourself. Line refs
   come from `nl -ba`. Write `PLAN/extracts/<nn>.md`, starting with:
   `# <nn> <file> — <kind>, <author>, <date>` · `Reliability: client's own words | minutes | internal notes (second-hand)` ·
   `Internal: yes|no`. Then:
   - `asks`: what the client wants, verbatim quote + `<nn> L<line>` (or page/timestamp), date, who said it
     (`unattributed` when the minutes do not say)
   - `decided`: anything agreed (who, when)
   - `open`: questions raised and not answered
   - `numbers`: deadlines, budgets, volumes, limits, users
   - `out`: anything said to be out of scope or later
   Hedges ("maybe", 「まだアイデア段階」) stay in the quote. A reader only reports; it does not merge across sources.
3. **Merge.** Combine the extracts into `PLAN/items.md`, table
   `R | class | status | request (quote) | sources | note`, one row per request `R-nnn`:
   - `class`: `feature | change | constraint | question | later | out-of-scope`. `constraint` = a date, platform,
     language or volume that bounds features; `later` = moved to a later phase (not dropped).
   - `status`: `open | conflict | resolved (<Q-nnn or newer source ref>) | exists`. The newer statement wins **only** when the newer source
     says it replaces the older one; otherwise `conflict`, quoting both.
   - Dedupe against features the project already has (`WS/qa/*/analysis.md` if present) → `exists`.
   - Anything found only in a second-hand source (internal notes, a competitor the client "likes"), whether an ask or an
     "out", is a `question` to confirm. A note marked "do not quote" is `out-of-scope` with note `internal`: in
   `plan.md` only, never asked.
   Below the table, `## Facts` lists context that is not a request (store count, members, plans), with refs.
4. **Restate (checkpoint P0).** `Status: P0`. Write the top of `plan.md`: the client's goal in 3-5 plain sentences,
   who the users are, what success looks like (no source says it → write `unknown`, or our assumption labelled as such,
   and ask it in step 6), and anything that contradicts it. Show it to the DM and stop. A wrong goal here wrongs the
   whole plan. The DM confirms or edits it → `Status: planning`.
5. **Plan.** Finish `plan.md`:
   - `## Features`: per feature `F-nn` - title, a proposed kebab-case feature slug, `state`, the `R-` ids it covers,
     in / out of scope, depends on, how we will know it is done (acceptance in one or two lines), size with the reason,
     source refs. Size is relative (`S` ≈ one screen or one rule, `M` ≈ a flow of a few screens or one integration,
     `L` ≈ several flows or integrations) or `?` when the sources cannot support it; never a man-day number unless the
     DM gives the team's rule.
   - `## Order`: a dependency list (or Mermaid graph) and a suggested order; the DM decides.
   - `## Decisions`: for each call the DM or client must make - the call, the options, our pick, evidence, risk. Write
     `unknown` where it is unknown.
   - `## Risks & assumptions`: each assumption names the `R-` / `F-` it affects.
   - `## Out of scope` and `## Later`: with the source that said so.
   - `## Missing info`: a table of every topic below with `covered (ref) | partial | missing` and the action (client
     question `Q-nnn` or `ask internally` — sales / manager): goal and problem, users and roles, platforms, languages,
     deadline and why, budget, existing systems and data, integrations (login, payment, notifications, external APIs),
     volumes and peak load, security / personal data, who operates it after release, acceptance (who signs off and how).
   Every line cites `R-nnn` or a source ref.
   Internal-only facts (budget hints, "do not quote" notes) stay in `plan.md`; never put them in client questions.
   A fact the client said that we only have in an internal note may be used, but ask it as a `Confirm assumption`
   question without citing the note.
6. **Client questions.** Every `question`, `conflict`, `?` size, open decision and missing topic that needs the client
   becomes a row in `PLAN/qa.json` in the qa-questions format: `no` `Q-nnn`; `target` = `F-nn <title>` or `全体` /
   `Overall` in the client's language; `spec_ref` = something the client recognises (`2026-10-02 キックオフ議事録`,
   `10/20 Slack`), never an internal file or a `nn` ref; `type`; `question` per `config.language.docs`; `assumption`
   in the client's language — our reading, or 「想定はございません。ご教示ください。」 when we have none; a missing topic
   has `spec_ref` 「—」;
   `priority` `High | Mid | Low`; `items` = the `R-` ids (`[]` for a missing topic).
   Every "our pick" in `## Decisions` equals the matching question's `assumption` and cites its `Q-nnn`; check it.
   Do the client-language review pass from `/dev2-workflow:qa-questions` step 2, then
   `uv run --offline PLUGIN/scripts/qa_xlsx.py write PLAN/qa.json PLAN/QA_<slug>.xlsx --lang <language.docs joined by ,>`
   (drop `--offline` only if the DM allows a download).
7. **Checkpoint P1.** `Status: review`. Show: features by size and state, open decisions, conflicts, question count by
   priority, assumptions we proposed that no source backs (the DM checks them before sending), and `ask internally`
   items. Stop. The DM edits `plan.md` directly or tells you what to change; the DM sends the Q&A.
   **Answers came back** (the DM saves the returned workbook over `PLAN/QA_<slug>.xlsx`): run qa-questions Mode B
   steps 1, 2 and 4 only (read, classify, rewrite the workbook) on `PLAN/qa.json`; an answer to a 「想定はございません」
   question is `decided` with resolution `confirms` (it confirms nothing changed; no case exists yet). Skip Mode B
   step 3 and do not write `qa-answers-<date>.md`; follow-up questions go into `qa.json`. Answers are sources too: cite them as `Q-nnn (<who>,
   <date>)`; an answer that adds a request or a gap adds an `R-` row; two answers that disagree are a `conflict` and
   get a follow-up question. Update `items.md` / `plan.md`, add `## Changes after client answers <date>` to `plan.md`,
   and go back to P1. Approvals given before these changes are void for any feature the answers changed: ask again.
   If the client's own status cell says `Answered` but the answer is partial, tell the DM; the workbook keeps the
   client's cell.
8. **Hand off.** For each feature in state `approved`, write `PLAN/specs/F-nn.md` in the DM's language with these
   sections, nothing else: `Scope` (in / out, from the plan — this is the agreed scope), `Done when`, `Rules` (from the
   plan row and answered questions), `Client quotes` (verbatim, each with date, author, document title and line; copy each
   quoted knowledge-base file next to the spec as `specs/F-nn-sources/<file>`, never one from `07_internal/`),
   `Answered questions` (question and the client's answer verbatim, with who and when), `Open questions`. Each `Rules`
   line cites a quote or an answered question.
   Plan questions are always written `plan:Q-nnn` in these files, so they never mix with the feature's own `Q-nnn`.
   Set the feature's `state` to `handed-off`. Tell the dev:
   `/dev2-workflow:spec-analyze PLAN/specs/F-nn.md <slug from the plan>` — no client spec, so it takes `Scope` as the
   agreed `scope.md`, the `F-nn-sources/` files as its quotable sources, and lists `Open questions` as `plan:Q-nnn`
   without asking them again. Handing off a feature whose dependency is not approved is allowed; say so.

Print the **Outputs** block: `plan.md` (Status and feature states), `sources.md`, `extracts/`, `items.md`, `qa.json`,
`QA_<slug>.xlsx`, `specs/` (if any), and the next checkpoint.
