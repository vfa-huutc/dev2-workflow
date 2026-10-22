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

Rows are matched by No. Answers remain visible; changed questions require revision-bound reconfirmation.
"""
import json, sys
from pathlib import Path

import openpyxl
from contracts import content_hash
from tc_xlsx import load_metadata, save_metadata, save_workbook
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
RETIRED = ("Withdrawn", "Superseded")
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
                        ("status", "Open,Partial,Answered,Closed,Needs reconfirmation,Withdrawn,Superseded")):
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


def question_fields(q):
    """Canonical semantics, independent of the workbook's display languages.

    A workbook row can recover its full language map only while its displayed
    text still matches the saved rendering. Editing that cell makes its new
    text authoritative instead of hiding the edit behind metadata.
    """
    question = q.get("question")
    meta = q.get("artifact_metadata") or {}
    saved = meta.get("question_fields")
    if (isinstance(question, str) and isinstance(saved, dict)
            and content_hash(saved) == meta.get("revision")
            and question == meta.get("displayed_question")):
        question = saved.get("question", "")
    if question is None:
        question = {k[len("question_"):]: v for k, v in q.items()
                    if k.startswith("question_") and isinstance(v, str)} or ""
    if isinstance(question, dict):
        question = dict(question)
    return {"no": q.get("no") or q.get("id") or "",
            **{k: q.get(k) or "" for k in ("target", "spec_ref", "type", "assumption")},
            "question": question or ""}


def question_revision(q):
    return content_hash(question_fields(q))


def write(src, out, langs=("ja", "en")):
    qs = json.loads(Path(src).read_text())["questions"]
    if not isinstance(qs, list) or any(not isinstance(q, dict) or not isinstance(q.get("no"), str) or not q["no"].strip() for q in qs):
        raise ValueError("questions must have nonempty string ids")
    if len({q["no"] for q in qs}) != len(qs):
        raise ValueError("duplicate question ids")
    wb = openpyxl.load_workbook(out) if Path(out).exists() else new_book(langs)
    metadata = load_metadata(wb)
    ws = wb[SHEET]
    rows = {}
    for r in range(2, ws.max_row + 1):
        key = ws.cell(r, 1).value
        if key:
            if key in rows:
                raise ValueError(f"duplicate question id in workbook: {key}")
            rows[key] = r
    nxt = max([1, *rows.values()]) + 1
    for q in qs:
        q = dict(q)
        if "question" not in q and any(k.startswith("question_") for k in q):
            q["question"] = question_fields(q)["question"]
        r = rows.get(q["no"])
        old = {k: ws.cell(r, col).value or "" for k, col in COL.items()} if r is not None else {}
        key = ("question", SHEET, q["no"])
        prior = metadata.get(key)
        # Retain canonical translations even when only one language is displayed.
        # Existing omitted fields still follow the workbook's partial-update contract.
        fields = question_fields({**old, "artifact_metadata": prior or {}, **q})
        revision = content_hash(fields)
        q["question"] = question_text(fields, langs)
        old_revision = prior["revision"] if prior else question_revision(old) if old else None
        meta = dict(prior) if prior else {"history": [], "needs_reconfirmation": False, "answer_revision": None}
        meta["history"] = list(meta.get("history", []))
        # The workbook cell stays authoritative; a different JSON answer is a conflict unless an explicit
        # answer_update (actor + reason, e.g. copied from the client's own workbook) replaces it with history.
        cell_answer, json_answer = old.get("answer") or "", q.get("answer") or ""
        update = q.get("answer_update") if isinstance(q.get("answer_update"), dict) else None
        replacing = bool(update) and bool(json_answer) and json_answer != cell_answer
        if cell_answer and json_answer and json_answer != cell_answer and not replacing:
            raise ValueError(f"{q['no']}: workbook answer differs from the JSON answer; keep the workbook answer "
                             "or supply answer_update with actor and reason to replace it")
        if replacing and (not update.get("actor") or not str(update.get("reason", "")).strip()):
            raise ValueError(f"{q['no']}: answer_update requires actor and reason")
        answer = json_answer if replacing else (cell_answer or json_answer)
        changed = old_revision is not None and old_revision != revision
        if changed and answer:
            old_question = dict(old)
            if prior and prior.get("question_fields"):
                old_question.update(prior["question_fields"])
                old_question["question"] = prior.get("displayed_question", old.get("question", ""))
            meta["history"].append({"revision": old_revision, "question": old_question,
                "question_fields": prior.get("question_fields", {}) if prior else {}, "reason": "question_changed"})
            meta["needs_reconfirmation"] = True
            # An old answer must remain visible, but may no longer close the new question.
            meta["answer_revision"] = meta.get("answer_revision") or old_revision
        elif answer and not meta.get("needs_reconfirmation"):
            meta["answer_revision"] = revision
        if meta.get("needs_reconfirmation") and q.get("reconfirmed_revision") == revision and answer and not replacing:
            meta["history"].append({"revision": revision, "answer": answer, "reason": "explicit_reconfirmation"})
            meta["needs_reconfirmation"] = False
            meta["answer_revision"] = revision
            meta["reconfirmed_revision"] = revision
        if replacing:
            # A replaced answer answers the question as currently worded; it is bound to this revision.
            meta["history"].append({"revision": revision, "reason": "answer_replaced", "previous_answer": cell_answer,
                "previous_answered_by": old.get("answered_by") or "", "answer": json_answer,
                "answered_by": q.get("answered_by") or "", "actor": update["actor"], "note": str(update["reason"]).strip()})
            meta["needs_reconfirmation"] = False
            meta["answer_revision"] = revision
            meta["reconfirmed_revision"] = revision
        # Retirement/reinstatement are engine decisions carried by the JSON, never a free-hand status edit.
        retire = q.get("status") in RETIRED and isinstance(q.get("retirement"), dict) and bool(q["retirement"].get("actor"))
        reinstate = (old.get("status") in RETIRED and q.get("status") not in RETIRED
                     and isinstance(q.get("reinstatement"), dict) and bool(q["reinstatement"].get("actor")))
        decision = "retired" if retire else "reinstated" if reinstate else None
        if decision and old and old.get("status") != q.get("status"):
            meta["history"].append({"revision": revision, "reason": decision, "status": q.get("status"),
                                    "decision": q["retirement"] if retire else q["reinstatement"]})
        meta["revision"] = revision
        meta["question_fields"] = fields
        meta["displayed_question"] = q["question"]
        metadata[key] = meta
        if r is None:
            r, nxt = nxt, nxt + 1
            q.setdefault("status", "Open")
            rows[q["no"]] = r
        for key in COL:
            cur = ws.cell(r, COL[key]).value
            if key == "status" and decision:
                ws.cell(r, COL[key], q["status"])
                continue
            # human cells are never overwritten — except Answered → Closed once the agent has processed the answer
            if key == "status" and meta.get("needs_reconfirmation"):
                ws.cell(r, COL[key], "Needs reconfirmation")
                continue
            close = key == "status" and q.get("status") == "Closed" and cur in ("Answered", "Needs reconfirmation") and answer and not meta.get("needs_reconfirmation")
            reconfirm = key == "status" and cur == "Needs reconfirmation" and not meta.get("needs_reconfirmation")
            replace = replacing and key in ("answer", "answered_by", "status")
            if key in HUMAN and cur not in (None, "") and not (close or reconfirm or replace):
                continue
            if key in q:
                c = ws.cell(r, COL[key], q[key])
                c.alignment = Alignment(wrap_text=True, vertical="top")
            elif reconfirm:
                ws.cell(r, COL[key], "Answered")
    save_metadata(wb, metadata)
    save_workbook(wb, out)
    print(f"{len(qs)} questions -> {Path(out).resolve()}")


def rows(path):
    """Workbook rows with the revision metadata applied: status and reconfirmation aware."""
    wb = openpyxl.load_workbook(path, data_only=True)
    metadata = load_metadata(wb)
    ws = wb[SHEET]
    out = [{k: ws.cell(r, i).value or "" for k, i in COL.items()} for r in range(2, ws.max_row + 1) if ws.cell(r, 1).value]
    if len({q["no"] for q in out}) != len(out):
        raise ValueError("duplicate question ids in workbook")
    for q in out:
        meta = metadata.get(("question", SHEET, q["no"]))
        if meta:
            meta = dict(meta, history=list(meta.get("history", [])))
            q["artifact_metadata"] = meta
            displayed = q["question"]
            fields = question_fields(q)
            revision = content_hash(fields)
            if revision != meta.get("revision"):
                if q.get("answer"):
                    old_question = {k: v for k, v in q.items() if k != "artifact_metadata"}
                    old_question.update(meta.get("question_fields", {}))
                    old_question["question"] = meta.get("displayed_question", displayed)
                    meta["history"].append({"revision": meta.get("revision"),
                        "question": old_question, "question_fields": meta.get("question_fields", {}),
                        "reason": "question_changed_in_workbook"})
                    meta["needs_reconfirmation"] = True
                    meta["answer_revision"] = meta.get("answer_revision") or meta.get("revision")
                    q["status"] = "Needs reconfirmation"
                meta["revision"] = revision
                meta["question_fields"] = fields
                meta["displayed_question"] = displayed
            q["question"] = fields["question"]
            if not meta.get("needs_reconfirmation") and meta.get("reconfirmed_revision") == revision:
                q["reconfirmed_revision"] = revision
    return out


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
