"""Run: uv run --with openpyxl python tests/test_tc_xlsx.py"""
import contextlib, io, json, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import openpyxl
import tc_xlsx
from contracts import case_revision


def run(*argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        tc_xlsx.main(list(argv))
    return buf.getvalue()


def main():
    d = Path(tempfile.mkdtemp())
    out = d / "Testcase_x.xlsx"
    cases = {"sheet": "Testcase_Buy", "cases": [
        {"id": "TC-buy-0001", "large": "Buy", "medium": "Param", "small": "id80 missing", "pre": "-", "data": "id80=[not sent]",
         "steps": "- Open", "expected": ["Error screen", "Log CO-990"], "trace": "S-1"},
        {"id": "TC-buy-0002", "large": "Buy", "small": "id80 empty", "expected": "- Error screen", "trace": "S-1"},
    ]}
    (d / "c.json").write_text(json.dumps(cases))
    run("write", str(d / "c.json"), str(out), "--project", "ROBO")

    wb = openpyxl.load_workbook(out)
    ws = wb["Testcase_Buy"]
    assert ws["Y4"].value == "TC-buy-0001" and ws["Y5"].value == "TC-buy-0002"
    assert ws["H4"].value == "- Error screen\n- Log CO-990"
    assert "$K$4:$K$5" in ws["AB2"].value, ws["AB2"].value
    assert wb["Cover"]["H1"].value == "ROBO"

    # re-write: update 0002, add 0003, order and rows stable
    cases["cases"] = [{"id": "TC-buy-0003", "small": "new"}, {"id": "TC-buy-0002", "small": "id80 empty (v2)", "obsolete": True}]
    (d / "c.json").write_text(json.dumps(cases))
    run("write", str(d / "c.json"), str(out))
    ws = openpyxl.load_workbook(out)["Testcase_Buy"]
    assert ws["Y5"].value == "TC-buy-0002" and ws["D5"].value == "id80 empty (v2)"
    assert ws["AF5"].value.startswith("OBSOLETE")
    assert ws["Y6"].value == "TC-buy-0003"
    assert ws["Y4"].value == "TC-buy-0001" and ws["D4"].value == "id80 missing"

    # human filled round 1 of 0001 -> agent must not overwrite
    wb = openpyxl.load_workbook(out)
    wb["Testcase_Buy"]["J4"] = "NguyenNT"; wb["Testcase_Buy"]["K4"] = "NG"
    wb.save(out)
    res = {"cases": [{"id": "TC-buy-0001", "status": "OK"}, {"id": "TC-buy-0002", "status": "Flaky", "note": "retry ok",
                     "case_revision": case_revision(cases["cases"][1])},
                     {"id": "TC-nope", "status": "OK"}]}
    (d / "r.json").write_text(json.dumps(res))
    rep = json.loads(run("results", str(d / "r.json"), str(out), "--sheet", "Testcase_Buy", "--round", "1", "--date", "2026-10-20"))
    assert rep.pop("file") == str(out.resolve())
    assert rep == {"written": 1, "skipped_human": ["TC-buy-0001"], "missing_id": ["TC-nope"]}, rep
    ws = openpyxl.load_workbook(out)["Testcase_Buy"]
    assert ws["K4"].value == "NG" and ws["J4"].value == "NguyenNT"
    assert ws["J5"].value == "Auto" and ws["K5"].value == "NG" and ws["L5"].value == "[Flaky] retry ok"

    # agent may overwrite its own previous Auto result
    res["cases"] = [{"id": "TC-buy-0002", "status": "OK", "case_revision": case_revision(cases["cases"][1])}]
    (d / "r.json").write_text(json.dumps(res))
    run("results", str(d / "r.json"), str(out), "--sheet", "Testcase_Buy", "--round", "1")
    assert openpyxl.load_workbook(out)["Testcase_Buy"]["K5"].value == "OK"

    got = json.loads(run("read", str(out), "--sheet", "Testcase_Buy"))
    assert [c["id"] for c in got["cases"]] == ["TC-buy-0001", "TC-buy-0002", "TC-buy-0003"]
    assert got["cases"][0]["expected"] == ["Error screen", "Log CO-990"]
    assert got["cases"][1]["obsolete"] is True
    # custom layout: another project's template (header row 1, no Cover, different columns)
    tpl = d / "other.xlsx"
    wb = openpyxl.Workbook(); t = wb.active; t.title = "TEMPLATE"
    for col, h in zip("ABCDEFGHIJ", ["Feature", "Case", "Precondition", "Steps", "Expected", "Key", "Date", "By", "Result", "Memo"]):
        t[f"{col}1"] = h
    t["L1"] = '=COUNTIF($I$2:$I$100,"Passed")'
    wb.save(tpl)
    layout = {"template_sheet": "TEMPLATE", "header_row": 1, "first_row": 2, "no_col": None,
              "cols": {"large": "A", "small": "B", "pre": "C", "steps": "D", "expected": "E"},
              "id_col": "F", "trace_col": None, "rounds": {"1": ["G", "H", "I", "J"]},
              "status_map": {"OK": "Passed", "NG": "Failed", "Flaky": "Failed", "Pending": "Blocked", "Not test": "Skipped"},
              "cover": None}
    (d / "layout.json").write_text(json.dumps(layout))
    out2 = d / "TC_other.xlsx"
    (d / "c2.json").write_text(json.dumps({"sheet": "Login", "cases": [
        {"id": "TC-login-0001", "large": "Login", "small": "wrong password", "expected": ["Error shown"], "medium": "ignored"}]}))
    run("write", str(d / "c2.json"), str(out2), "--template", str(tpl), "--layout", str(d / "layout.json"), "--project", "X")
    ws = openpyxl.load_workbook(out2)["Login"]
    assert ws["F2"].value == "TC-login-0001" and ws["B2"].value == "wrong password" and ws["E2"].value == "- Error shown"
    assert ws["L1"].value == '=COUNTIF($I$2:$I$2,"Passed")', ws["L1"].value
    (d / "r2.json").write_text(json.dumps({"cases": [{"id": "TC-login-0001", "status": "OK"}]}))
    run("results", str(d / "r2.json"), str(out2), "--sheet", "Login", "--round", "1", "--layout", str(d / "layout.json"))
    ws = openpyxl.load_workbook(out2)["Login"]
    assert ws["H2"].value == "Auto" and ws["I2"].value == "Passed"
    got = json.loads(run("read", str(out2), "--sheet", "Login", "--layout", str(d / "layout.json")))
    assert got["cases"][0]["expected"] == ["Error shown"] and got["cases"][0]["obsolete"] is False

    # relabel default template header to English only (non-Japanese client)
    en = d / "tpl_en.xlsx"
    run("relabel", str(tc_xlsx.TEMPLATE), str(en), "--lang", "en")
    ws = openpyxl.load_workbook(en)["_TEMPLATE"]
    assert ws["H3"].value == "Expected result" and ws["K3"].value == "Test result" and ws["A3"].value == "No."
    # kind round-trips through the hidden trace column
    (d / "k.json").write_text(json.dumps({"sheet": "K", "cases": [{"id": "TC-k-0001", "small": "x", "kind": "boundary", "trace": "S-01-01"}]}))
    run("write", str(d / "k.json"), str(d / "K.xlsx"))
    got = json.loads(run("read", str(d / "K.xlsx"), "--sheet", "K"))["cases"][0]
    assert got["kind"] == "boundary" and got["trace"] == "S-01-01", got

    # coverage: every spec item needs each kind, or an n/a reason
    cov = {"cases": [{"id": "a", "kind": "happy", "trace": "S-01-01"}, {"id": "b", "kind": "boundary", "trace": "S-01-01; Q-001"},
                     {"id": "c", "kind": "negative", "trace": "S-01-01"}, {"id": "d", "kind": "happy", "trace": "S-01-02"},
                     {"id": "e", "trace": "S-01-02"}, {"id": "f", "kind": "edge", "trace": "S-01-01", "obsolete": True}]}
    (d / "cov.json").write_text(json.dumps(cov))
    out_ = io.StringIO()
    with contextlib.redirect_stdout(out_):
        rc = tc_xlsx.coverage(d / "cov.json")
    text = out_.getvalue()
    assert rc == 1 and "S-01-01 edge" in text and "unlabelled" in text and "cases without a valid kind (1): e" in text, text
    assert "S-01-01 boundary trio (1/3 per limit)" in text, text   # one boundary case is not a trio
    (d / "coverage.md").write_text("- S-01-01 edge: n/a — no optional inputs\n- S-01-02 all: n/a — informational item\n- S-01-01 trio: n/a — value is an enum, no numeric limit\n")
    cov["cases"] = [c for c in cov["cases"] if c["id"] != "e"]
    (d / "cov.json").write_text(json.dumps(cov))
    with contextlib.redirect_stdout(io.StringIO()):
        assert tc_xlsx.coverage(d / "cov.json", d / "coverage.md") == 0
    # a spec item with no case at all (only in trace.json) is a gap too
    (d / "trace.json").write_text(json.dumps({"items": [{"id": "S-01-01"}, {"id": "S-01-03"}]}))
    out_ = io.StringIO()
    with contextlib.redirect_stdout(out_):
        assert tc_xlsx.coverage(d / "cov.json", d / "coverage.md", d / "trace.json") == 1
    assert "S-01-03 happy" in out_.getvalue()
    # import: a hand-written team sheet (merged large item, blank medium) gets stable ids in a hidden column
    team = openpyxl.Workbook(); ws = team.active; ws.title = "TC"
    ws["B4"], ws["C4"], ws["D4"], ws["H4"] = "Screen A", "Params", "missing id", "- Error CO-990"
    ws["D5"], ws["H5"] = "too long", "- Error CO-991"
    ws["B6"], ws["C6"], ws["D6"], ws["H6"] = "Screen B", "Coupons", "list", "- 3 rows\n- sorted"
    ws.merge_cells("B4:B5")
    team.save(d / "team.xlsx")
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        tc_xlsx.import_sheet(d / "team.xlsx", d / "work.xlsx", "TC", "buy", tc_xlsx.DEFAULT_LAYOUT)
    got = json.loads(out.getvalue())["cases"]
    assert [c["id"] for c in got] == ["TC-buy-0001", "TC-buy-0002", "TC-buy-0003"], got
    assert got[1]["large"] == "Screen A" and got[1]["medium"] == "Params" and got[2]["expected"] == ["3 rows", "sorted"], got
    assert openpyxl.load_workbook(d / "team.xlsx").active["Y4"].value is None          # the original is never touched
    wk = openpyxl.load_workbook(d / "work.xlsx"); wk["TC"]["D7"], wk["TC"]["H7"] = "new row", "- x"; wk.save(d / "work.xlsx")
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        tc_xlsx.import_sheet(d / "work.xlsx", d / "work2.xlsx", "TC", "buy", tc_xlsx.DEFAULT_LAYOUT)
    assert [c["id"] for c in json.loads(out.getvalue())["cases"]] == ["TC-buy-0001", "TC-buy-0002", "TC-buy-0003", "TC-buy-0004"]

    # struck text is removed text: struck runs dropped, fully struck and hidden rows left out; --rows picks one feature
    from openpyxl.styles import Font
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont
    tb = openpyxl.Workbook(); ws = tb.active; ws.title = "PHASE"
    for r, (large, small, exp) in enumerate([("BATCH_A", "live", "- ok"), (None, "removed", "- gone"), (None, "hidden", "- old"),
                                             (None, "partly", None), ("BATCH_B", "other feature", "- z")], 4):
        if large:
            ws[f"B{r}"] = large
        ws[f"D{r}"] = small
        if exp:
            ws[f"H{r}"] = exp
    ws["D5"].font = Font(strike=True); ws["H5"].font = Font(strike=True)
    ws.row_dimensions[6].hidden = True
    ws["H7"] = CellRichText(["- kept line\n- ", TextBlock(InlineFont(strike=True), "dropped line")])
    tb.save(d / "phase.xlsx")
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        tc_xlsx.main(["import", str(d / "phase.xlsx"), str(d / "phase-work.xlsx"), "--sheet", "PHASE", "--feature", "a", "--rows", "4-7"])
    got = json.loads(out.getvalue())["cases"]
    # a hidden row stays: a filter or a collapsed group hides rows the same way
    assert [(c["id"], c["small"], c["large"]) for c in got] == [("TC-a-0001", "live", "BATCH_A"), ("TC-a-0002", "hidden", "BATCH_A"),
                                                                ("TC-a-0003", "partly", "BATCH_A")], got
    assert got[2]["expected"] == ["kept line"], got[2]
    assert "1 struck rows" in err.getvalue() and "imported 1 hidden rows [6]" in err.getvalue(), err.getvalue()
    # the team strikes a case an earlier import gave an id: re-import reports it obsolete, so its test gets deleted
    wk = openpyxl.load_workbook(d / "phase-work.xlsx", rich_text=True); wk["PHASE"]["D4"].font = Font(strike=True)
    wk["PHASE"]["H4"].font = Font(strike=True); wk.save(d / "phase-work.xlsx")
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        tc_xlsx.main(["import", str(d / "phase-work.xlsx"), str(d / "phase-work2.xlsx"), "--sheet", "PHASE", "--feature", "a", "--rows", "4-7"])
    got = {c["id"]: c for c in json.loads(out.getvalue())["cases"]}
    assert got["TC-a-0001"]["obsolete"] and not got["TC-a-0002"]["obsolete"] and not got["TC-a-0003"]["obsolete"], got
    print("ok")


if __name__ == "__main__":
    main()
