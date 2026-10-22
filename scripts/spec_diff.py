# /// script
# requires-python = ">=3.10"
# dependencies = ["openpyxl>=3.1"]
# ///
"""Diff two spec workbooks (old -> new), two sheets of one workbook, or list struck text in a single workbook.
Core diff engine by Long (spec-to-pr); dev2-workflow adds --sheets, --json and --trace.

Usage:
  uv run spec_diff.py OLD.xlsx NEW.xlsx [--pictures] [--json out.json] [--trace trace.json]
  uv run spec_diff.py BOOK.xlsx --sheets "<old sheet>" "<new sheet>" [--json …] [--trace …]   # versions side by side
  uv run spec_diff.py OLD.xlsx NEW.xlsx --sheets "<old sheet>" "<new sheet>"                  # one sheet pair across books
  uv run spec_diff.py NEW.xlsx          # no old version: list struck (removed) text only
  uv run spec_diff.py NEW.xlsx --tag v1.5 [--sheet NAME]  # rows the client tagged [v1.5] / 【v1.5】 (no old file needed)
Cells also carry change markers: " [red]" (red text), " [fill RRGGBB]" (yellow highlight), " (merged A1:A9)" (multi-row label).
--hints grey-fill,white-text (opt-in, from config.spec_hints) adds the markers some clients use for removed / not-required items:
  " [fill grey RRGGBB]" (neutral grey cell fill, theme/indexed colors resolved) and <white>…</white> (white text in
  cells, and explicit white/bg1 runs in shapes). They are hints: the project's qa/profile.md "Spec reading" says what they mean.
  uv run spec_diff.py --dump BOOK.xlsx  # every non-empty cell and shape text, e.g. a client QA workbook

--json writes every change as a record {sheet, kind, old_ref, new_ref, old, new, tag, items}.
--trace annotates each record with the spec items (trace.json `ref` ranges, old coordinates) it falls in; an added row
belongs with the unchanged row just before it.

--pictures writes each changed picture (old and new) to a fresh temp directory, never the repo,
and prints the paths so they can be opened and compared.

Compares cell text and comments, text in text boxes and shapes, and pictures (added/removed by
content hash). Struck text is rendered as ~~text~~ per run, so partial strikethrough survives.
Rows and shapes are aligned by content first, so an insert doesn't make everything after it look changed.
Not covered: inserted columns (those show up as changed cells).
"""
import sys
import argparse
import colorsys
import datetime
import difflib
import hashlib
import json
import os
import posixpath
import re
import tempfile
import warnings
import xml.etree.ElementTree as ET
import zipfile

import openpyxl

# openpyxl warns that it drops shapes; this script reads shapes from the XML itself
warnings.filterwarnings("ignore", message="DrawingML support is incomplete", category=UserWarning)
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.styles.colors import COLOR_INDEX
from openpyxl.utils import get_column_letter, column_index_from_string

PAIR_LIMIT = 2500  # beyond this many comparisons in one block, pair items by position
RENAME_SIMILARITY = 0.5  # share of distinct cell text two sheets need in common to count as a rename
VIEWABLE = {"png", "jpeg", "jpg", "gif", "webp"}  # formats the Read tool can show as images
KNOWN_HINTS = {"grey-fill", "white-text"}
HINTS = set()  # opt-in per client (config.spec_hints): grey fills and white text are deletion marks for some, styling for others

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
    "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
}


# Keep the original prefixes when drawing XML is serialized again (stdlib ElementTree would emit ns0/ns1).
for _prefix in ("xdr", "a"):
    ET.register_namespace(_prefix, NS[_prefix])


def tag(prefix, name):
    return f"{{{NS[prefix]}}}{name}"


def q(text):
    return json.dumps(text, ensure_ascii=False)


def strip_marks(text):
    return text.replace("~~", "").replace("<white>", "").replace("</white>", "")


def render(segs):
    """Join (struck, text[, white]) segments: struck runs in ~~, white runs in <white>…</white>, neighbours merged."""
    merged = []
    for seg in segs:
        struck, text, white = seg[0], seg[1], len(seg) > 2 and seg[2]
        if not text:
            continue
        visible = bool(text.strip())
        key = (struck and visible, white and visible)
        if merged and merged[-1][0] == key:
            merged[-1][1] += text
        else:
            merged.append([key, text])
    out = []
    for (s, w), t in merged:
        t = f"~~{t}~~" if s else t
        out.append(f"<white>{t}</white>" if w else t)
    return "".join(out)


