# dev2-workflow — Guide for DMs

This guide is for delivery managers and PMs. It explains how to turn a client's scattered ideas into a plan, a
client Q&A workbook and one spec per feature that developers can take straight into testing. You do not need a code
repo, and you do not need to know the developer steps. Developers have their own guide: [guide-dev.md](guide-dev.md).

---

## 1. The whole flow in one picture

```mermaid
flowchart LR
  subgraph DM["You (DM) — dm-plan"]
    KB[Knowledge base<br/>chats, emails, minutes, docs] --> P0{{P0<br/>confirm goal}}
    P0 --> PLAN[plan.md<br/>features, decisions, risks]
    PLAN --> QA[QA workbook<br/>for the client]
    QA --> P1{{P1<br/>review plan, send Q&A}}
    P1 --> APP{{approve features}}
    APP --> SPEC[specs/F-nn.md]
  end
  subgraph DEV["Developer — qa-flow"]
    SPEC --> AN[spec-analyze] --> Q2[qa-questions] --> TC[test cases] --> AU[independent audit] --> RUN[test run + evidence] --> REP[HTML report]
  end
```

Your part ends with one file per approved feature (`specs/F-nn.md`). A developer hands that file to the rest of the
flow. At the end you get a password-protected report link that shows which test cases passed, with screenshots and
videos as proof.

**The rule behind everything you will see:** *nothing becomes a requirement unless a source says it.* If Claude reads
something into a source, that reading is written down as an **assumption**. If something is missing, it becomes a
**question**. Claude never makes up a feature, a number or a date. When it proposes a value, such as a default send
time, the value shows up only as a labelled assumption inside a client question.

---

## 2. Before you start

