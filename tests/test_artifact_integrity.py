"""Pure local mock regressions for spec/Excel revision and trace integrity."""
import contextlib
import io
import json
import struct
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import openpyxl
import cases_ts
import qa_xlsx
import spec_diff
import spec_xlsx
import tc_xlsx
from contracts import case_revision


def quiet(fn, *args, **kwargs):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        result = fn(*args, **kwargs)
    return result, buf.getvalue()


def fails(fn, *args, **kwargs):
    try:
        quiet(fn, *args, **kwargs)
    except ValueError:
        return
    raise AssertionError(f"{fn.__name__} should reject invalid input")


def put(path, value):
    path.write_text(json.dumps(value))
    return path


def mock_template(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Blank"
    for col, text in zip("ABCDEFGHIJ", ["Title", "Input", "Steps", "Expected", "ID", "Date", "Tester", "Result", "Notes", "Trace"]):
        ws[f"{col}1"] = text
    ws["K1"] = "CLIENT CONTENT"
    wb.save(path)
    return {"template_sheet": "Blank", "first_row": 2, "header_row": 1, "no_col": None,
            "cols": {"small": "A", "data": "B", "steps": "C", "expected": "D"},
            "id_col": "E", "trace_col": "J", "rounds": {"1": ["F", "G", "H", "I"]},
            "status_map": {"OK": "Passed", "NG": "Failed"}, "cover": None}


def test_spec(d):
    old = openpyxl.Workbook(); old.active.title = "Keep"; old.active["A1"] = "unchanged"
    ws = old.create_sheet("Deleted"); ws["B2"] = "removed requirement"
    old.save(d / "old.xlsx")
    new = openpyxl.Workbook(); new.active.title = "Keep"; new.active["A1"] = "unchanged"
    new.save(d / "new.xlsx")
    trace = put(d / "trace.json", {"items": [{"id": "S-02-01", "sheet": "Deleted", "ref": "B2:C3"}]})
    quiet(spec_diff.diff_workbooks, d / "old.xlsx", d / "new.xlsx", json_out=d / "diff.json", trace=trace)
    removed = json.loads((d / "diff.json").read_text())
    assert any(r["kind"] == "sheet removed" and r["items"] == ["S-02-01"] for r in removed)
    assert any(r["kind"] == "row removed" and r["items"] == ["S-02-01"] for r in removed)

    records = [{"kind": "changed", "sheet": "Spec_v2", "old_sheet": "Spec_v1", "old_ref": "F8", "old_row": 8}]
    spec_diff.annotate(records, [
        {"id": "correct", "sheet": "Spec_v1", "ref": "$E$7–$G$9"},
        {"id": "wrong-column", "sheet": "Spec_v1", "ref": "A7:B9"},
        {"id": "wrong-sheet", "sheet": "Other", "ref": "E7:G9"},
        {"id": "new-sheet", "sheet": "Spec_v2", "ref": "E7:G9"},
        {"id": "missing-sheet", "ref": "E7:G9"},
    ])
    assert records[0]["items"] == ["correct"]
    assert records[0]["annotation_warnings"]["unscoped_trace_ids"] == ["missing-sheet"]

    # No Excel cache exists in an openpyxl-created formula; it must remain visible.
    wb = openpyxl.Workbook(); wb.active.title = "Formulas"; wb.active["B2"] = '=IF(A1>10,"reject","accept")'
    wb.save(d / "formula.xlsx")
    quiet(spec_xlsx.main, d / "formula.xlsx", d / "dump")
    index = json.loads((d / "dump/index.json").read_text())
    assert index["requires_formula_review"] is True
    assert index["sheets"][0]["uncalculated_formulas"][0]["ref"] == "B2"
    assert "UNCALCULATED FORMULA" in (d / "dump" / index["sheets"][0]["file"]).read_text()
    wb.active["B2"] = '=IF(A1>20,"reject","accept")'; wb.save(d / "formula2.xlsx")
    quiet(spec_diff.diff_workbooks, d / "formula.xlsx", d / "formula2.xlsx", json_out=d / "formula-diff.json")
    assert json.loads((d / "formula-diff.json").read_text())


def png(rgb):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"\x00" + bytes(rgb))) + chunk(b"IEND", b"")