def change_tag(a, b):
    if strip_marks(a) == strip_marks(b):
        if a.count("<white>") != b.count("<white>") and a.count("~~") == b.count("~~"):
            return "  [white text only]"
        return "  [strikethrough only]"
    if b.count("~~") > a.count("~~"):
        return "  [new strikethrough]"
    return ""


# ---------- cells ----------

def fmt_value(v):
    if isinstance(v, datetime.datetime):
        return v.isoformat(sep=" ").removesuffix(" 00:00:00")
    if isinstance(v, (datetime.date, datetime.time)):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))  # Excel shows 1.0 as 1
    return str(v)


def _rgb(color):
    """'RRGGBB' of an openpyxl color when it is a literal RGB (theme/indexed colors can't be resolved here)."""
    rgb = getattr(color, "rgb", None) if color is not None and getattr(color, "type", "rgb") == "rgb" else None
    return rgb[-6:].upper() if isinstance(rgb, str) and len(rgb) >= 6 else None


def _reddish(color):
    rgb = _rgb(color)
    if not rgb:
        return False
    r, g, b = (int(rgb[i:i + 2], 16) for i in (0, 2, 4))
    return r >= 0xC0 and g <= 0x70 and b <= 0x70


# SpreadsheetML theme index -> clrScheme slot (the first two pairs are swapped against the XML order)
THEME_SLOTS = ["lt1", "dk1", "lt2", "dk2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink"]


def theme_colors(wb):
    cached = getattr(wb, "_spec_theme", None)
    if cached is None:
        cached = {}
        scheme = ET.fromstring(wb.loaded_theme).find(".//a:clrScheme", NS) if getattr(wb, "loaded_theme", None) else None
        for slot in scheme if scheme is not None else ():
            c = slot[0] if len(slot) else None
            val = (c.get("lastClr") or c.get("val")) if c is not None else None
            if val and re.fullmatch(r"[0-9A-Fa-f]{6}", val):
                cached[slot.tag.split("}")[-1]] = val.upper()
        wb._spec_theme = cached
    return cached


def _resolved(color, wb):
    """'RRGGBB' of any openpyxl color: literal, indexed, or theme + tint ("White, Background 1, Darker 15%" = D9D9D9)."""
    if color is None:
        return None
    kind = getattr(color, "type", "rgb")
    if kind == "rgb":
        return _rgb(color)
    if kind == "indexed" and isinstance(color.indexed, int) and color.indexed < len(COLOR_INDEX):
        return COLOR_INDEX[color.indexed][-6:].upper()
    if kind == "theme" and wb is not None and isinstance(color.theme, int) and color.theme < len(THEME_SLOTS):
        base = theme_colors(wb).get(THEME_SLOTS[color.theme])
        if not base:
            return None
        tint = color.tint or 0.0
        h, l, s = colorsys.rgb_to_hls(*(int(base[i:i + 2], 16) / 255 for i in (0, 2, 4)))
        l = l * (1 + tint) if tint < 0 else l * (1 - tint) + tint
        return "".join(f"{round(x * 255):02X}" for x in colorsys.hls_to_rgb(h, l, s))
    return None


def _greyish(rgb):
    r, g, b = (int(rgb[i:i + 2], 16) for i in (0, 2, 4))
    return max(r, g, b) - min(r, g, b) <= 0x12 and 0x40 <= min(r, g, b) and max(r, g, b) <= 0xF4


def _white(color, wb, floor=0xF0):
    rgb = _resolved(color, wb)
    return bool(rgb) and all(int(rgb[i:i + 2], 16) >= floor for i in (0, 2, 4))


