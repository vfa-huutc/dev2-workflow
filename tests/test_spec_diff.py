"""Run: uv run --with openpyxl python tests/test_spec_diff.py"""
import contextlib, io, json, re, sys, tempfile, zipfile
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

    # formulas: a changed rule behind an unchanged cached value diffs, and the dump shows the rule. The cache is
    # injected into the sheet XML the way Excel writes it (openpyxl itself leaves <v></v>, the UNCALCULATED case).
    def cached(src, dst, values):
        with zipfile.ZipFile(src) as z:
            parts = {n: z.read(n) for n in z.namelist()}
        xml = parts["xl/worksheets/sheet1.xml"].decode()
        for ref, (t, v) in values.items():
            xml = re.sub(rf'<c r="{ref}"([^>]*)>(<f[^>]*>[^<]*</f>)(?:<v></v>|<v\s*/>)</c>',
                         lambda m: f'<c r="{ref}"{m[1]}{f" t={json.dumps(t)}" if t else ""}>{m[2]}<v>{v}</v></c>', xml)
        parts["xl/worksheets/sheet1.xml"] = xml.encode()
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
            for n, b in parts.items():
                z.writestr(n, b)
    for i, f in enumerate(["=A1*2", "=A1*3"], 1):
        wb4 = openpyxl.Workbook(); ws = wb4.active; ws.title = "S"; ws["A1"] = 5; ws["B1"] = f; ws["C1"] = '=IF(A1>1,"big","small")'
        wb4.save(d / f"f{i}-raw.xlsx"); cached(d / f"f{i}-raw.xlsx", d / f"f{i}.xlsx", {"B1": (None, "10"), "C1": ("str", "big")})
    read = lambda p, s="S": {r.where: r.cells for r in spec_diff.sheet_rows(spec_diff.Book(p).wb[s])}
    assert read(d / "f1.xlsx")[1] == {1: "5", 2: "10 [formula: =A1*2]", 3: 'big [formula: =IF(A1>1,"big","small")]'}, read(d / "f1.xlsx")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        spec_diff.diff_workbooks(d / "f1.xlsx", d / "f2.xlsx")
    assert '  B1: "10 [formula: =A1*2]" -> "10 [formula: =A1*3]"' in out.getvalue() and "total: 1 changed" in out.getvalue(), out.getvalue()

    # strikethrough direction: taken off = reinstated, another part struck = moved; only more struck text = deleted
    tag = spec_diff.change_tag
    assert tag("~~a~~ b", "a b") == "  [strikethrough removed]" and tag("~~a~~ b", "a ~~b~~") == "  [strikethrough moved]"
    assert tag("a b", "~~a~~ b") == "  [strikethrough only]" and tag("~~a~~ b", "~~a b~~") == "  [strikethrough only]"
    assert tag("~~a~~ b c", "~~a~~ b <white>c</white>") == "  [white text only]" and tag("x", "x") == ""
    wb5 = openpyxl.Workbook(); o = wb5.active; o.title = "Old"; n = wb5.create_sheet("New")
    o["A1"] = "rule"; o["A1"].font = Font(strike=True); n["A1"] = "rule"
    wb5.save(d / "back.xlsx")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        spec_diff.main_args(["--sheets", "Old", "New", str(d / "back.xlsx")])
    assert '  A1: "~~rule~~" -> "rule"  [strikethrough removed]' in out.getvalue(), out.getvalue()

    # alignment: 60 edited rows + one inserted row stay content-aligned; a unique first cell (No.) pairs rows before
    # the fuzzy pass; the position fallback (block beyond PAIR_LIMIT) says so in the output
    wb6 = openpyxl.Workbook(); o = wb6.active; o.title = "Old"; n = wb6.create_sheet("New"); on = wb6.create_sheet("OldNo"); nn = wb6.create_sheet("NewNo")
    for r in range(1, 61):
        o[f"A{r}"] = f"rule {r} text v1"; on[f"A{r}"] = r; on[f"B{r}"] = f"rule {r} text v1"
    for r in range(1, 62):
        src = r if r < 31 else r - 1
        n[f"A{r}"] = "inserted rule" if r == 31 else f"rule {src} text v2"
        nn[f"A{r}"] = "new" if r == 31 else src; nn[f"B{r}"] = n[f"A{r}"].value
    wb6.save(d / "big.xlsx")
    def diff_big(sheets):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            spec_diff.main_args(["--sheets", *sheets, str(d / "big.xlsx")])
        return out.getvalue()
    text = diff_big(["Old", "New"])
    assert "total: 61 changed lines" in text and "+ row 31 added" in text and "paired by position" not in text, text
    spec_diff.PAIR_LIMIT = 4
    try:
        text = diff_big(["Old", "New"])
        assert "  ! 60 old x 61 new items paired by position" in text and "total: 62 changed lines" in text, text
        assert '  A58: "rule 58 text v1" -> "rule 57 text v2"' in text, text  # the shift the warning is about
        text = diff_big(["OldNo", "NewNo"])  # the No. column pairs rows without any fuzzy comparison
        assert "total: 61 changed lines" in text and "+ row 31 added" in text and "paired by position" not in text, text
    finally:
        spec_diff.PAIR_LIMIT = 250_000

    # number formats, dropdown lists and hyperlinks are part of the cell text, so they show in dumps and diff
    from openpyxl.worksheet.datavalidation import DataValidation
    wb7 = openpyxl.Workbook(); o = wb7.active; o.title = "Old"; n = wb7.create_sheet("New")
    for ws, choices, fmt in ((o, '"Yes,No"', "000"), (n, '"Yes,No,Maybe"', "0000")):
        dv = DataValidation(type="list", formula1=choices); ws.add_data_validation(dv); dv.add("A1:A2"); ws["A1"] = "Yes"
        ws["B1"] = 7; ws["B1"].number_format = fmt
    o["C1"] = "site"; o["C1"].hyperlink = "https://example.com/v1"; n["C1"] = "site"; n["C1"].hyperlink = "https://example.com/v2"
    dv = DataValidation(type="list", formula1="$Z$1:$Z$2"); o.add_data_validation(dv); dv.add("D1"); o["D1"] = "p"; o["Z1"] = "p"; o["Z2"] = "q"
    o["E1"] = 0.1; o["E1"].number_format = "0%"; o["F1"] = 1234; o["F1"].number_format = '#,##0"円"'; o["G1"] = 1234.5; o["G1"].number_format = "[$¥-411]#,##0"
    o["H1"] = "secret"; o["H1"].number_format = ";;;"; o["I1"] = 1.5; o["I1"].number_format = "General"; o["J1"] = 1e20
    o["A4"] = "title"; o.merge_cells("A4:C4")
    wb7.save(d / "fmt.xlsx")
    got = read(d / "fmt.xlsx", "Old")
    assert got[1] == {1: "Yes [list: Yes,No]", 2: "007", 3: "site [link: https://example.com/v1]", 4: "p [list: p,q]", 5: "10%",
                      6: "1,234円", 7: "¥1,235", 8: "secret [hidden format]", 9: "1.5", 10: "1e+20", 26: "p"}, got
    assert got[4] == {1: "title (merged A4:C4)"}, got  # a horizontal merge is part of the signature too
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        spec_diff.main_args(["--sheets", "Old", "New", str(d / "fmt.xlsx")])
    text = out.getvalue()
    for line in ('  A1: "Yes [list: Yes,No]" -> "Yes [list: Yes,No,Maybe]"', '  B1: "007" -> "0007"',
                 '  C1: "site [link: https://example.com/v1]" -> "site [link: https://example.com/v2]"'):
        assert line in text, text
    fn = spec_diff.fmt_number
    assert (fn(1.5, "0.##"), fn(2.5, "0"), fn(-1234, "#,##0_);[Red](#,##0)"), fn(3, "yyyy/mm/dd"), fn(3, "0.00E+00")) == ("1.5", "3", "-1,234", None, None)

    # chart sheets never crash a listing, diff or dump: they are reported as needing a screenshot; a sheet whose
    # visibility changed is a sheet-level line; indexed red counts as red; grey-fill hint: pattern fills yes, F2F2F2 no
    from openpyxl.chart import BarChart, Reference
    for i, state in enumerate(("hidden", "visible"), 1):
        wb8 = openpyxl.Workbook(); ws = wb8.active; ws.title = "S"; ws.sheet_state = state; ws["A1"] = 1; ws["A2"] = 2
        ws["B1"] = "idx red"; ws["B1"].font = Font(color=Color(indexed=10))
        ws["B2"] = "zebra"; ws["B2"].fill = PatternFill("solid", fgColor="FFF2F2F2"); ws["B3"] = "pattern"; ws["B3"].fill = PatternFill("lightGray")
        cs = wb8.create_chartsheet("Chart1"); chart = BarChart(); chart.add_data(Reference(ws, min_col=1, min_row=1, max_row=2)); cs.add_chart(chart)
        wb8.save(d / f"chart{i}.xlsx")
    chart_note = "sheet Chart1: chart sheet — needs screenshot"
    for argv in (["--dump", str(d / "chart1.xlsx")], [str(d / "chart1.xlsx")], [str(d / "chart1.xlsx"), "--tag", "v1"],
                 [str(d / "chart1.xlsx"), "--sheets", "S", "Chart1"]):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            spec_diff.main_args(argv)
        assert chart_note in out.getvalue(), (argv, out.getvalue())
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        spec_diff.main_args([str(d / "chart1.xlsx"), str(d / "chart2.xlsx"), "--json", str(d / "chart.json")])
    assert "sheet S: hidden -> visible\n" in out.getvalue() and chart_note in out.getvalue() and "total: 2 changed lines" in out.getvalue(), out.getvalue()
    assert [r["kind"] for r in json.loads((d / "chart.json").read_text())] == ["sheet visibility", "chart sheet"]
    assert read(d / "chart1.xlsx")[1][2] == "idx red [red]" and read(d / "chart1.xlsx")[2][2] == "zebra"
    spec_diff.set_hints("grey-fill")
    try:
        got = read(d / "chart1.xlsx")
        assert got[2][2] == "zebra" and got[3][2] == "pattern [fill grey lightGray]", got
    finally:
        spec_diff.set_hints(None)
    assert spec_diff.base_name("【旧】Batch_v1.4") == "Batch" and spec_diff.base_name("Batch_v2") == "Batch"
    (d / "ole.xlsx").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600))  # an OLE (encrypted / .xls) container
    try:
        spec_diff.Book(d / "ole.xlsx")
        raise AssertionError("OLE file accepted")
    except SystemExit as e:
        assert "not a readable .xlsx package" in str(e), e
    print("ok")


if __name__ == "__main__":
    main()
