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

Rows are matched by No.; columns by their header text, so a client may insert or reorder columns. Answers remain
visible; changed questions require revision-bound reconfirmation. The answer cell is the client's: a different JSON
answer is a conflict unless "answer_update": {"actor", "reason", "replaces": "<the workbook answer being replaced>"}
quotes exactly the answer it overrides (one-shot: a newer client answer makes the same update a conflict again).
A cleared answer cell or an edited question cell is read back (`read`) and merged before the next export.
"""
import json, sys
from pathlib import Path

import openpyxl
from contracts import content_hash, RETIRED_QUESTIONS
from tc_xlsx import load_metadata, save_metadata, save_workbook, plain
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
RETIRED = RETIRED_QUESTIONS
CLIENT_STATUSES = "Open,Partial,Answered,Closed"  # the dropdown; reconfirmation and retirement are engine decisions
SHEET = "Q&A"


def cell_text(value):
    return "" if value is None else str(plain(value)).strip()


def columns(ws):
    """Column index per key, resolved from the header row: a client may insert, reorder or widen columns."""
    labels = {k: set(h.values()) for k, h, _ in HEAD}
    found = {}
    for cell in ws[1]:
        parts = {x.strip() for x in cell_text(cell.value).split("\n") if x.strip()}
        for k, names in labels.items():
            if parts & names:
                if k in found:
                    raise ValueError(f"header column {k!r} appears twice")
                found[k] = cell.column
    missing = [k for k, _, _ in HEAD if k not in found]
    if missing:
        raise ValueError(f"workbook header is missing columns {missing}; restore the header row before reading or writing")
    return found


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
                        ("status", CLIENT_STATUSES)):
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
    metadata = load_metadata(out, wb)
    if SHEET not in wb.sheetnames:
        raise ValueError(f"workbook has no {SHEET!r} sheet")
    ws = wb[SHEET]
    cols = columns(ws)
    rows = {}
    for r in range(2, ws.max_row + 1):
        key = cell_text(ws.cell(r, cols["no"]).value)
        if key:
            if key in rows:
                raise ValueError(f"duplicate question id in workbook: {key}")
            rows[key] = r
    nxt = ws.max_row + 1  # below everything, including a client's note rows
    for q in qs:
        q = dict(q)
        if "question" not in q and any(k.startswith("question_") for k in q):
            q["question"] = question_fields(q)["question"]
        r = rows.get(q["no"])
        old = {k: cell_text(ws.cell(r, col).value) for k, col in cols.items()} if r is not None else {}
        key = ("question", SHEET, q["no"])
        prior = metadata.get(key)
        # Retain canonical translations even when only one language is displayed.
        # Existing omitted fields still follow the workbook's partial-update contract.
        fields = question_fields({**old, "artifact_metadata": prior or {}, **q})
        revision = content_hash(fields)
        q["question"] = question_text(fields, langs)
        if prior and old.get("question") and old["question"] != cell_text(prior.get("displayed_question")) and old["question"] != q["question"]:
            raise ValueError(f"{q['no']}: the question cell was edited in the workbook; read the workbook and merge before exporting")
        old_revision = prior["revision"] if prior else question_revision(old) if old else None
        meta = dict(prior) if prior else {"history": [], "needs_reconfirmation": False, "answer_revision": None}
        meta["history"] = list(meta.get("history", []))
        # The workbook cell stays authoritative; a different JSON answer is a conflict unless an explicit
        # answer_update (actor + reason + the exact answer it replaces) overrides it with history.
        cell_answer, json_answer = old.get("answer") or "", cell_text(q.get("answer"))
        update = q.get("answer_update") if isinstance(q.get("answer_update"), dict) else None
        if update and (not update.get("actor") or not str(update.get("reason", "")).strip() or "replaces" not in update):
            raise ValueError(f"{q['no']}: answer_update requires actor, reason and replaces (the workbook answer it overrides)")
        if update and json_answer != cell_answer and cell_text(update["replaces"]) != cell_answer:  # an applied update repeats as a no-op
            raise ValueError(f"{q['no']}: answer_update.replaces does not match the workbook answer {cell_answer!r}; "
                             "the workbook may hold a newer client answer — read it and merge first")
        replacing = bool(update) and bool(json_answer) and json_answer != cell_answer
        retracted = bool(meta.get("answer_seen")) and not cell_answer and r is not None
        if cell_answer and json_answer and json_answer != cell_answer and not replacing:
            raise ValueError(f"{q['no']}: workbook answer differs from the JSON answer; keep the workbook answer "
                             "or supply answer_update with actor, reason and replaces to override it")
        if retracted and json_answer and not replacing:
            raise ValueError(f"{q['no']}: the client cleared the workbook answer; read the workbook (answer retracted) "
                             "or supply answer_update with replaces \"\" to restore it")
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
        if retracted and not answer:
            meta["history"].append({"revision": revision, "reason": "answer_cleared", "previous_answer": meta["answer_seen"],
                                    "previous_answered_by": meta.get("answered_by_seen", "")})
            meta["needs_reconfirmation"] = False
            meta["answer_revision"] = None
        # Retirement/reinstatement are engine decisions carried by the JSON, never a free-hand status edit.
        retire = q.get("status") in RETIRED
        if retire and not (isinstance(q.get("retirement"), dict) and q["retirement"].get("actor") and str(q["retirement"].get("reason", "")).strip()):
            raise ValueError(f"{q['no']}: a retired status needs a retirement decision with actor and reason (retire-question)")
        reinstate = (old.get("status") in RETIRED and q.get("status") not in RETIRED
                     and isinstance(q.get("reinstatement"), dict) and bool(q["reinstatement"].get("actor")))
        decision = "retired" if retire else "reinstated" if reinstate else None
        if decision and old and old.get("status") != q.get("status"):
            entry = {"revision": revision, "reason": decision, "status": q.get("status"),
                     "decision": q["retirement"] if retire else q["reinstatement"]}
            if not meta["history"] or meta["history"][-1] != entry:  # a re-export over a client-reopened cell is not a new decision
                meta["history"].append(entry)
        meta["revision"] = revision
        meta["question_fields"] = fields
        meta["displayed_question"] = q["question"]
        meta["engine"] = {k: q[k] for k in ("items", "retirement", "reinstatement") if k in q}  # survives an unmerged read
        metadata[key] = meta
        if r is None:
            r, nxt = nxt, nxt + 1
            q.setdefault("status", "Open")
            rows[q["no"]] = r
        written_status = meta.get("status_written")  # what the writer left last time; anything else is the client's
        if retracted and not answer:
            q["status"] = "Open"
        for key in cols:
            cur = old.get(key, "")
            if key == "status":
                # Workbooks from before status_written was recorded: Answered/Closed (or an unknown value) read as the client's.
                human = cur != written_status if written_status else cur in ("Answered", "Closed") or cur not in ("", *CLIENT_STATUSES.split(","), "Needs reconfirmation")
                if cur in RETIRED and not decision:
                    continue  # a retired row leaves retirement only through a reinstatement decision
                if cur == "Closed" and not (decision or replacing or retracted) and q.get("status") != "Closed":
                    continue  # a closed question never reopens from a stale JSON; reopening is a decision or a new answer
                if decision:
                    value = q["status"]
                elif meta.get("needs_reconfirmation"):
                    value = "Needs reconfirmation"
                else:
                    close = q.get("status") == "Closed" and answer and (not human or cur in ("Answered", "Needs reconfirmation"))
                    reconfirm = cur == "Needs reconfirmation"
                    if human and not (close or reconfirm or replacing):
                        continue
                    value = q["status"] if "status" in q else ("Answered" if reconfirm else None)
                if value is None:
                    continue
                ws.cell(r, cols[key], value)
                meta["status_written"] = value
                continue
            # the client's cells are never overwritten, except by an explicit answer_update
            if key in HUMAN and cur != "" and not replacing:
                continue
            if key in q and not (key == "answer" and retracted and not answer):
                c = ws.cell(r, cols[key], q[key])
                c.alignment = Alignment(wrap_text=True, vertical="top")
        meta["answer_seen"] = cell_text(ws.cell(r, cols["answer"]).value)
        meta["answered_by_seen"] = cell_text(ws.cell(r, cols["answered_by"]).value)
    save_workbook(wb, out)
    save_metadata(out, metadata)
    print(f"{len(qs)} questions -> {Path(out).resolve()}")


def rows(path):
    """Workbook rows with the revision metadata applied: status and reconfirmation aware."""
    wb = openpyxl.load_workbook(path, data_only=True)
    metadata = load_metadata(path, wb)
    if SHEET not in wb.sheetnames:
        raise ValueError(f"workbook has no {SHEET!r} sheet")
    ws = wb[SHEET]
    cols = columns(ws)
    out = [{k: ("" if ws.cell(r, i).value is None else plain(ws.cell(r, i).value)) for k, i in cols.items()}
           for r in range(2, ws.max_row + 1) if cell_text(ws.cell(r, cols["no"]).value)]
    for q in out:
        q["no"] = cell_text(q["no"])
    if len({q["no"] for q in out}) != len(out):
        raise ValueError("duplicate question ids in workbook")
    for q in out:
        meta = metadata.get(("question", SHEET, q["no"]))
        if meta:
            for k, v in meta.get("engine", {}).items():
                q.setdefault(k, v)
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