def marks(cell):
    """Client change markers: red text (often 変更箇所 / new or changed) and a highlight fill."""
    out = []
    v = cell.value
    runs = [i.font.color for i in v if isinstance(i, TextBlock) and i.font is not None] if isinstance(v, CellRichText) else []
    if _reddish(cell.font.color if cell.font else None) or any(_reddish(c) for c in runs):
        out.append("red")
    fill = cell.fill
    if fill is not None and fill.fill_type == "solid":
        rgb = _rgb(fill.fgColor)
        # only highlighter yellows (FFFF00, FFFF99, FFF2CC…): pastel blues/greens are table-header styling, not change marks
        if rgb and int(rgb[0:2], 16) >= 0xE0 and int(rgb[2:4], 16) >= 0xE0 and int(rgb[4:6], 16) <= 0xCC:
            out.append(f"fill {rgb}")
        elif "grey-fill" in HINTS and (grey := _resolved(fill.fgColor, cell.parent.parent)) and _greyish(grey):
            out.append(f"fill grey {grey}")
    return f" [{', '.join(out)}]" if out else ""


def cell_text(cell):
    v = cell.value
    text = ""
    if v is not None:
        whole = bool(cell.font and cell.font.strike)
        wb = cell.parent.parent
        # white text only hides on a white/empty cell; on a dark fill it is a styled heading
        light = cell.fill is None or cell.fill.fill_type != "solid" or _white(cell.fill.fgColor, wb, 0xE0)
        white = lambda color: "white-text" in HINTS and light and _white(color, wb)
        hidden = white(cell.font.color if cell.font else None)
        if isinstance(v, CellRichText):
            # A run with its own font decides its strike; a plain run inherits the cell font
            text = render([(bool(i.font.strike), i.text, white(i.font.color)) if isinstance(i, TextBlock) else (whole, str(i), hidden)
                           for i in v])
        else:
            text = render([(whole, fmt_value(v), hidden)])
    if text:
        text += marks(cell)
    if cell.comment is not None and cell.comment.text.strip():
        text += f" [comment: {cell.comment.text.strip()}]"
    return text


class Item:
    """A row of cells, or one drawing object; `sig` is what alignment compares."""

    def __init__(self, where, sig, cells=None):
        self.where = where
        self.sig = sig
        self.cells = cells  # {column index: text} for rows


def sheet_rows(ws):
    # a label merged over several rows applies to all of them (e.g. a step-matrix row heading): say so
    spans = {(m.min_row, m.min_col): m.coord for m in ws.merged_cells.ranges if m.max_row > m.min_row}
    rows = []
    for row in ws.iter_rows():
        cells = {}
        for c in row:
            if c.value is not None or c.comment is not None:
                t = cell_text(c)
                if t:
                    if (c.row, c.column) in spans:
                        t += f" (merged {spans[(c.row, c.column)]})"
                    cells[c.column] = t
        if row:
            sig = "\x1f".join(f"{col}={t}" for col, t in sorted(cells.items()))
            rows.append(Item(row[0].row, sig, cells))
    while rows and not rows[-1].cells:
        rows.pop()
    return rows


def row_summary(row):
    return " | ".join(f"{get_column_letter(c)}={q(t)}" for c, t in sorted(row.cells.items()))


# ---------- drawings (text boxes, shapes, pictures) ----------

def part_rels(z, part):
    folder, name = posixpath.split(part)
    path = posixpath.join(folder, "_rels", name + ".rels")
    if path not in z.namelist():
        return {}
    out = {}
    for rel in ET.fromstring(z.read(path)).findall("pr:Relationship", NS):
        if rel.get("TargetMode") == "External":
            continue
        target = rel.get("Target")
        out[rel.get("Id")] = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
    return out


def sheet_parts(z):
    wb_rels = part_rels(z, "xl/workbook.xml")
    sheets = ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", NS)
    return {s.get("name"): wb_rels.get(s.get(tag("r", "id"))) for s in sheets}


def walk(el):
    """Every element under `el`, skipping mc:Fallback copies so shapes aren't counted twice."""
    yield el
    for child in el:
        if child.tag != tag("mc", "Fallback"):
            yield from walk(child)


def white_el(c, floor=0xF0):
    """A DrawingML colour element that is white: srgb at or above `floor`, or scheme bg1/lt1 not darkened."""
    if c is None:
        return False
    if c.tag == tag("a", "srgbClr"):
        return all(int(c.get("val", "000000")[i:i + 2], 16) >= floor for i in (0, 2, 4))
    lum = c.find("a:lumMod", NS)
    return c.tag == tag("a", "schemeClr") and c.get("val") in ("bg1", "lt1") and (lum is None or int(lum.get("val", "100000")) >= 95000)


