# /// script
# requires-python = ">=3.10"
# dependencies = ["openpyxl>=3.1"]
# ///
"""Read/write test case workbooks. The column layout is data (default = VFA team format in
templates/Testcase_template.xlsx); a project with another template passes --layout layout.json.

  uv run tc_xlsx.py write   <cases.json> <out.xlsx> [--template T] [--layout L] [--project P]
  uv run tc_xlsx.py results <results.json> <out.xlsx> --sheet S --round N [--date YYYY-MM-DD] [--layout L]
  uv run tc_xlsx.py read    <xlsx> --sheet S [--layout L]               -> cases JSON on stdout
  uv run tc_xlsx.py import  <team.xlsx> <working copy.xlsx> --sheet S --feature F --layout L [--rows 544-633] > cases.json
        existing hand-written test cases: copies the workbook (the original is never touched), gives every case row a
        stable id TC-<F>-NNNN in the layout's (hidden) id column — ids already there are kept on re-import — fills
        merged / blank large & medium items down, and prints cases.json. Results are then written to the working copy,
        and later imports read the working copy (that is where the ids live): importing the id-less original again
        over a working copy that has ids is refused unless --renumber starts a new sequence.
        Struck text is removed text: struck runs are dropped and fully struck rows left out (one that had an id becomes
        obsolete); a row whose Expected is entirely struck is imported obsolete. Hidden rows are imported and listed:
        a filter or a collapsed group hides rows the same way. A row deleted outright (not struck) keeps its id as an
        obsolete case so nothing disappears silently. stderr ends with one `import-notes {...}` JSON line.
        --rows limits it to one feature's rows of a sheet that holds several.
  uv run tc_xlsx.py relabel <template.xlsx> <out.xlsx> --lang en[,ja,vi,ko] [--layout L]   (header language variant)
  uv run tc_xlsx.py layout                                               -> print the default layout JSON
  uv run tc_xlsx.py coverage <cases.json> [--na coverage.md] [--trace trace.json] -> spec item × kind matrix; exit 1 on gaps
  uv run tc_xlsx.py lint     <cases.json> [--qa qa.json]  -> duplicate content, assumption without Q id, unknown Q id; exit 1

cases.json: {"sheet": "Testcase_Buy", "cases": [{"id": "TC-buy-0001", "large", "medium", "small", "pre", "data",
  "steps", "expected": ["...", "..."], "trace": "S-...; Q-003", "kind": "happy|edge|boundary|negative", "obsolete": false}]}
results.json: {"cases": [{"id": "TC-buy-0001", "status": "OK|NG|Flaky|Pending|Not test", "note": "..."}]}

Rows are matched by the stable TC id in the layout's id column: re-writing updates/appends, never renumbers.
"""
import argparse, copy, datetime, json, os, re, sys, tempfile
from pathlib import Path

import openpyxl
from openpyxl.comments import Comment
from openpyxl.cell.rich_text import CellRichText, TextBlock
from contracts import CASE_FIELDS, case_revision, validate_cases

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
    "no": {"ja": "No.", "en": "No.", "vi": "STT", "ko": "번호"},
    "large": {"ja": "大項目", "en": "Large item", "vi": "Hạng mục lớn", "ko": "대항목"},
    "medium": {"ja": "中項目", "en": "Medium item", "vi": "Hạng mục vừa", "ko": "중항목"},
    "small": {"ja": "小項目", "en": "Small item", "vi": "Hạng mục nhỏ", "ko": "소항목"},
    "pre": {"ja": "条件", "en": "Pre-condition", "vi": "Điều kiện", "ko": "사전 조건"},
    "data": {"ja": "データ", "en": "Data", "vi": "Dữ liệu", "ko": "데이터"},
    "steps": {"ja": "ステップ", "en": "Step", "vi": "Các bước", "ko": "절차"},
    "expected": {"ja": "期待される返却結果", "en": "Expected result", "vi": "Kết quả mong đợi", "ko": "기대 결과"},
    "date": {"ja": "確認日", "en": "Test date", "vi": "Ngày test", "ko": "테스트 일자"},
    "tester": {"ja": "確認者", "en": "Tester", "vi": "Người test", "ko": "테스터"},
    "result": {"ja": "比較結果", "en": "Test result", "vi": "Kết quả", "ko": "결과"},
    "note": {"ja": "備考", "en": "Note", "vi": "Ghi chú", "ko": "비고"},
}
AUTO = "Auto"
KINDS = ("happy", "edge", "boundary", "negative")
SPEC_ID = re.compile(r"\bS-\d+-\d+\b")
META_SHEET = "_dev2_meta"  # written by earlier builds only; read once, dropped on the next save
META_MARKER = "dev2-workflow artifact metadata v1"


