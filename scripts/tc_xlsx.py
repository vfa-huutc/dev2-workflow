# /// script
# requires-python = ">=3.10"
# dependencies = ["openpyxl>=3.1"]
# ///
"""Read/write test case workbooks. The column layout is data (default = VFA team format in
templates/Testcase_template.xlsx); a project with another template passes --layout layout.json.

  uv run tc_xlsx.py write   <cases.json> <out.xlsx> [--template T] [--layout L] [--project P]
  uv run tc_xlsx.py results <results.json> <out.xlsx> --sheet S --round N [--date YYYY-MM-DD] [--layout L]
  uv run tc_xlsx.py read    <xlsx> --sheet S [--layout L]               -> cases JSON on stdout
  uv run tc_xlsx.py relabel <template.xlsx> <out.xlsx> --lang en[,ja,vi] [--layout L]   (header language variant)
  uv run tc_xlsx.py layout                                               -> print the default layout JSON

cases.json: {"sheet": "Testcase_Buy", "cases": [{"id": "TC-buy-0001", "large", "medium", "small", "pre", "data",
  "steps", "expected": ["...", "..."], "trace": "S-...; Q-003", "obsolete": false}]}
results.json: {"cases": [{"id": "TC-buy-0001", "status": "OK|NG|Flaky|Pending|Not test", "note": "..."}]}

Rows are matched by the stable TC id in the layout's id column: re-writing updates/appends, never renumbers.
"""
import argparse, copy, datetime, json, re, sys
from pathlib import Path

import openpyxl

TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "Testcase_template.xlsx"
DEFAULT_LAYOUT = {
    "template_sheet": "_TEMPLATE",
    "header_row": 3,
    "first_row": 4,
    "no_col": "A",  # gets =ROW()-n so No. follows the row
    "cols": {"large": "B", "medium": "C", "small": "D", "pre": "E", "data": "F", "steps": "G", "expected": "H"},
    "id_col": "Y",
    "trace_col": "AF",
    # result blocks per round: [date, tester, result, note]
    "rounds": {"1": ["I", "J", "K", "L"], "2": ["M", "N", "O", "P"], "3": ["Q", "R", "S", "T"]},
    # values the sheet's validation/formulas understand; Flaky is reported as NG with a note
    "status_map": {"OK": "OK", "NG": "NG", "Flaky": "NG", "Pending": "Pending", "Not test": "Not test"},
    "cover": {"sheet": "Cover", "project": "H1", "title": "L14", "date": "BM1"},
}
LABELS = {  # header labels for relabel; a multi-language header joins them with a newline
    "no": {"ja": "No.", "en": "No.", "vi": "STT"},
    "large": {"ja": "大項目", "en": "Large item", "vi": "Hạng mục lớn"},
    "medium": {"ja": "中項目", "en": "Medium item", "vi": "Hạng mục vừa"},
    "small": {"ja": "小項目", "en": "Small item", "vi": "Hạng mục nhỏ"},
    "pre": {"ja": "条件", "en": "Pre-condition", "vi": "Điều kiện"},
    "data": {"ja": "データ", "en": "Data", "vi": "Dữ liệu"},
    "steps": {"ja": "ステップ", "en": "Step", "vi": "Các bước"},
    "expected": {"ja": "期待される返却結果", "en": "Expected result", "vi": "Kết quả mong đợi"},
    "date": {"ja": "確認日", "en": "Test date", "vi": "Ngày test"},
    "tester": {"ja": "確認者", "en": "Tester", "vi": "Người test"},
    "result": {"ja": "比較結果", "en": "Test result", "vi": "Kết quả"},
    "note": {"ja": "備考", "en": "Note", "vi": "Ghi chú"},
}
AUTO = "Auto"


def load_layout(path):
    layout = copy.deepcopy(DEFAULT_LAYOUT)
    if path:
        layout.update(json.loads(Path(path).read_text()))
    return layout


def id_rows(ws, L):
    first, col = L["first_row"], L["id_col"]
    return {ws[f"{col}{r}"].value: r for r in range(first, ws.max_row + 1) if ws[f"{col}{r}"].value}


def copy_row_style(ws, src, dst):
    for col in range(1, ws.max_column + 1):
        s, d = ws.cell(src, col), ws.cell(dst, col)
        if s.has_style:
            d._style = copy.copy(s._style)


def fix_summary(ws, L, last):
    """Stretch summary formulas above the data ($K$4:$K$547 -> $K$4:$K$<last>)."""
    first = L["first_row"]
    pat = re.compile(rf"\$([A-Z]+)\${first}:\$\1\$\d+")
    for row in ws.iter_rows(max_row=first - 1):
        for c in row:
            if isinstance(c.value, str) and c.value.startswith("="):
                c.value = pat.sub(lambda m: f"${m[1]}${first}:${m[1]}${last}", c.value)