def white_run(rpr):
    """An explicit white run colour; a shape's default text colour is not checked."""
    fill = rpr.find("a:solidFill", NS) if rpr is not None else None
    return white_el(fill[0] if fill is not None and len(fill) else None)


def light_shape(sp):
    """White text only hides on an unfilled or white shape; white labels on filled shapes (mock-up buttons) are normal."""
    sppr = sp.find("xdr:spPr", NS)
    if sppr is not None and sppr.find("a:noFill", NS) is not None:
        return True
    fill = sppr.find("a:solidFill", NS) if sppr is not None else None
    if fill is not None and len(fill):
        return white_el(fill[0], 0xE0)
    ref = sp.find("xdr:style/a:fillRef", NS)
    return ref is None or ref.get("idx", "0") == "0"


def shape_text(sp):
    hide = "white-text" in HINTS and light_shape(sp)
    paras = []
    for p in sp.iter(tag("a", "p")):
        segs = []
        for r in p:
            if r.tag == tag("a", "r"):
                rpr = r.find("a:rPr", NS)
                struck = rpr is not None and rpr.get("strike") in ("sngStrike", "dblStrike")
                segs.append((struck, r.findtext("a:t", "", NS), hide and white_run(rpr)))
            elif r.tag == tag("a", "fld"):
                segs.append((False, r.findtext("a:t", "", NS)))
            elif r.tag == tag("a", "br"):
                segs.append((False, "\n"))
        paras.append(render(segs))
    return "\n".join(paras).strip()


def drawing_items(z, sheet_part):
    """Text shapes and pictures on a sheet, each placed at the cell under its top-left corner."""
    shapes, pictures = [], []
    names = set(z.namelist())
    for dpath in part_rels(z, sheet_part).values() if sheet_part else ():
        if not re.match(r"xl/drawings/drawing\d+\.xml$", dpath) or dpath not in names:
            continue
        drels = part_rels(z, dpath)
        for anchor in ET.fromstring(z.read(dpath)):
            frm = anchor.find("xdr:from", NS)
            if frm is not None:
                col, row = int(frm.findtext("xdr:col", "0", NS)), int(frm.findtext("xdr:row", "0", NS))
                where, key = f"{get_column_letter(col + 1)}{row + 1}", (row, col)
            else:
                where, key = "?", (0, 0)
            for el in walk(anchor):
                if el.tag == tag("xdr", "sp"):
                    text = shape_text(el)
                    if text:
                        shapes.append((key, Item(where, text)))
                elif el.tag == tag("xdr", "pic"):
                    blip = el.find(".//a:blip", NS)
                    media = drels.get(blip.get(tag("r", "embed"))) if blip is not None else None
                    digest = hashlib.sha1(z.read(media)).hexdigest()[:10] if media in names else "unknown"
                    item = Item(where, f"image {digest}")
                    item.media = (z, media) if media in names else None
                    pictures.append((key, item))
    order = lambda items: [i for _, i in sorted(items, key=lambda x: x[0])]
    return order(shapes), order(pictures)


# ---------- alignment ----------

def pair_key(sig):
    """What pairing compares: the text without strike marks or comments, so adding a comment or striking a cell
    still pairs the row with its old self (the change is then reported precisely)."""
    return re.sub(r" \[comment: [^\]]*\]", "", strip_marks(sig))


def pair_items(old, new):
    if len(old) * len(new) > PAIR_LIMIT:
        n = min(len(old), len(new))
        return list(zip(old[:n], new[:n])) + [(o, None) for o in old[n:]] + [(None, r) for r in new[n:]]
    pairs, j = [], 0
    for o in old:
        best, best_k = 0.0, None
        for k in range(j, len(new)):
            r = difflib.SequenceMatcher(None, pair_key(o.sig), pair_key(new[k].sig), autojunk=False).ratio()
            if r > best:
                best, best_k = r, k
        if best_k is not None and best >= 0.5:
            pairs += [(None, new[k]) for k in range(j, best_k)]
            pairs.append((o, new[best_k]))
            j = best_k + 1
        else:
            pairs.append((o, None))
    pairs += [(None, new[k]) for k in range(j, len(new))]
    return pairs