def sidecar(path):
    """Revision metadata lives next to the workbook in the workspace, never inside a file a client receives."""
    path = Path(path)
    return path.with_name(path.name + ".dev2-meta.json")


def load_metadata(path, wb=None):
    """{(kind, sheet, id): value} from the sidecar; a workbook from an earlier build still carries a hidden sheet."""
    p = sidecar(path)
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("marker") != META_MARKER or not isinstance(data.get("entries"), list):
            raise ValueError(f"{p}: not a dev2-workflow metadata sidecar")
        return {(e["kind"], e["sheet"], e["id"]): e["value"] for e in data["entries"]}
    if wb is None and Path(path).exists():
        wb = openpyxl.load_workbook(path, read_only=True)
    return sheet_metadata(wb) if wb is not None else {}


def save_metadata(path, metadata):
    entries = [{"kind": k, "sheet": s, "id": i, "value": v} for (k, s, i), v in sorted(metadata.items())]
    p = sidecar(path)
    with tempfile.NamedTemporaryFile("w", dir=p.parent, suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump({"marker": META_MARKER, "entries": entries}, f, ensure_ascii=False, indent=1, default=str)
        tmp = Path(f.name)
    os.replace(tmp, p)


def sheet_metadata(wb):
    """Metadata of a workbook written by an earlier build (hidden sheet); migrated to the sidecar on the next save."""
    if META_SHEET not in wb.sheetnames or wb[META_SHEET]["A1"].value != META_MARKER:
        return {}  # absent, or a client sheet that happens to share the name: not ours
    ws = wb[META_SHEET]
    chunks = {}
    for kind, sheet, key, part, payload in ws.iter_rows(min_row=3, max_col=5, values_only=True):
        if kind is None:
            continue
        ident = (kind, sheet, key)
        pieces = chunks.setdefault(ident, {})
        if isinstance(part, float) and part.is_integer():
            part = int(part)  # some editors save integers as 0.0
        if not isinstance(part, int) or isinstance(part, bool) or part < 0 or part in pieces or not isinstance(payload, str):
            raise ValueError("invalid or duplicate artifact metadata chunk")
        pieces[part] = payload
    out = {}
    for ident, pieces in chunks.items():
        if sorted(pieces) != list(range(len(pieces))):
            raise ValueError("incomplete artifact metadata")
        out[ident] = json.loads("".join(pieces[i] for i in range(len(pieces))))
    return out


def save_workbook(wb, path):
    if META_SHEET in wb.sheetnames and wb[META_SHEET]["A1"].value == META_MARKER:
        del wb[META_SHEET]  # the sidecar holds it now
    path = Path(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".xlsx", delete=False) as f:
        tmp = Path(f.name)
    try:
        wb.save(tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def stale_comment(cell, stale):
    marker = "[dev2-workflow] STALE: result belongs to an earlier or unverified case revision."
    old = cell.comment
    text = old.text if old else ""
    text = "\n".join(line for line in text.splitlines() if not line.startswith("[dev2-workflow] STALE:"))
    if stale:
        text = (text + "\n" + marker).strip()
    cell.comment = Comment(text, old.author if old else "dev2-workflow") if text else None


def plain(value):
    """Rich text reads as its text; other values pass through."""
    return str(value) if isinstance(value, CellRichText) else value


def round_values(ws, r, L):
    return {str(n): {key: plain(ws[f"{col}{r}"].value) for key, col in zip(("date", "tester", "result", "note"), cols)}
            for n, cols in L["rounds"].items() if any(ws[f"{col}{r}"].value not in (None, "") for col in cols)}


def case_meta(metadata, key, c, existing_results):
    """Revision bookkeeping for one case row: results of an earlier revision become stale history."""
    previous = metadata.get(key)
    revision = case_revision(c)
    meta = copy.deepcopy(previous) if previous else {"history": [], "stale_rounds": [], "round_revisions": {}}
    changed = previous is not None and previous["revision"] != revision
    if changed or (existing_results and not previous):
        meta["history"].append({"revision": previous.get("revision") if previous else None,
                                "case": previous.get("case_snapshot") if previous else None,
                                "results": existing_results, "reason": "case_changed" if previous else "unverified_legacy"})
        meta["stale_rounds"] = sorted(set(meta.get("stale_rounds", [])) | set(existing_results))
    meta["revision_changed"] = bool(meta.get("revision_changed") or changed)
    meta.update(revision=revision, case_snapshot={k: c[k] for k in CASE_FIELDS if k in c})
    metadata[key] = meta
    return meta


def split_trace(text):
    """Trace cell -> (obsolete, kind, trace). The OBSOLETE prefix is a flag, never part of the trace."""
    text = str(text or "")
    obsolete = bool(re.match(r"OBSOLETE(?:;|\s|$)", text))
    text = re.sub(r"^(?:OBSOLETE(?:;|\s|$)\s*)+", "", text)
    m = re.match(r"\[(\w+)\] ?(.*)", text, re.S)
    return obsolete, (m[1] if m else None), (m[2] if m else text)


def free_row(ws, L, start):
    """First row at or after start whose case columns are empty: never overwrite a hand-written row."""
    r = start
    while any(ws[f"{col}{r}"].value not in (None, "") for col in (*L["cols"].values(), L["id_col"])):
        r += 1
    return r


def load_layout(path):
    layout = copy.deepcopy(DEFAULT_LAYOUT)
    if path:
        layout.update(json.loads(Path(path).read_text()))
    return layout


def id_rows(ws, L):
    first, col = L["first_row"], L["id_col"]
    rows = {}
    for r in range(first, ws.max_row + 1):
        value = plain(ws[f"{col}{r}"].value)
        if value:
            if value in rows:
                raise ValueError(f"duplicate case id in workbook: {value}")
            rows[value] = r
    return rows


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
    validate_cases(spec, require_expected=False)
    sheet = spec["sheet"][:31]
    wb = openpyxl.load_workbook(out if Path(out).exists() else template, rich_text=True)  # keep the team's struck runs
    metadata = load_metadata(out, wb)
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
    nxt = free_row(ws, L, max([first - 1, *rows.values()]) + 1)
    for c in spec["cases"]:
        r = rows.get(c["id"])
        meta = case_meta(metadata, ("case", sheet, c["id"]), c, round_values(ws, r, L) if r is not None else {})
        if r is None:
            r, nxt = nxt, free_row(ws, L, nxt + 1)
            if r != first:
                copy_row_style(ws, first, r)
            if L.get("no_col"):
                ws[f"{L['no_col']}{r}"] = f"=ROW()-{first - 1}"
            ws[f"{L['id_col']}{r}"] = c["id"]
            rows[c["id"]] = r
        for key, col in L["cols"].items():
            v = c.get(key, "")
            if isinstance(v, list):
                v = "\n".join(x if x.startswith("- ") else f"- {x}" for x in v)
            ws[f"{col}{r}"] = v
        if L.get("trace_col"):
            _, embedded, trace = split_trace(c.get("trace", ""))
            kind = c.get("kind") or embedded
            ws[f"{L['trace_col']}{r}"] = ("OBSOLETE; " if c.get("obsolete") else "") + (f"[{kind}] " if kind else "") + trace
        for rnd, cols in L["rounds"].items():
            stale_comment(ws[f"{cols[2]}{r}"], str(rnd) in meta["stale_rounds"])
    fix_summary(ws, L, max(nxt - 1, first))
    save_workbook(wb, out)
    save_metadata(out, metadata)
    print(f"{sheet}: {len(spec['cases'])} cases -> {Path(out).resolve()}")


def results(results_path, out, sheet, rnd, date, L):
    res = json.loads(Path(results_path).read_text())["cases"]
    validate_cases({"cases": res}, require_expected=False)
    wb = openpyxl.load_workbook(out, rich_text=True)  # keep the team's struck runs
    metadata = load_metadata(out, wb)
    ws = wb[sheet]
    rows = id_rows(ws, L)
    dcol, tcol, rcol, ncol = L["rounds"][str(rnd)]
    written, skipped, missing, rejected = 0, [], [], []
    for c in res:
        r = rows.get(c["id"])
        if r is None:
            missing.append(c["id"])
            continue
        tester, result = plain(ws[f"{tcol}{r}"].value), plain(ws[f"{rcol}{r}"].value)
        if (tester and tester != AUTO) or (result and not tester):
            skipped.append(c["id"])  # a human already filled this round: never overwrite
            continue
        key = ("case", sheet, c["id"])
        meta = metadata.get(key)
        supplied_revision = c.get("case_revision")
        if (supplied_revision and not meta) or (meta and (
                (supplied_revision and supplied_revision != meta["revision"]) or
                (not supplied_revision and (meta.get("revision_changed") or str(rnd) in meta.get("stale_rounds", []))))):
            rejected.append(c["id"])
            continue
        if meta and any(ws[f"{col}{r}"].value not in (None, "") for col in (dcol, tcol, rcol, ncol)):
            meta.setdefault("history", []).append({"revision": meta.get("round_revisions", {}).get(str(rnd)),
                "results": {str(rnd): round_values(ws, r, L).get(str(rnd), {})}, "reason": "result_replaced"})
        note = c.get("note", "")
        if c.get("origin") == "Manual":
            if not c.get("actor"):
                raise ValueError("Manual results require the human verifier identity")
            note = f"[Manual verification] {note}".strip()
        if c["status"] == "Flaky":
            note = f"[Flaky] {note}".strip()
        ws[f"{dcol}{r}"] = date
        ws[f"{tcol}{r}"] = c["actor"] if c.get("origin") == "Manual" else AUTO
        ws[f"{rcol}{r}"] = L["status_map"].get(c["status"], c["status"])
        ws[f"{ncol}{r}"] = note
        if meta:
            if supplied_revision == meta["revision"]:
                meta["stale_rounds"] = [n for n in meta.get("stale_rounds", []) if n != str(rnd)]
                stale_comment(ws[f"{rcol}{r}"], False)
            meta.setdefault("round_revisions", {})[str(rnd)] = supplied_revision
        written += 1
    save_workbook(wb, out)
    save_metadata(out, metadata)
    summary = {"written": written, "skipped_human": skipped, "missing_id": missing, "file": str(Path(out).resolve())}
    if rejected:
        summary["rejected_revision"] = rejected
    print(json.dumps(summary, ensure_ascii=False))


def read(path, sheet, L):
    wb = openpyxl.load_workbook(path, data_only=True)
    metadata = load_metadata(path, wb)
    ws = wb[sheet]
    id_rows(ws, L)
    out = []
    for r in range(L["first_row"], ws.max_row + 1):
        tc = ws[f"{L['id_col']}{r}"].value
        if not tc:
            continue
        c = {k: ws[f"{col}{r}"].value or "" for k, col in L["cols"].items()}
        c["expected"] = [x[2:] if x.startswith("- ") else x for x in str(c.get("expected", "")).split("\n") if x.strip()]
        c["id"] = tc
        c["obsolete"], kind, c["trace"] = split_trace(ws[f"{L['trace_col']}{r}"].value if L.get("trace_col") else "")
        if kind:
            c["kind"] = kind
        if ("case", sheet, tc) in metadata:
            c["artifact_metadata"] = metadata[("case", sheet, tc)]
        out.append(c)
    json.dump({"sheet": sheet, "cases": out}, sys.stdout, ensure_ascii=False, indent=1)


def expected_lines(text):
    """Expected cell text -> atomic lines; a bullet left alone after its struck line was dropped is not a line."""
    lines = [x.strip() for x in str(text or "").split("\n")]
    return [x[2:] if x.startswith("- ") else x for x in lines if x and x not in ("-", "・", "•")]


def live_text(cell):
    """Cell text with struck runs dropped (struck = removed by the sheet's authors), and whether it had text at all."""
    v = cell.value
    if v is None:
        return "", False
    whole = bool(cell.font and cell.font.strike)
    if isinstance(v, CellRichText):
        # a run with its own font decides its strike; a plain run inherits the cell font
        text = "".join(("" if i.font.strike else i.text) if isinstance(i, TextBlock) else ("" if whole else str(i)) for i in v)
        return text.replace("\r\n", "\n").strip(), bool(str(v).strip())
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    text = "" if whole else (v.isoformat(sep=" ") if isinstance(v, datetime.datetime) else str(v))
    return text.replace("\r\n", "\n").strip(), bool(str(v).strip())


def team_rows(ws, L, rows=None):
    """Case rows of a hand-written sheet (load it with rich_text=True, data_only=True). Merged cells and blank large /
    medium items are carried down; rows whose small item and expected are entirely struck are left out. Hidden rows stay
    (flagged `hidden`): Excel hides filtered-out and collapsed rows the same way, so hiding proves nothing.
    A row with only its small item or only its Expected struck is flagged `partly_struck` (a list of the struck keys).
    Returns (cases, struck): cases = [{"row", "no", "hidden", <layout keys>: text}], struck = [row, ...]."""
    carry = {}
    for m in ws.merged_cells.ranges:  # a merged label belongs to every cell of its range
        top = ws.cell(m.min_row, m.min_col)
        for r in range(m.min_row, m.max_row + 1):
            for c in range(m.min_col, m.max_col + 1):
                carry[(r, c)] = top
    lo, hi = rows or (L["first_row"], ws.max_row)
    if rows and (lo > hi or hi < L["first_row"] or lo > ws.max_row):
        raise ValueError(f"--rows {lo}-{hi} selects no case rows (sheet rows {L['first_row']}-{ws.max_row})")
    cases, struck, last = [], [], {}
    for r in range(L["first_row"], max(lo, L["first_row"])):  # a block's label may start above --rows
        for k in ("large", "medium"):
            cell = ws[f"{L['cols'][k]}{r}"]
            text, _ = live_text(carry.get((r, cell.column), cell))
            if text:
                last[k] = text
    for r in range(max(lo, L["first_row"]), min(hi, ws.max_row) + 1):
        c, had = {"row": r}, {}
        for k, col in L["cols"].items():
            cell = ws[f"{col}{r}"]
            c[k], had[k] = live_text(carry.get((r, cell.column), cell))
        for k in ("large", "medium"):  # blank = same as the row above
            if c.get(k):
                last[k] = c[k]
            elif k in last:
                c[k] = last[k]
        if not (had.get("small") or had.get("expected")):
            continue
        if not (c.get("small") or c.get("expected")):
            struck.append(r)
            continue
        c["partly_struck"] = [k for k in ("small", "expected") if had.get(k) and not c.get(k)]
        dim = ws.row_dimensions[r]
        c["hidden"] = bool(dim.hidden) or dim.height == 0
        no = ws[f"{L['no_col']}{r}"].value if L.get("no_col") else None
        c["no"] = int(no) if isinstance(no, (int, float)) and float(no).is_integer() else None
        cases.append(c)
    return cases, struck


def import_sheet(src, out, sheet, feature, L, rows=None, renumber=False):
    texts = openpyxl.load_workbook(src, rich_text=True, data_only=True)[sheet]  # what the sheet shows
    found, struck = team_rows(texts, L, rows)
    wb = openpyxl.load_workbook(src, rich_text=True)  # the working copy keeps formulas and formatting
    ws = wb[sheet]
    cols, idc = L["cols"], L["id_col"]
    mine = re.compile(rf"TC-{re.escape(feature)}-(\d{{4,}})$")
    def ids_in(sheet_, lo=L["first_row"], hi=None):
        return {str(plain(sheet_[f"{idc}{r}"].value)): r for r in range(lo, (hi or sheet_.max_row) + 1)
                if mine.match(str(plain(sheet_[f"{idc}{r}"].value) or ""))}
    src_ids = ids_in(ws)
    previous = {}
    if Path(out).exists() and Path(out).resolve() != Path(src).resolve():
        old_wb = openpyxl.load_workbook(out, rich_text=True)
        if sheet in old_wb.sheetnames:
            previous = ids_in(old_wb[sheet], *(rows or (L["first_row"], None)))
        if previous and not src_ids and not renumber:
            raise ValueError(f"{src} carries no {feature} ids while the working copy {out} does: import from the working copy "
                             f"(ids live there), or pass --renumber to start a new id sequence")
    n = max((int(mine.match(k)[1]) for k in {*src_ids, *previous}), default=0)  # --renumber never reuses a number the working copy had
    cases, notes = [], {"garbage_ids": [], "formula_cells": []}
    for f in found:
        r = f["row"]
        tc = plain(ws[f"{idc}{r}"].value)
        if tc not in (None, "") and not mine.match(str(tc)):
            if re.match(r"TC-.+-\d{4,}$", str(tc)):
                raise ValueError(f"row {r}: id {tc} belongs to another feature; check --rows")
            notes["garbage_ids"].append({"row": r, "value": str(tc)})
            tc = None
        if not tc:
            n += 1
            tc = ws[f"{idc}{r}"] = f"TC-{feature}-{n:04d}"
        for k, col in cols.items():  # a formula loses its cached value when openpyxl saves: keep the shown text
            if isinstance(ws[f"{col}{r}"].value, str) and ws[f"{col}{r}"].value.startswith("="):
                notes["formula_cells"].append({"row": r, "col": col, "formula": ws[f"{col}{r}"].value})
                ws[f"{col}{r}"] = f[k]
        c = {k: f[k] for k in cols}
        c["expected"] = expected_lines(c.get("expected"))
        c["id"] = str(tc)
        c["obsolete"], kind, c["trace"] = split_trace(ws[f"{L['trace_col']}{r}"].value if L.get("trace_col") else "")
        if kind:
            c["kind"] = kind
        if "expected" in f["partly_struck"]:  # the whole Expected was struck: the case is gone, even if the title stayed
            c["obsolete"] = True
        cases.append(c)
    # a row an earlier import gave an id and the team has since struck: obsolete, so its test is deleted
    for r in struck:
        tc = plain(ws[f"{idc}{r}"].value)
        if tc:
            cases.append({**{k: "" for k in cols}, "expected": [], "id": str(tc), "trace": "struck in the team sheet", "obsolete": True})
    # a row deleted outright keeps its id: cases never disappear silently
    deleted = sorted(set(previous) - {c["id"] for c in cases})
    for tc in deleted:
        cases.append({**{k: "" for k in cols}, "expected": [], "id": tc, "trace": "row deleted in the team sheet", "obsolete": True})
    for rng in list(ws.merged_cells.ranges):  # merged large/medium labels: the value lives in the top-left cell only
        if rng.min_row < L["first_row"]:
            continue  # header banners stay merged
        top = ws.cell(rng.min_row, rng.min_col).value
        ws.unmerge_cells(str(rng))
        for row in ws.iter_rows(min_row=rng.min_row, max_row=rng.max_row, min_col=rng.min_col, max_col=rng.max_col):
            for cell in row:
                cell.value = top
    for f in found:  # each case row shows its own large / medium item in the working copy
        for k in ("large", "medium"):
            if not ws[f"{cols[k]}{f['row']}"].value:
                ws[f"{cols[k]}{f['row']}"] = f[k]
    ws.column_dimensions[idc].hidden = True
    metadata = load_metadata(src, wb)  # results written later need the revision each row was imported with
    for c in cases:
        r = ids_in(ws).get(c["id"])
        case_meta(metadata, ("case", sheet, c["id"]), c, round_values(ws, r, L) if r is not None else {})
    save_workbook(wb, out)
    save_metadata(out, metadata)
    json.dump({"sheet": sheet, "cases": cases}, sys.stdout, ensure_ascii=False, indent=1)
    hidden = [f["row"] for f in found if f["hidden"]]
    partly = {str(f["row"]): f["partly_struck"] for f in found if f["partly_struck"]}
    print(f"\nimported {len(found)} cases -> {Path(out).resolve()} (ids in hidden column {idc}); "
          f"left out: {len(struck)} struck rows", file=sys.stderr)
    if hidden:
        print(f"imported {len(hidden)} hidden rows {hidden[:20]}{' …' if len(hidden) > 20 else ''}: a filter or collapsed "
              "group may hide them — ask the dev which are live; a removed case is struck through", file=sys.stderr)
    if partly:
        print(f"partly struck rows {partly}: a struck Expected makes the case obsolete; a struck title alone keeps it — confirm with the dev", file=sys.stderr)
    if deleted:
        print(f"ids whose rows were deleted (not struck), now obsolete: {deleted}", file=sys.stderr)
    for note in notes["garbage_ids"]:
        print(f"row {note['row']}: ignored non-id value {note['value']!r} in the id column; assigned a new id", file=sys.stderr)
    for note in notes["formula_cells"]:
        print(f"row {note['row']}: formula {note['formula']} in {note['col']} replaced by its shown value in the working copy", file=sys.stderr)
    print("import-notes " + json.dumps({"hidden_rows": hidden, "struck_rows": struck, "partly_struck": partly, "deleted_ids": deleted,
                                        **notes}, ensure_ascii=False), file=sys.stderr)


def coverage(cases_path, na_path=None, trace_path=None):
    """Every spec item needs >=1 case of each kind, or an "n/a — reason" line in coverage.md:
    `- S-04-15 negative: n/a — online feature, not this batch`  (kind `all` covers every kind).
    An item with boundary cases needs >= 3 of them (below / at / above); else `- S-04-15 trio: n/a — reason`."""
    data = json.loads(Path(cases_path).read_text())
    validate_cases(data, require_expected=False)
    cases = [c for c in data["cases"] if not c.get("obsolete")]
    if trace_path and not Path(trace_path).is_file():
        raise ValueError(f"trace file does not exist: {trace_path}")
    na = {}
    if na_path and Path(na_path).exists():
        for m in re.finditer(r"^\s*-\s*(S-\d+-\d+)\s+(\w+)\s*:\s*n/a\s*[—-]+\s*(.+)$", Path(na_path).read_text(), re.M):
            na[(m[1], m[2])] = m[3].strip()
    no_kind = [c["id"] for c in cases if c.get("kind") not in KINDS]
    no_trace = [c["id"] for c in cases if not SPEC_ID.search(c.get("trace", ""))]
    traced = {i["id"] for i in json.loads(Path(trace_path).read_text())["items"]} if trace_path and Path(trace_path).exists() else set()
    items = sorted({s for c in cases for s in SPEC_ID.findall(c.get("trace", ""))} | {i for i, _ in na} | traced)
    unknown_trace = sorted({s for c in cases for s in SPEC_ID.findall(c.get("trace", ""))} - traced) if trace_path else []
    grid = {i: {k: 0 for k in KINDS} for i in items}
    for c in cases:
        for s in set(SPEC_ID.findall(c.get("trace", ""))):
            if c.get("kind") in KINDS:
                grid[s][c["kind"]] += 1
    gaps = [(i, k) for i in items for k in KINDS if not grid[i][k] and (i, k) not in na and (i, "all") not in na]
    # a limit needs its trio together (an "at limit" case alone passes even with no limit implemented)
    gaps += [(i, f"boundary trio ({grid[i]['boundary']}/3 per limit)") for i in items
             if 0 < grid[i]["boundary"] < 3 and (i, "trio") not in na and (i, "all") not in na]
    print(f"{'spec item':<10} " + " ".join(f"{k:>8}" for k in KINDS))
    for i in items:
        cells = [("n/a" if (i, k) in na or (i, "all") in na else "-") if not grid[i][k] else str(grid[i][k]) for k in KINDS]
        print(f"{i:<10} " + " ".join(f"{x:>8}" for x in cells))
    if no_kind:
        print(f"\ncases without a valid kind ({len(no_kind)}): {', '.join(no_kind)}")
    if no_trace:
        print(f"\ncases without a spec trace: {', '.join(no_trace)}")
    if unknown_trace:
        print(f"\nunknown spec trace ids: {', '.join(unknown_trace)}")
    if gaps:
        print("\ngaps (add cases, or justify in coverage.md as '- <item> <kind>: n/a — reason'):")
        for i, k in gaps:
            print(f"  {i} {k}")
    print(f"\ncoverage: {len(items)} spec items, {len(cases)} cases, {len(gaps)} gaps, {len(no_kind)} unlabelled")
    return 1 if gaps or no_kind or no_trace or unknown_trace or not items else 0


FEATURE_Q = re.compile(r"(?<!plan:)\bQ-\d+\b")


def lint(cases_path, qa_path=None):
    """Mechanical case checks the auditor no longer spends judgment on: same content under two ids, an assumption
    case citing no feature question, a feature question id that is not in qa.json. Exit 1 on any finding."""
    data = json.loads(Path(cases_path).read_text())
    validate_cases(data, require_expected=False)
    cases = [c for c in data["cases"] if not c.get("obsolete")]
    norm = lambda v: re.sub(r"\s+", " ", "\n".join(v) if isinstance(v, list) else str(v or "")).strip().lower()
    groups = {}
    for c in cases:
        groups.setdefault(tuple(norm(c.get(k)) for k in ("pre", "data", "steps", "expected")), []).append(c["id"])
    findings = [f"duplicate content: {', '.join(ids)}" for ids in groups.values() if len(ids) > 1]
    findings += [f"assumption without a feature question in trace: {c['id']}" for c in cases
                 if c.get("assumption") and not FEATURE_Q.search(c.get("trace", ""))]
    if qa_path:
        known = {q.get("no") for q in json.loads(Path(qa_path).read_text()).get("questions", [])}
        findings += [f"unknown question {q} in trace: {c['id']}" for c in cases
                     for q in dict.fromkeys(FEATURE_Q.findall(c.get("trace", ""))) if q not in known]
    for f in findings:
        print(f)
    print(f"lint: {len(cases)} cases, {len(findings)} findings")
    return 1 if findings else 0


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
    im = sub.add_parser("import"); im.add_argument("src"); im.add_argument("out"); im.add_argument("--sheet", required=True)
    im.add_argument("--feature", required=True); im.add_argument("--rows", help="FIRST-LAST: one feature's rows")
    im.add_argument("--renumber", action="store_true", help="import the id-less original again and start a new id sequence")
    rl = sub.add_parser("relabel"); rl.add_argument("template"); rl.add_argument("out"); rl.add_argument("--lang", required=True)
    sub.add_parser("layout")
    cv = sub.add_parser("coverage"); cv.add_argument("cases"); cv.add_argument("--na"); cv.add_argument("--trace")
    ln = sub.add_parser("lint"); ln.add_argument("cases"); ln.add_argument("--qa")
    for sp in (w, r, rd, rl, im):
        sp.add_argument("--layout")
    a = p.parse_args(argv)
    if a.cmd == "layout":
        return print(json.dumps(DEFAULT_LAYOUT, indent=1))
    if a.cmd == "coverage":
        sys.exit(coverage(a.cases, a.na, a.trace))
    if a.cmd == "lint":
        sys.exit(lint(a.cases, a.qa))
    L = load_layout(a.layout)
    if a.cmd == "write":
        write(a.cases, a.out, a.template, L, a.project)
    elif a.cmd == "results":
        if a.round not in L["rounds"]:
            sys.exit(f"round must be one of {list(L['rounds'])}")
        results(a.results, a.out, a.sheet, a.round, datetime.date.fromisoformat(a.date), L)
    elif a.cmd == "read":
        read(a.path, a.sheet, L)
    elif a.cmd == "import":
        m = re.fullmatch(r"(\d+)-(\d+)", a.rows or "")
        if a.rows and not m:
            sys.exit(f"--rows wants FIRST-LAST, got {a.rows!r}")
        import_sheet(a.src, a.out, a.sheet, a.feature, L, (int(m[1]), int(m[2])) if m else None, a.renumber)
    else:
        relabel(a.template, a.out, a.lang.split(","), L)


if __name__ == "__main__":
    main()