| You need | Notes |
|---|---|
| Claude Code (terminal, desktop app or VS Code) | Ask your team lead if it is not installed yet |
| The dev2-workflow plugin | A developer can install it for you; see [guide-dev.md § Install](guide-dev.md#2-install-once-per-machine) |
| A folder **outside any git repo** | This is where the plan lives, e.g. `~/Documents/dev2-plans/`. If you run inside a project repo that a developer already set up, Claude uses that project's workspace and does not ask |
| The client's material | Chats, emails, meeting minutes, decks, screenshots, Excel files, links |

The first time you run the command outside a project, Claude asks one question: the project name, the client's
language and **your** language. Every plan file is written in your language. Client questions are written in the
client's language. Quotes always stay in the language they were written in.

---

## 3. Step by step

### Step 1 — Create the plan

Pick a short name for the plan in kebab-case (lowercase, words joined by `-`), usually the client or product name. Below it is written `<plan-slug>`. Run:

```
/dev2-workflow:dm-plan <plan-slug>
```

Claude creates the knowledge base and stops:

```
plans/<plan-slug>/
  knowledge-base/
    README.md          ← the checklist below
    01_meetings/  02_chat/  03_email/  04_client-docs/
    05_designs/   06_other/  07_internal/
    links.md
```

You can attach files or paste text to the command; Claude copies them into the right folder for you.

### Step 2 — Fill the knowledge base

Drop every file you have into the matching folder. When you are not sure, use `06_other/`.

| Folder | What goes in | Format |
|---|---|---|
| `01_meetings/` | Minutes, transcripts, your own call notes | `.md` `.txt` `.docx` `.pdf`; one file per meeting |
| `02_chat/` | Slack, Chatwork, Teams, LINE, Google Chat threads | Export or copy the thread **with dates and names** |
| `03_email/` | Client emails and our replies | `.pdf`, `.eml`, or pasted into `.md` with From / Date / Subject |
| `04_client-docs/` | RFP, requirement lists, idea decks, Excel from the client | As received |
| `05_designs/` | Screenshots, sketches, Figma exports, competitor apps the client showed | `.png` `.jpg` `.pdf` |
| `06_other/` | Anything else from the client | |
| `07_internal/` | Sales notes, estimate drafts, contract and budget notes | As is. **Never quoted to the client** |
| `links.md` | URLs (wiki, Backlog, Figma, Drive), one line each saying what it is | Claude reads them through a connector if one is connected, otherwise asks you for an export |

**File names:** `YYYY-MM-DD_<who>_<topic>.<ext>`. Use the date the content was said or sent. For a thread or a
meeting, use its last day and the client's main person as `<who>`.

**Golden rules for the knowledge base**

- Never edit or delete a file after you drop it in. Drop the newer version next to it. Claude treats an edited file
  as a new source and warns you.
- Give the **whole** chat thread, not only the last messages. Claude reports threads that start mid-conversation.
- Something missing on purpose (no budget yet, for example)? That's fine. The plan lists it under *Missing info*.

**Checklist before you run again**

- [ ] The latest meeting minutes, and every meeting where scope or dates changed
- [ ] The whole chat thread
- [ ] Every email that changes scope, deadline or budget
- [ ] What the client sent as attachments (decks, Excel, images)
- [ ] Sales / pre-sales notes and any estimate already shared with the client

### Step 3 — Run the same command again

```
/dev2-workflow:dm-plan <plan-slug>
```

Claude does three things, in order:

1. **Index.** It lists every file in `sources.md` (number, path, author, date, internal or not). It then tells you
   what the knowledge base lacks against the checklist, plus anything that looks cut off (a thread that starts
   mid-conversation, a meeting someone mentions but that is not there), and asks **once** whether to go on.
2. **Extract.** It reads each source separately and writes `extracts/<nn>.md`: what the client asks for (each with a
   verbatim quote and line reference), what was decided, open questions, numbers (deadlines, budgets, volumes), and
   what is out of scope. Words like "maybe" stay in the quote, so a hedge is never read as a firm request.
3. **Merge.** It combines everything into `items.md`, one row per request (`R-001`, `R-002` …):

   | Class | Meaning |
   |---|---|
   | `feature` | Something to build |
   | `change` | A change to something that exists |
   | `constraint` | A date, platform, language or volume that limits features |
   | `question` | Needs confirmation, e.g. found only in an internal note |
   | `later` | Moved to a later phase (not dropped) |
   | `out-of-scope` | The client said no, or an internal "do not quote" note |

   When two sources disagree, the row is marked `conflict` and both quotes are shown. The newer statement wins only
   when it says it replaces the older one.

### ✋ Checkpoint P0 — Confirm the goal

Claude writes the top of `plan.md`: the client's goal in 3–5 plain sentences, who the users are, what success looks
like, and anything that contradicts it. Then it **stops**.

**What you do:** read it carefully. A wrong goal makes the whole plan wrong. Reply "OK", or say what to change. When
no source says what success looks like, Claude writes `unknown` or a labelled assumption, and it will ask the client.

### Step 4 — The plan

Once you confirm, Claude finishes `plan.md`:

| Section | What you find |
|---|---|
| **Features** | `F-01`, `F-02` … each with title, the requests it covers, in / out of scope, dependencies, *done when* (acceptance in 1–2 lines), **size**, sources |
| **Order** | A dependency list and a suggested order. You decide |
| **Decisions** | Each call you or the client must make: the options, our pick, evidence, risk |
| **Risks & assumptions** | Each one names the feature or request it affects |
| **Out of scope / Later** | With the source that said so |
| **Missing info** | Goal, users and roles, platforms, languages, deadline, budget, existing systems, integrations, volumes, security/personal data, operations after release, acceptance. Each topic is marked covered / partial / missing, with an action: a client question `Q-nnn`, or *ask internally* (sales, manager) |

**Sizes are relative, never man-days:**

| Size | Roughly |
|---|---|
| `S` | One screen or one rule |
| `M` | A flow of a few screens, or one integration |
| `L` | Several flows or integrations |
| `?` | The sources are not enough to tell. This becomes a client question |

If your team has its own rule for converting sizes into days, tell Claude and it will use it.

### Step 5 — The client Q&A workbook

Claude turns every question, conflict, `?` size, open decision and missing topic into a row of
`QA_<plan-slug>.xlsx`, written in the client's language:

| Column | Meaning |
|---|---|
| No | `Q-001`, `Q-002` … |
| Target | `F-nn <title>`, or *Overall* |
| Reference | Something the client recognises (the date and title of a meeting, mail or chat thread). Never an internal file |
| Type | Unclear · Contradiction · Missing · Confirm assumption |
| Question | One fact per question |
| Assumption | Our reading, so the client can just answer "OK". When we have none: "No assumption, please advise" |
| Priority | High · Mid · Low |

Internal-only facts (budget hints, "do not quote" notes) **never** appear in the workbook. When the client said
something that we only have in an internal note, Claude asks it as a *Confirm assumption* question without citing
the note.

### ✋ Checkpoint P1 — Review the plan, then send the Q&A

Claude shows you a summary and **stops**:

- features by size and state
- open decisions and conflicts
- number of questions by priority
- **assumptions we proposed that no source backs.** Check these before sending: they are our ideas, not the client's
- *ask internally* items (for sales or your manager)

**What you do:**

1. Edit `plan.md` directly, or tell Claude what to change.
2. Have someone who speaks the client's language skim the workbook (Claude already does a native-register pass).
3. Send `QA_<plan-slug>.xlsx` to the client yourself. Claude never sends anything.

### Step 6 — Client answers come back

1. Save the client's returned workbook **over** `plans/<plan-slug>/QA_<plan-slug>.xlsx` (same name, same place).
2. Run `/dev2-workflow:dm-plan <plan-slug>` again.

Claude reads every new answer and classifies it against our assumption: **confirms**, **contradicts** or
**partial**. It then:

- updates `items.md` and `plan.md`, and adds a section *Changes after client answers <date>*
- adds new requests when an answer brings one in, and marks a conflict when two answers disagree
- adds follow-up questions to the workbook for anything still open
- tells you when the client marked a row "Answered" but the answer is only partial (the client's own cell is never
  overwritten)

Then you are back at **P1**. **Important:** if an answer changes a feature you already approved, that approval is
void. Claude asks you again.

### ✋ Step 7 — Approve features and hand off

Approve in chat, in plain words, e.g. *"Approve F-02 and F-03."* For each approved feature, Claude writes
`specs/F-nn.md`:

| Section | Content |
|---|---|
| Scope | In / out, from the plan. This is the agreed scope, and developers do not re-negotiate it |
| Done when | Acceptance |
| Rules | Every line cites a client quote or an answered question |
| Client quotes | Verbatim, with date, author, document title and line |
| Answered questions | Question plus the client's answer, verbatim, with who and when |
| Open questions | Still with the client, written `plan:Q-nnn` |

The quoted source files are copied next to it in `specs/F-nn-sources/`. Files from `07_internal/` are **never**
copied. The feature's state becomes `handed-off`, and Claude prints the command for the developer:

```
/dev2-workflow:spec-analyze plans/<plan-slug>/specs/F-nn.md <feature>
```

Send that command and the `specs/` folder to the developer. You may hand off a feature whose dependency is not
approved yet; Claude says so.

---

## 4. Where things are

```
plans/<plan-slug>/
  knowledge-base/        your sources (Claude never edits or deletes anything here)
  sources.md             index of every source
  extracts/<nn>.md       what each source says, with quotes
  items.md               every request, classified, with conflicts
  plan.md                goal, features, order, decisions, risks, missing info  ← you read and edit this
  qa.json                questions (data behind the workbook)
  QA_<plan-slug>.xlsx    the workbook you send to the client
  specs/F-nn.md          one per approved feature  ← you hand these off
  specs/F-nn-sources/    the files that F-nn quotes
```

The first line under the title of `plan.md` shows where you are:

| Status | Meaning | Your next move |
|---|---|---|
| `knowledge-base` | Waiting for sources | Fill the folders, run again |
| `P0` | Goal restated | Confirm or correct the goal |
| `planning` | Building the plan | Wait |
| `review` | Plan and Q&A ready | Review, send Q&A, approve features |

Each feature in the *Features* table has its own state: `review` → `approved` → `handed-off`.

---

## 5. Everyday situations

| Situation | What to do |
|---|---|
| New chat log / email / minutes arrived | Drop it into the knowledge base, run `dm-plan <plan-slug>`. Only new files are read; Claude lists what changed and re-asks for any approved feature it affects |
| Client answered the Q&A | Save the workbook over `QA_<plan-slug>.xlsx`, run `dm-plan <plan-slug>` |
| The plan has a mistake | Edit `plan.md` yourself, or tell Claude in chat |
| You want to approve some features now, others later | Approve only those; the others stay `review` |
| A feature's scope changed after hand-off | Drop the new source in, run again. Claude flags the handed-off feature and asks you to approve it again, then rewrites `F-nn.md`. Send the new file to the developer: `qa-flow <feature> <new F-nn.md>` compares it with the old one (`spec-diff`) and updates only the affected test cases |
| The client sends a real spec document later | Give it to the developer. They use `spec-analyze` (first version) or `spec-diff` (new version) |

---

## 6. After the hand-off — what you will see from the developer

The developer runs the rest of the flow. These are the moments that involve you:

1. **Feature Q&A.** When the spec still has unclear points, the developer generates a second, feature-level Q&A
   workbook (`QA_<feature>.xlsx`). You may be asked to review it or send it to the client. Questions already sent
   with your plan (`plan:Q-nnn`) are not asked again.
2. **The report link.** After the tests run, the developer reviews a local preview, then publishes it at
   `https://<feature>-<run>.<pages_project>.pages.dev`. The link asks for a user and password. The developer shares the
   password with you separately (password manager or direct message), never in the same message as the link.

**Reading the report**

| Status | Meaning |
|---|---|
| **OK** | Passed, and an independent checker confirmed it from the evidence (screenshot, DB snapshot, log) |
| **NG** | Failed. The *fix plan* gives the cause: an app/spec mismatch (a real bug), a test script problem, the environment, or an open question |
| **Pending** | The test passed, but the independent checker could not confirm it from the evidence. It is **never** counted as OK |
| **Flaky** | Failed once, then passed on retry |
| **Not test** | Could not be automated (e.g. native app screens). The fix plan says why and how to check it by hand |

Each case also has *How to reproduce* steps, so anyone can redo it by hand. The test case Excel with this run's
results can be downloaded from the report itself.

---

## 7. Do and don't

| Do | Don't |
|---|---|
| Keep every client source in the knowledge base | Paste requirements only into chat. Claude can't quote them later |
| Put sales and budget notes in `07_internal/` | Mix internal notes into client folders |
| Check the "assumptions no source backs" list before sending the Q&A | Send the workbook unread |
| Save the returned workbook over the old one | Rename it or keep two copies side by side |
| Approve features explicitly in chat | Assume Claude knows a feature is approved |

---

## 8. FAQ

**Does Claude ever contact the client?**
No. It writes the workbook; you send it.

**Can it estimate in days?**
Only when you give it your team's rule. Otherwise sizes stay `S` / `M` / `L` / `?` with a reason.

**What if the client's chat contradicts the meeting minutes?**
The request is marked `conflict`, both quotes are shown, and a question goes to the client. The newer statement wins
only when it explicitly replaces the older one.

**Will internal notes leak to the client?**
Files in `07_internal/` are marked `internal: yes`. They are never quoted in the workbook and never copied into
`specs/`. Notes marked "do not quote" appear only in `plan.md`.

**Can I use it without a project repo?**
Yes. Any folder outside git works. Claude asks for it once.

**Do I have to run it in English?**
No. Plan files follow your language, the Q&A follows the client's language(s), and quotes stay as written.

---

*Videos: [overview](https://github.com/vfa-huutc/dev2-workflow/releases/download/videos-v1/dev2-workflow-overview.mp4) (2:15) · [dm-plan demo](https://github.com/vfa-huutc/dev2-workflow/releases/download/videos-v1/dm-plan-demo.mp4) (7:40).
For the developer side, see [guide-dev.md](guide-dev.md).*