def write(cases_path, out, template, L, project):
    spec = json.loads(Path(cases_path).read_text())
    sheet = spec["sheet"][:31]
    wb = openpyxl.load_workbook(out if Path(out).exists() else template)
    cov = L.get("cover")
    if project and cov and cov["sheet"] in wb.sheetnames:
        ws = wb[cov["sheet"]]
        if ws[cov["project"]].value in (None, "", "{{PROJECT}}"):
            ws[cov["project"]] = project
            ws[cov["title"]] = f"[{project}] TEST CASE"
            ws[cov["date"]] = datetime.date.today()
    if sheet in wb.sheetnames:
        ws = wb[sheet]
    else:
        ws = wb.copy_worksheet(wb[L["template_sheet"]])
        ws.title = sheet
        ws.sheet_view.tabSelected = False
    first = L["first_row"]
    rows = id_rows(ws, L)
    nxt = max([first - 1, *rows.values()]) + 1
    for c in spec["cases"]:
        r = rows.get(c["id"])
        if r is None:
            r, nxt = nxt, nxt + 1
            if r != first:
                copy_row_style(ws, first, r)
            if L.get("no_col"):
                ws[f"{L['no_col']}{r}"] = f"=ROW()-{first - 1}"
            ws[f"{L['id_col']}{r}"] = c["id"]
        for key, col in L["cols"].items():
            v = c.get(key, "")
            if isinstance(v, list):
                v = "\n".join(x if x.startswith("- ") else f"- {x}" for x in v)
            ws[f"{col}{r}"] = v
        if L.get("trace_col"):
            ws[f"{L['trace_col']}{r}"] = ("OBSOLETE; " if c.get("obsolete") else "") + c.get("trace", "")
    fix_summary(ws, L, max(nxt - 1, first))
    wb.save(out)
    print(f"{sheet}: {len(spec['cases'])} cases -> {Path(out).resolve()}")


def results(results_path, out, sheet, rnd, date, L):
    res = json.loads(Path(results_path).read_text())["cases"]
    wb = openpyxl.load_workbook(out)
    ws = wb[sheet]
    rows = id_rows(ws, L)
    dcol, tcol, rcol, ncol = L["rounds"][str(rnd)]
    written, skipped, missing = 0, [], []
    for c in res:
        r = rows.get(c["id"])
        if r is None:
            missing.append(c["id"])
            continue
        tester, result = ws[f"{tcol}{r}"].value, ws[f"{rcol}{r}"].value
        if (tester and tester != AUTO) or (result and not tester):
            skipped.append(c["id"])  # a human already filled this round: never overwrite
            continue
        note = c.get("note", "")
        if c["status"] == "Flaky":
            note = f"[Flaky] {note}".strip()
        ws[f"{dcol}{r}"] = date
        ws[f"{tcol}{r}"] = AUTO
        ws[f"{rcol}{r}"] = L["status_map"].get(c["status"], c["status"])
        ws[f"{ncol}{r}"] = note
        written += 1
    wb.save(out)
    print(json.dumps({"written": written, "skipped_human": skipped, "missing_id": missing, "file": str(Path(out).resolve())}, ensure_ascii=False))


def read(path, sheet, L):
    ws = openpyxl.load_workbook(path, data_only=True)[sheet]
    out = []
    for r in range(L["first_row"], ws.max_row + 1):
        tc = ws[f"{L['id_col']}{r}"].value
        if not tc:
            continue
        c = {k: ws[f"{col}{r}"].value or "" for k, col in L["cols"].items()}
        c["expected"] = [x[2:] if x.startswith("- ") else x for x in str(c.get("expected", "")).split("\n") if x.strip()]
        c["id"] = tc
        c["trace"] = (ws[f"{L['trace_col']}{r}"].value or "") if L.get("trace_col") else ""
        c["obsolete"] = c["trace"].startswith("OBSOLETE")
        out.append(c)
    json.dump({"sheet": sheet, "cases": out}, sys.stdout, ensure_ascii=False, indent=1)


def relabel(template, out, langs, L):
    """Rewrite header labels of the template sheet in the given language(s)."""
    wb = openpyxl.load_workbook(template)
    ws = wb[L["template_sheet"]]
    h = L["header_row"]
    label = lambda key: "\n".join(LABELS[key][x] for x in langs)
    targets = {**L["cols"], **({"no": L["no_col"]} if L.get("no_col") else {})}
    for key, col in targets.items():
        ws[f"{col}{h}"] = label(key)
    for cols in L["rounds"].values():
        for key, col in zip(("date", "tester", "result", "note"), cols):
            ws[f"{col}{h}"] = label(key)
    wb.save(out)
    print(f"relabelled {L['template_sheet']} ({','.join(langs)}) -> {Path(out).resolve()}")


def main(argv=None):
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write"); w.add_argument("cases"); w.add_argument("out")
    w.add_argument("--template", default=str(TEMPLATE)); w.add_argument("--project")
    r = sub.add_parser("results"); r.add_argument("results"); r.add_argument("out")
    r.add_argument("--sheet", required=True); r.add_argument("--round", required=True)
    r.add_argument("--date", default=datetime.date.today().isoformat())
    rd = sub.add_parser("read"); rd.add_argument("path"); rd.add_argument("--sheet", required=True)
    rl = sub.add_parser("relabel"); rl.add_argument("template"); rl.add_argument("out"); rl.add_argument("--lang", required=True)
    sub.add_parser("layout")
    for sp in (w, r, rd, rl):
        sp.add_argument("--layout")
    a = p.parse_args(argv)
    if a.cmd == "layout":
        return print(json.dumps(DEFAULT_LAYOUT, indent=1))
    L = load_layout(a.layout)
    if a.cmd == "write":
        write(a.cases, a.out, a.template, L, a.project)
    elif a.cmd == "results":
        if a.round not in L["rounds"]:
            sys.exit(f"round must be one of {list(L['rounds'])}")
        results(a.results, a.out, a.sheet, a.round, datetime.date.fromisoformat(a.date), L)
    elif a.cmd == "read":
        read(a.path, a.sheet, L)
    else:
        relabel(a.template, a.out, a.lang.split(","), L)


if __name__ == "__main__":
    main()
