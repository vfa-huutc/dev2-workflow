"""Run: uv run --with openpyxl python tests/test_spec_xlsx.py"""
import contextlib, io, json, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import openpyxl
from openpyxl.chart import BarChart, Reference
import spec_xlsx


def main():
    d = Path(tempfile.mkdtemp())
    wb = openpyxl.Workbook()
    ws = wb.active; ws.title = "Batch A_v1.5"
    ws["A1"] = "WB4FILE_TRANS_REQUEST"; ws["B3"] = 5.0
    from openpyxl.styles import Font
    from openpyxl.comments import Comment
    ws["C4"] = "removed rule"; ws["C4"].font = Font(strike=True)
    ws["C5"] = "kept"; ws["C5"].comment = Comment("ask client", "QA")
    chart = BarChart(); chart.add_data(Reference(ws, min_col=2, min_row=3, max_row=3)); ws.add_chart(chart, "D5")
    old = wb.create_sheet("Batch A_v1.4"); old.sheet_state = "hidden"; old["A1"] = "x"
    wb.save(d / "spec.xlsx")

    with contextlib.redirect_stdout(io.StringIO()):
        spec_xlsx.main(d / "spec.xlsx", d / "out")
    idx = json.loads((d / "out" / "index.json").read_text())["sheets"]
    a, b = idx
    assert a["name"] == "Batch A_v1.5" and a["cells"] == 4 and a["state"] == "visible" and a["struck"] == 1
    assert [v["kind"] for v in a["visuals"]] == ["chart"] and a["visuals"][0]["from"] == "D5", a["visuals"]
    assert b["state"] == "hidden" and b["visuals"] == []
    assert (d / "out" / a["file"]).read_text() == "\n".join([
        'row 1: A="WB4FILE_TRANS_REQUEST"', 'row 3: B="5"', 'row 4: C="~~removed rule~~"',
        'row 5: C="kept [comment: ask client]"', "  chart at D5: (no text — needs a screenshot)"]), (d / "out" / a["file"]).read_text()
    print("ok")


if __name__ == "__main__":
    main()