def aligned_changes(old, new):
    sm = difflib.SequenceMatcher(None, [i.sig for i in old], [i.sig for i in new], autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != "equal":
            yield from pair_items(old[i1:i2], new[j1:j2])


def anchors(old, new):
    """Old row number of the unchanged row just before each new row (where an added row belongs)."""
    sm = difflib.SequenceMatcher(None, [i.sig for i in old], [i.sig for i in new], autojunk=False)
    out = {}
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        for k in range(j1, j2):
            out[new[k].where] = old[i1 + (k - j1)].where if op == "equal" else (old[i1 - 1].where if i1 else None)
    return out


def diff_rows(old, new, records=None):
    lines = []
    anchor = anchors(old, new) if records is not None else {}
    for o, n in aligned_changes(old, new):
        if o and n:
            for col in sorted(set(o.cells) | set(n.cells)):
                a, b = o.cells.get(col, ""), n.cells.get(col, "")
                if a != b:
                    moved = f" (old row {o.where})" if o.where != n.where else ""
                    lines.append(f"  {get_column_letter(col)}{n.where}{moved}: {q(a)} -> {q(b)}{change_tag(a, b)}")
                    if records is not None:
                        L = get_column_letter(col)
                        records.append({"kind": "changed", "old_ref": f"{L}{o.where}", "new_ref": f"{L}{n.where}",
                                        "old": a, "new": b, "tag": change_tag(a, b).strip(" []"), "old_row": o.where})
        elif o and o.cells:
            lines.append(f"  - old row {o.where} removed: {row_summary(o)}")
            if records is not None:
                records.append({"kind": "row removed", "old_ref": f"row {o.where}", "new_ref": None,
                                "old": row_summary(o), "new": None, "tag": "", "old_row": o.where,
                                "columns": sorted(o.cells)})
        elif n and n.cells:
            lines.append(f"  + row {n.where} added: {row_summary(n)}")
            if records is not None:
                records.append({"kind": "row added", "old_ref": None, "new_ref": f"row {n.where}",
                                "old": None, "new": row_summary(n), "tag": "", "old_row": anchor.get(n.where),
                                "columns": sorted(n.cells)})
    return lines


def diff_drawn(old, new, label, seen=None, records=None):
    lines = []
    for o, n in aligned_changes(old, new):
        if seen is not None:
            seen.append((o, n))
        if records is not None:
            ref = (o or n).where
            records.append({"kind": f"{label} " + ("changed" if o and n else "removed" if o else "added"),
                            "old_ref": o.where if o else None, "new_ref": n.where if n else None,
                            "old": o.sig if o else None, "new": n.sig if n else None,
                            "tag": change_tag(o.sig, n.sig).strip(" []") if o and n else "",
                            "old_row": int(re.sub(r"^[A-Z]+", "", ref)) if re.match(r"^[A-Z]+\d+$", ref or "") else None})
        if o and n:
            moved = f" (old {o.where})" if o.where != n.where else ""
            lines.append(f"  ~ {label} at {n.where}{moved}: {q(o.sig)} -> {q(n.sig)}{change_tag(o.sig, n.sig)}")
        elif o:
            lines.append(f"  - {label} removed (was at {o.where}): {q(o.sig)}")
        else:
            lines.append(f"  + {label} added at {n.where}: {q(n.sig)}")
    return lines


# ---------- workbooks ----------

class Book:
    def __init__(self, path):
        self.path = path
        # data_only: show cached formula results like Excel does, not "=SUM(...)"
        self.wb = openpyxl.load_workbook(path, rich_text=True, data_only=True)
        # openpyxl cannot calculate formulas. Preserve missing caches explicitly instead of
        # presenting a formula-only requirement as an empty cell or an unchanged sheet.
        formulas = openpyxl.load_workbook(path, rich_text=True, data_only=False)
        self.formula_gaps = []
        for ws in formulas:
            for row in ws:
                for cell in row:
                    if cell.data_type == "f" and self.wb[ws.title][cell.coordinate].value is None:
                        formula = str(cell.value)
                        self.wb[ws.title][cell.coordinate] = f"[UNCALCULATED FORMULA: {formula}]"
                        self.formula_gaps.append({"sheet": ws.title, "ref": cell.coordinate, "formula": formula})
        formulas.close()
        self.zip = zipfile.ZipFile(path)
        self.parts = sheet_parts(self.zip)
        self._cache = {}

    def sheet(self, name):
        if name not in self._cache:
            shapes, pictures = drawing_items(self.zip, self.parts.get(name))
            self._cache[name] = (sheet_rows(self.wb[name]), shapes, pictures)
        return self._cache[name]

    def texts(self, name):
        rows, shapes, _ = self.sheet(name)
        return {strip_marks(t) for r in rows for t in r.cells.values()} | {strip_marks(s.sig) for s in shapes}


def heading(book, name, count, label="changes"):
    state = book.wb[name].sheet_state
    hidden = "" if state == "visible" else f" ({state})"
    return f"== {name}{hidden}: {count} {label}"


def match_renames(old, new, removed, added):
    """Pair removed and added sheets whose content mostly matches; name overlap alone is only a hint."""
    scores = []
    for o in removed:
        for n in added:
            a, b = old.texts(o), new.texts(n)
            if a | b:
                scores.append((len(a & b) / len(a | b), o, n))
    renames, used_old, used_new = {}, set(), set()
    for score, o, n in sorted(scores, reverse=True):
        if score >= RENAME_SIMILARITY and o not in used_old and n not in used_new:
            renames[n] = (o, score)
            used_old.add(o)
            used_new.add(n)
    return renames


def base_name(name):
    return re.sub(r"^【[^】]*】", "", name)


def sheet_lines(old, old_name, new, new_name, pics, records=None):
    new_rows, new_shapes, new_pics = new.sheet(new_name)
    old_rows, old_shapes, old_pics = old.sheet(old_name) if old_name else ([], [], [])
    if not old_name:
        rows = [f"  + row {r.where}: {row_summary(r)}" for r in new_rows if r.cells]
        if records is not None:
            records += [{"kind": "row added", "old_ref": None, "new_ref": f"row {r.where}", "old": None,
                         "new": row_summary(r), "tag": "new sheet", "old_row": None} for r in new_rows if r.cells]
    else:
        rows = diff_rows(old_rows, new_rows, records)
    return (rows + diff_drawn(old_shapes, new_shapes, "shape text", records=records)
            + diff_drawn(old_pics, new_pics, "picture", pics, records))


def extract_pictures(changes):
    out = tempfile.mkdtemp(prefix="spec-diff-pictures-")
    print(f"changed pictures extracted to {out}:")
    for idx, (sheet, o, n) in enumerate(changes, 1):
        files = []
        for side, item in (("old", o), ("new", n)):
            if item is None or item.media is None:
                continue
            z, media = item.media
            ext = media.rsplit(".", 1)[-1].lower()
            path = os.path.join(out, f"{idx:02d}_{side}.{ext}")
            with open(path, "wb") as f:
                f.write(z.read(media))
            note = "" if ext in VIEWABLE else f" ({ext} can't be viewed as an image; ask the user to check it)"
            files.append(f"{side}={path}{note}")
        kind = "replaced" if o and n else ("added" if n else "removed")
        print(f"  {sheet} {(n or o).where} {kind}: " + "  ".join(files))


def ranges(ref):
    """Parse cell rectangles, preserving columns as well as rows."""
    out = []
    for part in re.split(r"[,;]\s*", ref or ""):
        cells = re.findall(r"\$?([A-Z]+)\$?(\d+)", part.upper())
        if cells:
            cols = [column_index_from_string(c) for c, _ in cells]
            rows = [int(r) for _, r in cells]
            out.append((min(cols), min(rows), max(cols), max(rows)))
    return out


def annotate(records, trace_items):
    for r in records:
        row = r.get("old_row")
        source = r.get("old_sheet", r.get("sheet"))
        rects = ranges(r.get("old_ref"))
        if not rects and row:
            rects = [(c, row, c, row) for c in r.get("columns", [])]
        r["items"] = [i["id"] for i in trace_items if source and i.get("sheet") == source and (
            r["kind"] in ("sheet removed", "sheet renamed") or any(
                a <= y and x <= b and c <= z and w <= d
                for a, c, b, d in ranges(i.get("ref")) for x, w, y, z in rects))]
        unscoped = [i["id"] for i in trace_items if not i.get("sheet")]
        if unscoped:
            r["annotation_warnings"] = {"unscoped_trace_ids": unscoped}


def write_json(path, records, trace=None):
    if trace:
        annotate(records, json.loads(open(trace, encoding="utf-8").read())["items"])
        for r in records:
            print(f"  {r['sheet']} {r['kind']} {r['new_ref'] or r['old_ref']}: items {r['items'] or '(new item?)'}")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)
    print(f"diff: {os.path.abspath(path)}")