def test_images(d):
    # Build only package XML, avoiding any image-generation dependency or external image.
    wb = openpyxl.Workbook(); wb.save(d / "images.xlsx")
    path = d / "images.xlsx"
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    parts["xl/worksheets/_rels/sheet1.xml.rels"] = b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="drawing1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing" Target="../drawings/drawing1.xml"/></Relationships>'
    anchors = []
    for n in (1, 2):
        anchors.append(f'<oneCellAnchor><from><col>1</col><row>1</row></from><pic><blipFill><a:blip r:embed="rId{n}"/></blipFill></pic></oneCellAnchor>')
    parts["xl/drawings/drawing1.xml"] = ('<wsDr xmlns="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">' + ''.join(anchors) + '</wsDr>').encode()
    parts["xl/drawings/_rels/drawing1.xml.rels"] = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + ''.join(f'<Relationship Id="rId{n}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/image{n}.png"/>' for n in (1, 2)) + '</Relationships>').encode()
    parts["xl/media/image1.png"] = png((255, 0, 0)); parts["xl/media/image2.png"] = png((0, 0, 255))
    with zipfile.ZipFile(path, "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)
    visuals = spec_xlsx.visuals_by_sheet(path, d / "pictures")["Sheet"]
    files = [v["file"] for v in visuals]
    assert len(files) == len(set(files)) == 2
    assert (d / files[0]).read_bytes() != (d / files[1]).read_bytes()


def test_cases(d):
    layout = mock_template(d / "template.xlsx")
    out = d / "cases.xlsx"
    c = {"id": "TC-mock-0001", "small": "Limit", "data": "10", "steps": "submit", "expected": ["accepted"], "kind": "happy", "trace": "S-01-01"}
    source = put(d / "cases.json", {"sheet": "Cases", "cases": [c]})
    quiet(tc_xlsx.write, source, out, d / "template.xlsx", layout, None)
    results = put(d / "results.json", {"cases": [{"id": c["id"], "status": "OK", "case_revision": case_revision(c)}]})
    quiet(tc_xlsx.results, results, out, "Cases", "1", "2026-10-22", layout)
    wb = openpyxl.load_workbook(out); wb["Cases"]["G2"] = "Human QA"; wb.save(out)
    old_revision = case_revision(c)
    c["expected"] = ["rejected"]
    put(source, {"sheet": "Cases", "cases": [c]})
    quiet(tc_xlsx.write, source, out, d / "template.xlsx", layout, None)
    wb = openpyxl.load_workbook(out)
    assert wb["Cases"]["G2"].value == "Human QA" and wb["Cases"]["H2"].value == "Passed"
    assert "STALE" in wb["Cases"]["H2"].comment.text and wb["Cases"]["K1"].value == "CLIENT CONTENT"
    assert tc_xlsx.META_SHEET not in wb.sheetnames and tc_xlsx.sidecar(out).exists()  # metadata never ships inside the deliverable
    meta = tc_xlsx.load_metadata(out)[("case", "Cases", c["id"])]
    assert meta["stale_rounds"] == ["1"] and meta["history"][0]["revision"] == old_revision
    assert meta["history"][0]["results"]["1"]["tester"] == "Human QA"
    assert meta["history"][0]["case"]["expected"] == ["accepted"]
    # Even a matching automated rerun must preserve a human-owned result.
    put(results, {"cases": [{"id": c["id"], "status": "OK", "case_revision": case_revision(c)}]})
    _, summary = quiet(tc_xlsx.results, results, out, "Cases", "1", "2026-10-22", layout)
    assert json.loads(summary)["skipped_human"] == [c["id"]]
    assert tc_xlsx.load_metadata(out)[("case", "Cases", c["id"])]["stale_rounds"] == ["1"]
    # On an Auto-owned round, an old or missing revision cannot clear staleness.
    wb = openpyxl.load_workbook(out); wb["Cases"]["G2"] = "Auto"; wb.save(out)
    for revision in (None, old_revision):
        put(results, {"cases": [{"id": c["id"], "status": "OK", **({"case_revision": revision} if revision else {})}]})
        _, summary = quiet(tc_xlsx.results, results, out, "Cases", "1", "2026-10-22", layout)
        assert json.loads(summary)["rejected_revision"] == [c["id"]]
    put(results, {"cases": [{"id": c["id"], "status": "NG", "case_revision": case_revision(c)}]})
    quiet(tc_xlsx.results, results, out, "Cases", "1", "2026-10-22", layout)
    wb = openpyxl.load_workbook(out)
    assert wb["Cases"]["H2"].value == "Failed" and wb["Cases"]["H2"].comment is None
    assert tc_xlsx.load_metadata(out)[("case", "Cases", c["id"])]["stale_rounds"] == []
    _, exported = quiet(tc_xlsx.read, out, "Cases", layout)
    assert json.loads(exported)["cases"][0]["artifact_metadata"]["revision"] == case_revision(c)

    before = out.read_bytes()
    put(source, {"sheet": "Cases", "cases": [c, c]})
    fails(tc_xlsx.write, source, out, d / "template.xlsx", layout, None)
    assert before == out.read_bytes()
    fails(cases_ts.main, source, d / "cases.gen.ts")
    put(source, {"sheet": "Cases", "cases": [c]})
    quiet(cases_ts.main, source, d / "cases.gen.ts")
    assert case_revision(c) in (d / "cases.gen.ts").read_text()
    fails(tc_xlsx.coverage, source, None, d / "missing-trace.json")
    put(source, {"cases": [dict(c, trace="")]})
    assert quiet(tc_xlsx.coverage, source)[0] == 1
    put(source, {"cases": []})
    assert quiet(tc_xlsx.coverage, source)[0] == 1

    # A client sheet that happens to be named like the old metadata sheet is client data: left alone, never parsed.
    wb = openpyxl.load_workbook(d / "template.xlsx"); wb.create_sheet("_dev2_meta")["A1"] = "client notes"
    wb.save(d / "collision.xlsx")
    put(source, {"sheet": "Cases", "cases": [c]})
    quiet(tc_xlsx.write, source, d / "collision-out.xlsx", d / "collision.xlsx", layout, None)
    assert openpyxl.load_workbook(d / "collision-out.xlsx")["_dev2_meta"]["A1"].value == "client notes"
    # A legacy filled workbook (no sidecar) has no trustworthy result revision; preserve its
    # human cells, retain a snapshot and mark that result unverified on adoption.
    legacy = d / "legacy.xlsx"
    wb = openpyxl.load_workbook(out)
    wb["Cases"]["G2"] = "Legacy QA"; wb["Cases"]["H2"] = "Passed"; wb.save(legacy)
    assert not tc_xlsx.sidecar(legacy).exists()
    quiet(tc_xlsx.write, source, legacy, d / "template.xlsx", layout, None)
    wb = openpyxl.load_workbook(legacy)
    meta = tc_xlsx.load_metadata(legacy)[("case", "Cases", c["id"])]
    assert meta["stale_rounds"] == ["1"] and meta["history"][0]["reason"] == "unverified_legacy"
    assert wb["Cases"]["G2"].value == "Legacy QA" and wb["Cases"]["H2"].value == "Passed"
    # A workbook from an earlier build carried the metadata in a hidden sheet: read once, dropped on the next save.
    old_style = d / "old-style.xlsx"
    wb = openpyxl.load_workbook(out); ms = wb.create_sheet(tc_xlsx.META_SHEET); ms["A1"] = tc_xlsx.META_MARKER
    ms.append(["kind", "sheet", "id", "part", "json"])
    ms.append(["case", "Cases", c["id"], 0, json.dumps({**meta, "history": [{"note": "from the hidden sheet"}]})]); wb.save(old_style)
    assert tc_xlsx.load_metadata(old_style)[("case", "Cases", c["id"])]["history"][-1]["note"] == "from the hidden sheet"
    quiet(tc_xlsx.write, source, old_style, d / "template.xlsx", layout, None)
    assert tc_xlsx.META_SHEET not in openpyxl.load_workbook(old_style).sheetnames and tc_xlsx.sidecar(old_style).exists()
    assert tc_xlsx.load_metadata(old_style)[("case", "Cases", c["id"])]["history"][0]["note"] == "from the hidden sheet"
    # Long answer/result history is not bound by Excel's per-cell limit.
    meta["history"].append({"note": "history " * 10000})
    metadata = tc_xlsx.load_metadata(legacy); metadata[("case", "Cases", c["id"])] = meta
    tc_xlsx.save_metadata(legacy, metadata)
    assert tc_xlsx.load_metadata(legacy)[("case", "Cases", c["id"])]["history"][-1]["note"] == "history " * 10000


def test_qa(d):
    q = {"no": "Q-001", "question": {"en": "Is 10 the limit?"}, "assumption": "10"}
    source = put(d / "qa.json", {"questions": [q]})
    out = d / "qa.xlsx"
    quiet(qa_xlsx.write, source, out, ("en",))
    wb = openpyxl.load_workbook(out); ws = wb["Q&A"]
    ws["H2"] = "Yes"; ws["I2"] = "Mock PM"; ws["J2"] = "Answered"; wb.save(out)
    q["status"] = "Closed"; put(source, {"questions": [q]})
    quiet(qa_xlsx.write, source, out, ("en",))
    assert openpyxl.load_workbook(out)["Q&A"]["J2"].value == "Closed"
    q["question"]["en"] = "Is 20 the limit?"; q["assumption"] = "20"
    put(source, {"questions": [q]}); quiet(qa_xlsx.write, source, out, ("en",))
    _, text = quiet(qa_xlsx.read, out); got = json.loads(text)["questions"][0]
    assert got["answer"] == "Yes" and got["answered_by"] == "Mock PM" and got["status"] == "Needs reconfirmation"
    assert got["artifact_metadata"]["history"][0]["question"]["question"] == "Is 10 the limit?"
    assert got["artifact_metadata"]["history"][0]["question"]["answer"] == "Yes"
    quiet(qa_xlsx.write, source, out, ("en",))  # rerun must not silently close or duplicate history
    _, text = quiet(qa_xlsx.read, out); again = json.loads(text)["questions"][0]
    assert len(again["artifact_metadata"]["history"]) == 1 and again["status"] == "Needs reconfirmation"
    q["reconfirmed_revision"] = got["artifact_metadata"]["revision"]
    put(source, {"questions": [q]}); quiet(qa_xlsx.write, source, out, ("en",))
    _, text = quiet(qa_xlsx.read, out); confirmed = json.loads(text)["questions"][0]
    assert confirmed["status"] == "Closed" and confirmed["artifact_metadata"]["needs_reconfirmation"] is False
    before = out.read_bytes(); put(source, {"questions": [q, q]}); fails(qa_xlsx.write, source, out, ("en",))
    assert before == out.read_bytes()


def main():
    with tempfile.TemporaryDirectory(prefix="dev2-artifact-integrity-") as tmp:
        d = Path(tmp)
        test_spec(d)
        test_images(d)
        test_cases(d)
        test_qa(d)
    print("ok: artifact integrity mock regressions")


if __name__ == "__main__":
    main()
