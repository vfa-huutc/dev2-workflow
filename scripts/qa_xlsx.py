# /// script
# requires-python = ">=3.10"
# dependencies = ["openpyxl>=3.1"]
# ///
"""Q&A workbook for client / PM questions, in the client's language(s).

  uv run qa_xlsx.py write <questions.json> <QA_feature.xlsx> [--lang ja,en]
  uv run qa_xlsx.py read  <QA_feature.xlsx>            -> JSON on stdout

--lang = config "language.docs" (first = client language); headers and the question cell follow it.
questions.json: {"questions": [{"no": "Q-001", "target": "...", "spec_ref": "...", "type": "Unclear",
  "question": {"ja": "...", "en": "..."}, "assumption": "...", "priority": "High", "impacted_tc": "TC-...; TC-...",
  "items": ["S-01-03"]}]}   # spec items the question is about (links trace.json before cases exist)

Rows are matched by No. Answer / answerer / date / status written by humans are never overwritten: a JSON answer that
differs from a non-empty answer cell is a conflict and the export is refused, unless the question carries
"answer_update": {"actor", "reason", "replaces": "<the workbook answer being replaced>"} quoting exactly the cell it
overrides (an answer copied from the client's own workbook, for example). The update is one-shot: once applied it is a
no-op, and a newer client answer in the cell makes the same update a conflict again — read the workbook and merge first.
"""
import json, sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.worksheet.datavalidation import DataValidation

HEAD = [  # (key, {lang: header}, width)
    ("no", {"ja": "No.", "en": "No.", "vi": "STT", "ko": "번호"}, 8),
    ("target", {"ja": "対象", "en": "Target", "vi": "Đối tượng", "ko": "대상"}, 24),
    ("spec_ref", {"ja": "参照箇所", "en": "Spec ref", "vi": "Vị trí spec", "ko": "참조 위치"}, 22),
    ("type", {"ja": "分類", "en": "Type", "vi": "Loại", "ko": "분류"}, 14),
    ("question", {"ja": "質問", "en": "Question", "vi": "Câu hỏi", "ko": "질문"}, 60),
    ("assumption", {"ja": "当方の想定", "en": "Our assumption", "vi": "Giả định của team", "ko": "당사 가정"}, 40),
    ("priority", {"ja": "優先度", "en": "Priority", "vi": "Ưu tiên", "ko": "우선순위"}, 10),
    ("answer", {"ja": "回答", "en": "Answer", "vi": "Trả lời", "ko": "답변"}, 50),
    ("answered_by", {"ja": "回答者・回答日", "en": "Answered by / date", "vi": "Người trả lời / ngày", "ko": "답변자 / 일자"}, 18),
    ("status", {"ja": "ステータス", "en": "Status", "vi": "Trạng thái", "ko": "상태"}, 12),
    ("impacted_tc", {"ja": "影響TC", "en": "Impacted TC", "vi": "TC bị ảnh hưởng", "ko": "영향 TC"}, 24),
]
COL = {k: i + 1 for i, (k, _, _) in enumerate(HEAD)}
HUMAN = ("answer", "answered_by", "status")
SHEET = "Q&A"


def new_book(langs):
    wb = openpyxl.Workbook()
    ws = wb.active; ws.title = SHEET
    thin = Side(style="thin", color="999999")
    for i, (_, h, w) in enumerate(HEAD, 1):
        c = ws.cell(1, i, "\n".join(h[x] for x in langs))
        c.font = Font(bold=True); c.fill = PatternFill("solid", fgColor="DDEBF7")
        c.alignment = Alignment(wrap_text=True, vertical="center"); c.border = Border(thin, thin, thin, thin)
        ws.column_dimensions[c.column_letter].width = w
    ws.freeze_panes = "B2"
    for key, values in (("type", "Unclear,Contradiction,Missing,Confirm assumption"), ("priority", "High,Mid,Low"),
                        ("status", "Open,Answered,Closed")):
        dv = DataValidation(type="list", formula1=f'"{values}"', allow_blank=True)
        col = ws.cell(1, COL[key]).column_letter
        dv.add(f"{col}2:{col}1000"); ws.add_data_validation(dv)
    return wb


def question_text(q, langs):
    by_lang = q.get("question") if isinstance(q.get("question"), dict) else {
        x: q[f"question_{x}"] for x in langs if q.get(f"question_{x}")}
    if isinstance(q.get("question"), str):
        return q["question"]
    return "\n".join(by_lang[x] for x in langs if by_lang.get(x))


def write(src, out, langs=("ja", "en")):
    qs = json.loads(Path(src).read_text())["questions"]
    wb = openpyxl.load_workbook(out) if Path(out).exists() else new_book(langs)
    ws = wb[SHEET]
    rows = {ws.cell(r, 1).value: r for r in range(2, ws.max_row + 1) if ws.cell(r, 1).value}
    nxt = max([1, *rows.values()]) + 1
    for q in qs:
        q = dict(q, question=question_text(q, langs))
        r = rows.get(q["no"])
        if r is None:
            r, nxt = nxt, nxt + 1
            q.setdefault("status", "Open")
        cell_answer = str(ws.cell(r, COL["answer"]).value or "").strip()
        json_answer = str(q.get("answer") or "").strip()
        update = q.get("answer_update") if isinstance(q.get("answer_update"), dict) else None
        if update and (not update.get("actor") or not str(update.get("reason", "")).strip() or "replaces" not in update):
            raise ValueError(f"{q['no']}: answer_update requires actor, reason and replaces (the workbook answer it overrides)")
        replacing = bool(update) and bool(json_answer) and json_answer != cell_answer
        if replacing and str(update["replaces"] or "").strip() != cell_answer:
            raise ValueError(f"{q['no']}: answer_update.replaces does not match the workbook answer {cell_answer!r}; "
                             "the workbook may hold a newer client answer — read it and merge first")
        if cell_answer and json_answer and json_answer != cell_answer and not replacing:
            raise ValueError(f"{q['no']}: workbook answer differs from the JSON answer; keep the workbook answer "
                             "or supply answer_update with actor, reason and replaces to override it")
        for key in COL:
            cur = ws.cell(r, COL[key]).value
            # human cells are never overwritten — except Answered → Closed once the agent has processed the answer,
            # and an explicit answer_update that replaces the answer, answerer and status together
            if replacing and key in HUMAN:
                pass
            elif key in HUMAN and cur not in (None, "") and not (key == "status" and cur == "Answered" and q.get("status") == "Closed"):
                continue
            if key in q:
                c = ws.cell(r, COL[key], q[key])
                c.alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(out)
    print(f"{len(qs)} questions -> {Path(out).resolve()}")


def rows(path):
    ws = openpyxl.load_workbook(path, data_only=True)[SHEET]
    return [{k: ws.cell(r, i).value or "" for k, i in COL.items()} for r in range(2, ws.max_row + 1) if ws.cell(r, 1).value]


def read(path):
    json.dump({"questions": rows(path)}, sys.stdout, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    args = sys.argv[1:]
    langs = ("ja", "en")
    if "--lang" in args:
        i = args.index("--lang"); langs = tuple(args[i + 1].split(",")); del args[i:i + 2]
    sys.argv = [sys.argv[0], *args]
    if len(sys.argv) == 4 and sys.argv[1] == "write":
        write(sys.argv[2], sys.argv[3], langs)
    elif len(sys.argv) == 3 and sys.argv[1] == "read":
        read(sys.argv[2])
    else:
        sys.exit(__doc__)