def diff_sheet_pair(old_path, new_path, old_sheet, new_sheet, pictures=False, json_out=None, trace=None):
    """Diff one sheet against another — in the same workbook (versions side by side) or across two workbooks."""
    old = Book(old_path)
    new = old if new_path == old_path else Book(new_path)
    for book, name in ((old, old_sheet), (new, new_sheet)):
        if name not in book.wb.sheetnames:
            sys.exit(f"sheet not found in {book.path}: {name!r} (sheets: {book.wb.sheetnames})")
    pics, records = [], []
    lines = sheet_lines(old, old_sheet, new, new_sheet, pics, records)
    print(f"old: {old_path} [{old_sheet}]\nnew: {new_path} [{new_sheet}]")
    print(heading(new, new_sheet, len(lines)))
    print("\n".join(lines))
    print(f"total: {len(lines)} changed lines")
    for r in records:
        r["sheet"] = new_sheet
        r["old_sheet"], r["new_sheet"] = old_sheet, new_sheet
    if json_out:
        write_json(json_out, records, trace)
    if pictures and pics:
        extract_pictures([(new_sheet, o, n) for o, n in pics])


def diff_workbooks(old_path, new_path, pictures=False, json_out=None, trace=None):
    old, new = Book(old_path), Book(new_path)
    old_names, new_names = old.wb.sheetnames, new.wb.sheetnames
    all_records, picture_changes = [], []
    total = 0
    removed = [n for n in old_names if n not in new_names]
    added = [n for n in new_names if n not in old_names]
    renames = match_renames(old, new, removed, added)
    renamed_from = {o for o, _ in renames.values()}
    print(f"old: {old_path}\nnew: {new_path}")
    for n, (o, score) in renames.items():
        print(f"sheet renamed: {o} -> {n} ({score:.0%} of text shared)")
        all_records.append({"kind": "sheet renamed", "sheet": n, "old_sheet": o, "new_sheet": n,
                            "old_ref": None, "new_ref": None, "old": o, "new": n, "tag": "", "old_row": None})
        total += 1
    for o in removed:
        if o not in renamed_from:
            hints = [n for n in added if n not in renames and (base_name(o) in n or base_name(n) in o)]
            hint = f" (possible rename, content differs: {', '.join(hints)})" if hints else ""
            print(f"sheet removed: {o}{hint}")
            old_rows, old_shapes, old_pics = old.sheet(o)
            records = [{"kind": "sheet removed", "old_ref": None, "new_ref": None,
                        "old": o, "new": None, "tag": "", "old_row": None}]
            lines = diff_rows(old_rows, [], records)
            lines += diff_drawn(old_shapes, [], "shape text", records=records)
            pics = []
            lines += diff_drawn(old_pics, [], "picture", pics, records)
            for r in records:
                r.update(sheet=o, old_sheet=o, new_sheet=None)
            all_records += records
            picture_changes += [(o, a, b) for a, b in pics]
            total += len(lines) + 1
    for n in added:
        if n not in renames:
            print(f"sheet added: {n}")
            all_records.append({"kind": "sheet added", "sheet": n, "old_sheet": None, "new_sheet": n,
                                "old_ref": None, "new_ref": None, "old": None, "new": n, "tag": "", "old_row": None})
            total += 1
    for name in new_names:
        source = name if name in old_names else renames.get(name, (None,))[0]
        pics, records = [], []
        lines = sheet_lines(old, source, new, name, pics, records)
        for r in records:
            r["sheet"] = name
            r["old_sheet"], r["new_sheet"] = source, name
        all_records += records
        picture_changes += [(name, o, n) for o, n in pics]
        if lines:
            total += len(lines)
            print(heading(new, name, len(lines)) + (f" (vs old sheet {source})" if source and source != name else ""))
            print("\n".join(lines))
    print(f"total: {total} changed lines")
    if json_out:
        write_json(json_out, all_records, trace)
    if pictures and picture_changes:
        extract_pictures(picture_changes)


