"""Run: uv run --with openpyxl python tests/test_golden_compare.py"""
import contextlib, io, json, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import openpyxl
from openpyxl.styles import Font
import golden_compare


def main():
    d = Path(tempfile.mkdtemp())
    # manual sheet in the VFA layout: merged large item, a hidden row, a struck (removed) case, another feature below
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Testcase_Batch_PHASE 0"
    ws["A3"] = "No."
    rows = [(1, "BATCH_X start", "Step 1", "Get TBL31 record", "- TBL31 queried"),
            (2, None, "Step 1", "process_flag=1", "- Batch stops\n- Log written"),
            (3, None, "Step 2", "hidden case", "- x"),
            (4, None, "Step 2", "removed case", "- y"),
            (5, "BATCH_Y start", "Step 1", "other feature", "- z")]
    for i, (no, large, medium, small, expected) in enumerate(rows, 4):
        ws[f"A{i}"], ws[f"C{i}"], ws[f"D{i}"], ws[f"H{i}"] = no, medium, small, expected
        if large:
            ws[f"B{i}"] = large
    ws.merge_cells("B4:B7")
    ws.row_dimensions[6].hidden = True
    ws["D7"].font = Font(strike=True); ws["H7"].font = Font(strike=True)
    from openpyxl.comments import Comment
    ws["D7"].comment = Comment("dropped in v2", "QA")  # a comment must not hide that the case is struck
    ws["H5"].font = Font(color="FFFF0000")  # a change marker must not leak into the case text
    wb.create_sheet("Style examples")["A1"] = "keep"
    wb.create_sheet("REF_BatchX")["A1"] = "a cleaned copy of the golden rows"
    wb.save(d / "manual.xlsx")

    feat = d / "ws/qa/batch-x"; (feat / "spec/dump").mkdir(parents=True)
    (feat / "analysis.md").write_text("# Analysis")
    (feat / "trace.json").write_text(json.dumps({"items": [{"id": "S-1", "tc": ["TC-batch-x-0001"], "assumption_only": True}]}))
    (feat / "qa.json").write_text("{}")
    (feat / "qa-answers-2026-10-20.md").write_text("Status: applied 2026-10-20 — cases: TC-batch-x-0007\n\nQ-001 decided")
    (feat / "spec/ref-dump").mkdir(); (feat / "spec/ref-dump/05_golden.txt").write_text("the answers")
    (feat / "cases.json").write_text("{}"); (feat / "audit.md").write_text("old")  # outputs never freeze
    case = d / "ws/golden/batch-x"
    with contextlib.redirect_stdout(io.StringIO()):
        golden_compare.main(["freeze", str(feat), str(case), "--golden", str(d / "manual.xlsx"),
                             "--sheet", "Testcase_Batch_PHASE 0", "--rows", "4-7", "--reference-drop", "REF_BatchX"])
    g = json.loads((case / "golden.json").read_text())
    assert [c["id"] for c in g["cases"]] == ["G-1", "G-2", "G-3"] and g["skipped"] == {"struck": 1, "hidden_kept": 1}, g
    assert g["cases"][1]["large"] == "BATCH_X start" and g["cases"][1]["expected"] == ["Batch stops", "Log written"], g["cases"][1]
    assert not (case / "inputs/cases.json").exists() and not (case / "inputs/audit.md").exists()
    assert json.loads((case / "inputs/trace.json").read_text())["items"][0]["tc"] == []
    assert not (case / "inputs/spec/ref-dump").exists()  # the dumped reference may hold the golden sheet

    scratch = d / "ws/qa/_golden-batch-x"
    with contextlib.redirect_stdout(io.StringIO()):
        golden_compare.main(["prepare", str(case), str(scratch), "--reference", str(d / "manual.xlsx")])
    assert openpyxl.load_workbook(scratch / "reference.xlsx").sheetnames == ["Style examples"]  # no answers to copy
    qa = (scratch / "qa-answers-2026-10-20.md").read_text()
    assert qa.startswith("Status: applied (golden freeze)") and "TC-batch-x-0007" not in qa and "Q-001 decided" in qa, qa

    (scratch / "cases.json").write_text(json.dumps({"cases": [{"id": "TC-batch-x-0001"}, {"id": "TC-batch-x-0002"},
                                                              {"id": "TC-batch-x-0003", "obsolete": True}]}))
    (d / "m1.json").write_text('{"golden": [{"id": "G-1", "cases": ["TC-batch-x-0001"], "audit": null, "out_of_spec": null},'
                               '{"id": "G-2", "cases": [], "audit": "Missing: process_flag=1 stops", "out_of_spec": null},'
                               '{"id": "G-3", "cases": [], "audit": null, "out_of_spec": "old hidden draft"}]}')
    with contextlib.redirect_stdout(io.StringIO()):
        rc = golden_compare.main(["score", str(case), str(scratch), str(d / "m1.json"), "--plugin-rev", "abc"])
    s = json.loads((scratch / "score.json").read_text())
    assert rc == 0 and s["recall"] == 0.5 and s["audit_catch"] == 1.0 and s["extra"] == 1 and s["generated"] == 2, s
    # the next run catches less: flagged as a regression against the previous run
    (d / "m2.json").write_text('{"golden": [{"id": "G-1", "cases": ["TC-batch-x-0001"]}]}')
    (d / "m3.json").write_text('{"golden": [{"id": "G-2", "cases": []}, {"id": "G-3", "cases": [], "out_of_spec": "draft"}]}')  # split matchers
    with contextlib.redirect_stdout(io.StringIO()):
        rc = golden_compare.main(["score", str(case), str(scratch), str(d / "m2.json"), str(d / "m3.json")])
    s = json.loads((scratch / "score.json").read_text())
    assert rc == 1 and s["regression"] == ["audit_catch 1.0 -> 0.0"] and s["previous"]["plugin_rev"] == "abc", s
    assert len((case / "history.jsonl").read_text().splitlines()) == 2
    # a re-run is judged against the last good run, not the flagged one; --accept makes a drop the new baseline
    with contextlib.redirect_stdout(io.StringIO()):
        assert golden_compare.main(["score", str(case), str(scratch), str(d / "m2.json"), str(d / "m3.json")]) == 1
        assert golden_compare.main(["score", str(case), str(scratch), str(d / "m2.json"), str(d / "m3.json"), "--accept"]) == 0
        assert golden_compare.main(["score", str(case), str(scratch), str(d / "m2.json"), str(d / "m3.json")]) == 0
    # every golden case out_of_spec = nothing measured: a regression after a numeric baseline, never a baseline itself
    (d / "m5.json").write_text('{"golden": [{"id": "G-1", "cases": [], "out_of_spec": "x"}, {"id": "G-2", "cases": [], "out_of_spec": "x"},'
                               '{"id": "G-3", "cases": [], "out_of_spec": "x"}]}')
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = golden_compare.main(["score", str(case), str(scratch), str(d / "m5.json")])
    s = json.loads((scratch / "score.json").read_text())
    assert rc == 1 and s["recall"] is None and s["regression"] == ["recall 0.5 -> null (every golden case marked out_of_spec)"], s
    assert "warning: recall is null" in out.getvalue(), out.getvalue()
    with contextlib.redirect_stdout(io.StringIO()):
        assert golden_compare.main(["score", str(case), str(scratch), str(d / "m5.json"), "--accept"]) == 0
        assert golden_compare.main(["score", str(case), str(scratch), str(d / "m2.json"), str(d / "m3.json")]) == 0
    s = json.loads((scratch / "score.json").read_text())
    assert s["previous"]["recall"] == 0.5, s  # the accepted null run is skipped as baseline
    # one verdict per golden id across split match files; a blank audit quote is no catch
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            golden_compare.main(["score", str(case), str(scratch), str(d / "m2.json"), str(d / "m2.json"), str(d / "m3.json")])
        raise AssertionError("duplicate verdicts accepted")
    except SystemExit as e:
        assert "two verdicts for G-1" in str(e), e
    (d / "m6.json").write_text('{"golden": [{"id": "G-1", "cases": ["TC-batch-x-0001"]}, {"id": "G-2", "cases": [], "audit": " "},'
                               '{"id": "G-3", "cases": [], "out_of_spec": "draft"}]}')
    with contextlib.redirect_stdout(io.StringIO()):
        golden_compare.main(["score", str(case), str(scratch), str(d / "m6.json")])
    assert json.loads((scratch / "score.json").read_text())["audit_caught"] == 0
    # a reference whose only sheet is the golden one leaves nothing to write
    only = openpyxl.Workbook(); only.active.title = "Testcase_Batch_PHASE 0"; only.save(d / "only.xlsx")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        golden_compare.main(["prepare", str(case), str(d / "ws/qa/_golden-only"), "--reference", str(d / "only.xlsx")])
    assert not (d / "ws/qa/_golden-only/reference.xlsx").exists() and "reference.xlsx not written" in out.getvalue(), out.getvalue()
    # freezing again starts a new history
    with contextlib.redirect_stdout(io.StringIO()):
        golden_compare.main(["freeze", str(feat), str(case), "--golden", str(d / "manual.xlsx"), "--sheet", "Testcase_Batch_PHASE 0"])
    assert not (case / "history.jsonl").exists() and len(list(case.glob("history-*.jsonl"))) == 1
    print("ok")


if __name__ == "__main__":
    main()
