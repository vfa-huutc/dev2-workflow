"""Run: uv run --with openpyxl python tests/test_spec_diff.py"""
import contextlib, io, json, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import openpyxl
from openpyxl.comments import Comment
from openpyxl.styles import Font
import spec_diff


def main():
    d = Path(tempfile.mkdtemp())
    wb = openpyxl.Workbook()
    old = wb.active; old.title = "Batch_v1.4"
    for r, (col, v) in enumerate([("A", "Title"), ("H", "remark 48"), ("B", "rule A"), ("B", "rule B"), ("B", "backup step"),
                                  ("B", "obsolete rule")], 1):
        old[f"{col}{r}"] = v
    new = wb.create_sheet("Batch_v1.5")
    rows = [("A", "Title"), ("A", "[v1.5] change note"), ("H", "remark 49"), ("B", "rule A"), ("B", "rule B"), ("B", "backup step")]
    for r, (col, v) in enumerate(rows, 1):
        new[f"{col}{r}"] = v
    new["B6"].font = Font(strike=True)                       # backup step struck = removed by the client
    new["B5"].comment = Comment("confirm with WB4", "client")  # comment added
    wb.save(d / "spec.xlsx")
    (d / "trace.json").write_text(json.dumps({"items": [{"id": "S-1", "sheet": "Batch_v1.4", "ref": "A1–H2"},
        {"id": "S-2", "sheet": "Batch_v1.4", "ref": "B3–B6"}]}))

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        spec_diff.main_args(["--sheets", "Batch_v1.4", "Batch_v1.5", str(d / "spec.xlsx"),
                             "--json", str(d / "diff.json"), "--trace", str(d / "trace.json")])
    text = out.getvalue()
    recs = json.loads((d / "diff.json").read_text())
    by = {(r["kind"], r["new_ref"] or r["old_ref"]): r for r in recs}

    assert by[("changed", "H3")]["old"] == "remark 48" and by[("changed", "H3")]["new"] == "remark 49"
    assert by[("changed", "H3")]["items"] == ["S-1"]                      # old row 2 is in S-1 (A1–H2)
    assert by[("changed", "B6")]["new"] == "~~backup step~~" and by[("changed", "B6")]["tag"] == "strikethrough only"
    assert "[comment: confirm with WB4]" in by[("changed", "B5")]["new"]
    assert by[("row added", "row 2")]["items"] == ["S-1"]                 # added row belongs with the row before it
    assert by[("row removed", "row 6")]["old"].endswith('"obsolete rule"') and by[("row removed", "row 6")]["items"] == ["S-2"]
    assert not any(r["kind"] == "changed" and r["new_ref"] == "B4" for r in recs)  # rule A only moved: not a change
    assert "[strikethrough only]" in text

    # change markers: red text, highlight fill, multi-row merged label; --tag lists version-tagged rows
    from openpyxl.styles import PatternFill
    wb2 = openpyxl.Workbook(); ws = wb2.active; ws.title = "Spec"
    ws["A1"] = "Execution day"; ws.merge_cells("A1:A3"); ws["B1"] = "3a run"
    ws["B2"] = "new rule"; ws["B2"].font = Font(color="FFFF0000"); ws["C2"] = "[v1.5]"
    ws["B3"] = "changed value"; ws["B3"].fill = PatternFill("solid", fgColor="FFFFFF00")
    wb2.save(d / "m.xlsx")
    rows = {r.where: r.cells for r in spec_diff.sheet_rows(spec_diff.Book(d / "m.xlsx").wb["Spec"])}
    assert rows[1][1] == "Execution day (merged A1:A3)" and rows[2][2] == "new rule [red]" and rows[3][2] == "changed value [fill FFFF00]", rows
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        spec_diff.main_args([str(d / "m.xlsx"), "--tag", "v1.5"])
    assert 'row 2: B="new rule [red]" | C="[v1.5]"' in out.getvalue() and "total: 1 items" in out.getvalue(), out.getvalue()

    # opt-in deletion hints (config.spec_hints): grey fills — literal, indexed, theme + tint — and white text; off by default
    from openpyxl.styles.colors import Color
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont
    import xml.etree.ElementTree as ET
    wb3 = openpyxl.Workbook(); ws = wb3.active; ws.title = "Spec"
    ws["A1"] = "error row"; ws["A1"].fill = PatternFill("solid", fgColor="FFD9D9D9")
    ws["A2"] = "api row"; ws["A2"].fill = PatternFill("solid", fgColor=Color(indexed=22))
    ws["A3"] = "theme grey"; ws["A3"].fill = PatternFill("solid", fgColor=Color(theme=0, tint=-0.1499984740745262))
    ws["A4"] = "header"; ws["A4"].fill = PatternFill("solid", fgColor="FFDDEBF7")  # pastel blue header styling
    ws["A5"] = "hidden"; ws["A5"].font = Font(color="FFFFFFFF")
    ws["A6"] = CellRichText(["keep ", TextBlock(InlineFont(color=Color(rgb="FFFFFFFF")), "gone")])
    ws["A7"] = "heading"; ws["A7"].font = Font(color="FFFFFFFF"); ws["A7"].fill = PatternFill("solid", fgColor="FFC00000")
    wb3.save(d / "h.xlsx")
    cells = lambda: {r.where: r.cells[1] for r in spec_diff.sheet_rows(spec_diff.Book(d / "h.xlsx").wb["Spec"])}
    assert cells() == {1: "error row", 2: "api row", 3: "theme grey", 4: "header", 5: "hidden", 6: "keep gone", 7: "heading"}, cells()
    sp = ET.fromstring(
        '<xdr:sp xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><xdr:txBody><a:p>'
        '<a:r><a:t>note </a:t></a:r>'
        '<a:r><a:rPr><a:solidFill><a:schemeClr val="bg1"/></a:solidFill></a:rPr><a:t>old text</a:t></a:r>'
        '<a:r><a:rPr><a:solidFill><a:schemeClr val="bg1"><a:lumMod val="65000"/></a:schemeClr></a:solidFill></a:rPr>'
        '<a:t> grey</a:t></a:r></a:p></xdr:txBody></xdr:sp>')
    assert spec_diff.shape_text(sp) == "note old text grey"
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            spec_diff.main_args([str(d / "h.xlsx"), "--hints", "grey-fill,white-text"])  # no old version: marked text listed
        got = cells()
        assert got[1] == "error row [fill grey D9D9D9]" and got[2] == "api row [fill grey C0C0C0]", got
        assert got[3] == "theme grey [fill grey D9D9D9]" and got[4] == "header", got
        assert got[5] == "<white>hidden</white>" and got[6] == "keep <white>gone</white>", got
        assert got[7] == "heading", got  # white on a dark fill is visible
        assert spec_diff.shape_text(sp) == "note <white>old text</white> grey"  # darkened bg1 is grey, not white
        button = ET.fromstring(ET.tostring(sp).decode().replace(
            "<xdr:txBody>", '<xdr:spPr><a:solidFill><a:srgbClr val="4472C4"/></a:solidFill></xdr:spPr><xdr:txBody>'))
        assert spec_diff.shape_text(button) == "note old text grey"  # white label on a filled shape is visible
        assert spec_diff.change_tag("a b", "a <white>b</white>") == "  [white text only]"
        assert "total: 5 items" in out.getvalue(), out.getvalue()
    finally:
        spec_diff.set_hints(None)
    print("ok")


if __name__ == "__main__":
    main()