def list_tagged(path, tag_text, sheets=None):
    """Rows (and shapes) carrying a version tag such as [v1.5] / 【v1.5】 — what changed in that version, from one file."""
    book = Book(path)
    pat = re.compile(r"[\[【]\s*" + re.escape(tag_text) + r"\s*[\]】]", re.I)
    print(f"workbook: {path} (rows tagged {tag_text})")
    total = 0
    for name in book.wb.sheetnames:
        if sheets and name not in sheets:
            continue
        rows, shapes, _ = book.sheet(name)
        lines = [f"  row {r.where}: {row_summary(r)}" for r in rows if any(pat.search(t) for t in r.cells.values())]
        lines += [f"  shape text at {s.where}: {q(s.sig)}" for s in shapes if pat.search(s.sig)]
        if lines:
            total += len(lines)
            print(heading(book, name, len(lines), f"items tagged {tag_text}"))
            print("\n".join(lines))
    print(f"total: {total} items tagged {tag_text}")


def list_struck(path):
    book = Book(path)
    print(f"workbook: {path} (no old version; struck text = removed)")
    # with --hints, the client's other deletion marks are listed alongside strikethrough
    marked = lambda t: "~~" in t or "<white>" in t or " [fill grey " in t
    label = "items with struck text" + (f" or {'/'.join(sorted(HINTS))} hints" if HINTS else "")
    total = 0
    for name in book.wb.sheetnames:
        rows, shapes, _ = book.sheet(name)
        lines = [f"  {get_column_letter(c)}{r.where}: {q(t)}" for r in rows for c, t in sorted(r.cells.items()) if marked(t)]
        lines += [f"  shape text at {s.where}: {q(s.sig)}" for s in shapes if marked(s.sig)]
        if lines:
            total += len(lines)
            print(heading(book, name, len(lines), label))
            print("\n".join(lines))
    print(f"total: {total} {label}")


