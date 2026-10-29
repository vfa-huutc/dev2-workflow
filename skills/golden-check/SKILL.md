---
name: golden-check
description: Measure test case generation against a trusted manual test case sheet (golden set) - freeze a feature's approved inputs once, then after a plugin prompt change re-run testcase-gen and the audit and compare with the last run.
disable-model-invocation: true
argument-hint: freeze <feature> <manual.xlsx> <sheet> [rows] | run [case] | list
---

# golden-check

Read `PLUGIN/docs/conventions.md` (skip if already in context this session) first (PLUGIN = two directories above this skill's base directory). Resolve WS. Golden
cases live in `WS/golden/<case>/` (outside git: they hold the client spec and the manual test cases); `<case>` defaults to
the feature slug. A run works in the scratch feature `WS/qa/_golden-<case>/`, recreated each time.

## freeze — once per golden case
Input: a feature whose spec-analyze the dev approved (`analysis.md` present, Q&A as answered so far), the manual
workbook, its sheet, and the row range of this feature when the sheet holds several (e.g. `544-633`): find it in the
sheet's dump (`spec_xlsx.py`) and confirm it with the dev.
The generator must not see the answers. `prepare` removes the golden sheet from `config.testcase_reference`; when that
workbook also holds a copy of it under another name (e.g. a `REF_…` example sheet made from it), name it with
`--reference-drop`, or pick another feature.
`uv run PLUGIN/scripts/golden_compare.py freeze WS/qa/<feature> WS/golden/<case> --golden <xlsx> --sheet "<sheet>" [--rows a-b] [--layout <config.testcase_layout>] [--reference-drop "<sheet>" …]`
Show the dev the golden case count, the struck rows left out, and any hidden rows kept: a filter or collapsed group
hides rows too, so ask whether they are live cases; if not, strike them in a copy of the sheet and freeze from it.

## run — after a prompt change
1. Plugin revision: `git -C PLUGIN rev-parse --short HEAD`, plus `+dirty` when `git -C PLUGIN status --porcelain` lists
   anything (no git, i.e. a marketplace copy → its `gitCommitSha` in `~/.claude/plugins/installed_plugins.json`).
2. `uv run PLUGIN/scripts/golden_compare.py prepare WS/golden/<case> WS/qa/_golden-<case> [--reference <config.testcase_reference>]`
3. **Generate**: run `/dev2-workflow:testcase-gen _golden-<case>`, with `qa/_golden-<case>/reference.xlsx` as the reference
   when prepare wrote one. This is a measurement: whatever it would ask the dev, it takes the documented default and
   notes it. The step ends when the coverage gate passes and `cases.json` is written.
4. **Audit**: run `/dev2-workflow:testcase-audit _golden-<case>` as a full audit, up to the auditor's `audit.md`, and apply
   no fixes: the score measures generation and audit separately.
5. **Match** (separate agent — mandatory, conventions): dispatch the **golden-matcher** agent with paths only:
   `WS/golden/<case>/golden.json`, `cases.json`, `audit.md`, the spec dump sheets that `analysis.md` lists, and the output
   `qa/_golden-<case>/match.json`. More than 80 golden cases → one matcher per group of about 60 (row order), all in one
   message, each with its golden ids and output `match-<nn>.json`.
6. **Score**: `uv run PLUGIN/scripts/golden_compare.py score WS/golden/<case> WS/qa/_golden-<case> WS/qa/_golden-<case>/match*.json --plugin-rev <rev>`
   (exit 1 = recall or audit catch fell by more than `--max-drop`, default 0.05, against the previous run; recall `null`
   — every golden case marked `out_of_spec`, nothing measured — is a regression too and never becomes the baseline:
   re-check the matcher. Two `match-*.json` files judging the same golden id stop the score: regroup the matchers.)
7. **Report**: the metrics next to the previous run (recall = golden cases the generator covered, of those the frozen
   spec supports; audit catch = misses the auditor asked for; extra = generated cases matching no golden row), then:
   - the misses the audit did not catch (`uncaught_ids`, with their small item): these are the prompt gaps to fix;
   - the `out_of_spec` rows, for the dev to sanity-check the matcher;
   - a few extra cases, spot-checked: the manual set may simply lack them, so extra is not a defect by itself.
   Runs vary: a flagged regression is re-run once before blaming the change (the re-run is compared with the last good
   run). A drop the dev accepts as intended → score again with `--accept`, so that run becomes the baseline. Changes to `qa/common-cases.md` or
   `qa/profile.md` move the score too; mention any since the previous run.
   End with the **Outputs** block (conventions): `score.json`, `match*.json`, `history.jsonl`, `cases.json`, `audit.md`.

## list
For each `WS/golden/<case>/`: feature, sheet and rows, golden case count, and the last three `history.jsonl` lines.
