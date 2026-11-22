# Knowledge base — everything about this client, in one place

Put files in the folder that fits. Unsure → `06_other/`. Never edit or delete a file after dropping it; drop a newer
version next to it instead. Then run `/dev2-workflow:dm-plan <this plan's slug>` again: only new files are read.

File name: `YYYY-MM-DD_<who>_<topic>.<ext>` (date the content was said or sent; a thread or a meeting: its last day and
the client's main person), e.g. `2026-10-25_sato_release-date.md`.

| Folder | What goes in | How |
|---|---|---|
| `01_meetings/` | minutes, meeting transcripts, your own notes from a call | `.md` / `.txt` / `.docx` / `.pdf`; one file per meeting |
| `02_chat/` | Slack, Chatwork, Teams, LINE, Google Chat threads | export or copy the thread with dates and names into `.md` / `.txt` |
| `03_email/` | client emails and our replies | save as `.pdf` or `.eml`, or paste into `.md` with From / Date / Subject |
| `04_client-docs/` | RFP, requirement lists, ideas decks, Excel the client sent | as received |
| `05_designs/` | screenshots, sketches, Figma exports, competitor apps the client showed | `.png` / `.jpg` / `.pdf`; a Figma link in `links.md` |
| `06_other/` | anything else from the client | |
| `07_internal/` | sales notes, estimate drafts, contract / budget notes — **never quoted to the client** | as is |
| `links.md` | URLs (wiki, Backlog, Figma, Drive) with one line on what each is | the skill reads them through a connector, else asks for an export |

## Before you run, check you have

- [ ] The latest meeting minutes, and any meeting where scope or dates changed
- [ ] The whole chat thread, not only the last messages
- [ ] Every email that changes scope, deadline or budget
- [ ] What the client sent as attachments (decks, Excel, images)
- [ ] Sales / pre-sales notes and any estimate already shared with the client

Missing something on purpose (e.g. no budget yet)? Fine: the plan lists it under `## Missing info`.