def dump(path):
    book = Book(path)
    print(f"workbook: {path} (full dump)")
    for name in book.wb.sheetnames:
        rows, shapes, _ = book.sheet(name)
        lines = [f"  row {r.where}: {row_summary(r)}" for r in rows if r.cells]
        lines += [f"  shape text at {s.where}: {q(s.sig)}" for s in shapes]
        if lines:
            print(heading(book, name, len(lines), "rows and shapes"))
            print("\n".join(lines))


def set_hints(value):
    names = {h.strip() for h in (value or "").split(",") if h.strip()}
    if names - KNOWN_HINTS:
        sys.exit(f"unknown --hints {sorted(names - KNOWN_HINTS)} (known: {sorted(KNOWN_HINTS)})")
    HINTS.clear()
    HINTS.update(names)


def main_args(argv=None):
    ap = argparse.ArgumentParser(usage=__doc__)
    ap.add_argument("workbooks", nargs="+")
    ap.add_argument("--pictures", action="store_true")
    ap.add_argument("--dump", action="store_true")
    ap.add_argument("--sheets", nargs=2, metavar=("OLD_SHEET", "NEW_SHEET"))
    ap.add_argument("--tag", help="list rows tagged with this version, e.g. v1.5 ([v1.5] / 【v1.5】)")
    ap.add_argument("--sheet", action="append", help="with --tag: only these sheets")
    ap.add_argument("--json")
    ap.add_argument("--trace")
    ap.add_argument("--hints", help="opt-in client markers, comma-separated: grey-fill, white-text")
    args = ap.parse_args(argv)
    set_hints(args.hints)
    if args.tag:
        if len(args.workbooks) != 1:
            sys.exit("--tag takes one workbook")
        return list_tagged(args.workbooks[0], args.tag, args.sheet)
    if args.sheets:
        if len(args.workbooks) not in (1, 2):
            sys.exit("--sheets takes one workbook (both sheets in it) or two (old, new)")
        old_path, new_path = args.workbooks[0], args.workbooks[-1]
        diff_sheet_pair(old_path, new_path, *args.sheets, pictures=args.pictures, json_out=args.json, trace=args.trace)
    elif args.dump and len(args.workbooks) == 1:
        dump(args.workbooks[0])
    elif args.dump:
        sys.exit("--dump takes one workbook")
    elif len(args.workbooks) == 2:
        diff_workbooks(*args.workbooks, pictures=args.pictures, json_out=args.json, trace=args.trace)
    elif len(args.workbooks) == 1:
        list_struck(args.workbooks[0])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main_args()
