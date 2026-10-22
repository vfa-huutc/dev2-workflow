"""Run: uv run --with openpyxl python tests/test_qa_xlsx.py"""
import contextlib, io, json, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import openpyxl
import qa_xlsx


def main():
    d = Path(tempfile.mkdtemp()); out = d / "QA.xlsx"
    q = {"questions": [{"no": "Q-001", "target": "WB4FILE_TRANS_REQUEST v1.4", "question_ja": "確認させてください。", "question_en": "Please confirm.",
                        "assumption": "A", "priority": "High"}]}
    (d / "q.json").write_text(json.dumps(q))
    with contextlib.redirect_stdout(io.StringIO()):
        qa_xlsx.write(d / "q.json", out)
    wb = openpyxl.load_workbook(out); ws = wb["Q&A"]
    assert ws["E2"].value == "確認させてください。\nPlease confirm." and ws["J2"].value == "Open"
    ws["H2"] = "はい、その通りです。"; ws["J2"] = "Answered"; wb.save(out)  # client answers

    q["questions"] = [dict(q["questions"][0], assumption="A2", impacted_tc="TC-x-0001", status="Open"),
                      {"no": "Q-002", "question_en": "New"}]
    (d / "q.json").write_text(json.dumps(q))
    with contextlib.redirect_stdout(io.StringIO()):
        qa_xlsx.write(d / "q.json", out)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        qa_xlsx.read(out)
    got = json.loads(buf.getvalue())["questions"]
    assert got[0]["answer"] == "はい、その通りです。" and got[0]["status"] == "Needs reconfirmation"
    assert got[0]["artifact_metadata"]["needs_reconfirmation"] is True
    assert got[0]["assumption"] == "A2" and got[0]["impacted_tc"] == "TC-x-0001"
    assert got[1]["no"] == "Q-002" and got[1]["status"] == "Open"
    # English-only client: headers and question cell in English, dict-form question
    out_en = d / "QA_en.xlsx"
    (d / "q_en.json").write_text(json.dumps({"questions": [{"no": "Q-001", "question": {"ja": "無視", "en": "Is X required?"}}]}))
    with contextlib.redirect_stdout(io.StringIO()):
        qa_xlsx.write(d / "q_en.json", out_en, ("en",))
    ws = openpyxl.load_workbook(out_en)["Q&A"]
    assert ws["E1"].value == "Question" and ws["E2"].value == "Is X required?" and ws["F1"].value == "Our assumption"
    # Mode B must not close an answer to an older question revision.
    q["questions"] = [dict(q["questions"][0], status="Closed")]
    (d / "q.json").write_text(json.dumps(q))
    with contextlib.redirect_stdout(io.StringIO()):
        qa_xlsx.write(d / "q.json", out)
    ws = openpyxl.load_workbook(out)["Q&A"]
    assert ws["J2"].value == "Needs reconfirmation" and ws["H2"].value == "はい、その通りです。"
    q["questions"][0]["reconfirmed_revision"] = got[0]["artifact_metadata"]["revision"]
    (d / "q.json").write_text(json.dumps(q))
    with contextlib.redirect_stdout(io.StringIO()):
        qa_xlsx.write(d / "q.json", out)
    ws = openpyxl.load_workbook(out)["Q&A"]
    assert ws["J2"].value == "Closed" and ws["H2"].value == "はい、その通りです。"
    # a JSON answer that differs from the client's cell is a conflict, never an overwrite; answer_update must quote the
    # cell it replaces and is one-shot, so a newer client answer makes the same update a conflict again
    q["questions"] = [dict(q["questions"][0], answer="いいえ")]
    (d / "q.json").write_text(json.dumps(q))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            qa_xlsx.write(d / "q.json", out)
        raise AssertionError("conflicting answer overwrote the client's cell")
    except ValueError as e:
        assert "answer_update" in str(e), e
    assert openpyxl.load_workbook(out)["Q&A"]["H2"].value == "はい、その通りです。"
    q["questions"][0]["answer_update"] = {"actor": "qa", "reason": "Client corrected it by mail", "replaces": "はい、その通りです。"}
    (d / "q.json").write_text(json.dumps(q))
    for _ in range(2):  # applying twice is a no-op
        with contextlib.redirect_stdout(io.StringIO()):
            qa_xlsx.write(d / "q.json", out)
    assert openpyxl.load_workbook(out)["Q&A"]["H2"].value == "いいえ"
    wb = openpyxl.load_workbook(out); wb["Q&A"]["H2"] = "やはり、はい"; wb.save(out)  # newer client answer
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            qa_xlsx.write(d / "q.json", out)
        raise AssertionError("stale answer_update clobbered a newer client answer")
    except ValueError as e:
        assert "newer client answer" in str(e), e
    assert openpyxl.load_workbook(out)["Q&A"]["H2"].value == "やはり、はい"
    print("ok")


if __name__ == "__main__":
    main()
