# /// script
# requires-python = ">=3.10"
# dependencies = ["openpyxl>=3.1"]
# ///
"""Dump an Excel spec into per-sheet text files the agent can read, and find visuals
(images, shapes, charts) that cell text misses.

  uv run spec_xlsx.py <spec.xlsx> <out_dir> [--hints grey-fill,white-text]   # hints: config.spec_hints, see spec_diff.py

Writes <out_dir>/index.json and <out_dir>/sheets/NN_<name>.txt — read the same way spec_diff.py reads (Long's engine):
  row 19: A="…" | E="…"                       one line per non-empty row, cells by column letter
    shape at AC113: "…"                         text boxes / shapes, full text, right after the row they sit on
    picture at N217: images/01_N217.png         embedded pictures, extracted — read them directly
    chart at D5–H20: (no text — needs a screenshot)
Cell and shape text keep strikethrough as ~~text~~ (struck = removed by the client) and comments as " [comment: …]".
index.json: {"sheets": [{"no", "name", "state", "dims", "cells", "struck", "file",
             "visuals": [{"kind": "image|shape|chart|group|connector", "from": "B12", "to": "H30", "text": "...",
                          "file": "images/04_B12.png" (pictures only)}]}]}
A chart sheet (a chart alone, no cells) is listed as {"name", "chartsheet": true, "file": null}: ask for a screenshot.
"""
import argparse, json, posixpath, re, sys, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from openpyxl.utils import get_column_letter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from spec_diff import Book, q, row_summary, set_hints, shape_text, walk  # noqa: E402  (spec reading engine by Long)

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}
KINDS = {"pic": "image", "sp": "shape", "graphicFrame": "chart", "grpSp": "group", "cxnSp": "connector"}


def rels(z, part):
    path = posixpath.join(posixpath.dirname(part), "_rels", posixpath.basename(part) + ".rels")
    if path not in z.namelist():
        return {}
    root = ET.fromstring(z.read(path))
    # Target is relative to the part, or absolute from the package root ("/xl/...").
    return {e.get("Id"): (e.get("Type").rsplit("/", 1)[-1],
                          posixpath.normpath(posixpath.join(posixpath.dirname(part), e.get("Target"))).lstrip("/"))
            for e in root.findall("rel:Relationship", NS)}


def cell(anchor_pt):
    if anchor_pt is None:
        return None
    col = int(anchor_pt.find("xdr:col", NS).text)
    row = int(anchor_pt.find("xdr:row", NS).text)
    return f"{get_column_letter(col + 1)}{row + 1}"


def visuals_by_sheet(path, images_dir=None):
    """{sheet name: [visual, ...]} read straight from the drawing parts; pictures are extracted to images_dir."""
    out = {}
    with zipfile.ZipFile(path) as z:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        wrels = rels(z, "xl/workbook.xml")
        names = set(z.namelist())
        for no, s in enumerate(wb.find("m:sheets", NS), 1):
            part = wrels[s.get(f"{{{NS['r']}}}id")][1]
            found = []
            picture_no = 0
            for kind, target in rels(z, part).values():
                if kind != "drawing":
                    continue
                d = ET.fromstring(z.read(target))
                drels = rels(z, target)
                for anchor in d:
                    # first drawable under the anchor, looking inside mc:AlternateContent but not its Fallback copy
                    body = next((el for el in walk(anchor) if el is not anchor and el.tag.split("}")[-1] in KINDS), None)
                    if body is None:
                        continue
                    k = KINDS[body.tag.split("}")[-1]]
                    text = shape_text(body) if k in ("shape", "group") else ""
                    v = {"kind": k, "from": cell(anchor.find("xdr:from", NS)), "to": cell(anchor.find("xdr:to", NS)),
                         "text": text}
                    found.append(v)
                    # every picture under this anchor — a group can hold several; each gets its own file
                    pics = [el for el in walk(body) if el.tag.split("}")[-1] == "pic"]
                    for i, pic in enumerate(pics):
                        blip = pic.find(".//a:blip", NS)
                        media = drels.get(blip.get(f"{{{NS['r']}}}embed"), (None, None))[1] if blip is not None else None
                        if not (images_dir and media in names):
                            continue
                        Path(images_dir).mkdir(parents=True, exist_ok=True)
                        picture_no += 1
                        f = Path(images_dir) / f"{no:02d}_{v['from'] or 'x'}_{picture_no:03d}{Path(media).suffix.lower()}"
                        f.write_bytes(z.read(media))
                        target = v if k == "image" and len(pics) == 1 else {"kind": "image", "from": v["from"], "to": v["to"], "text": ""}
                        target["file"] = f"{Path(images_dir).name}/{f.name}"
                        if target is not v:
                            found.append(target)
            # legacy VML shapes/comments drawings are ignored except as a flag
            kinds = {k for k, _ in rels(z, part).values()}
            if "vmlDrawing" in kinds and "comments" not in kinds:  # comment VML is already read as cell text
                found.append({"kind": "legacy-vml", "from": None, "to": None, "text": ""})
            out[s.get("name")] = found
    return out


def main(spec, out_dir):
    out = Path(out_dir)
    (out / "sheets").mkdir(parents=True, exist_ok=True)
    vis = visuals_by_sheet(spec, out / "images")
    book = Book(spec)
    index = []
    row_of = lambda ref: int(re.sub(r"^[A-Z]+", "", ref)) if ref and re.match(r"^[A-Z]+\d+$", ref) else 0
    for no, name in enumerate(book.wb.sheetnames, 1):  # sheetnames, not worksheets: chart sheets keep their number
        ws = book.wb[name]
        if book.is_chart(name):
            index.append({"no": no, "name": name, "chartsheet": True, "state": ws.sheet_state, "dims": None, "cells": 0,
                          "struck": 0, "file": None, "visuals": vis.get(name, []), "uncalculated_formulas": []})
            continue
        rows, shapes, _ = book.sheet(ws.title)
        entries = [(r.where, 0, f"row {r.where}: {row_summary(r)}") for r in rows if r.cells]
        entries += [(row_of(s.where), 1, f"  shape at {s.where}: {q(s.sig)}") for s in shapes]
        for v in vis.get(ws.title, []):
            span = f"{v['from']}–{v['to']}" if v.get("to") else v["from"]
            if v.get("file"):
                entries.append((row_of(v["from"]), 2, f"  picture at {v['from']}: {v['file']}"))
            elif v["kind"] in ("chart", "group", "connector") or (v["kind"] == "image" and not v.get("file")):
                entries.append((row_of(v["from"]), 2, f"  {v['kind']} at {span}: (no text — needs a screenshot)"))
        lines = [l for _, _, l in sorted(entries, key=lambda e: (e[0], e[1]))]
        cells = sum(len(r.cells) for r in rows)
        struck = sum("~~" in t for r in rows for t in r.cells.values()) + sum("~~" in s.sig for s in shapes)
        fname = f"sheets/{no:02d}_{re.sub(r'[^0-9A-Za-z._-]+', '_', ws.title)}.txt"
        (out / fname).write_text("\n".join(lines), encoding="utf-8")
        index.append({"no": no, "name": ws.title, "state": ws.sheet_state, "dims": ws.dimensions,
                      "cells": cells, "struck": struck, "file": fname, "visuals": vis.get(ws.title, []),
                      "uncalculated_formulas": [f for f in book.formula_gaps if f["sheet"] == ws.title]})
    (out / "index.json").write_text(json.dumps({"spec": str(spec), "sheets": index,
        "requires_formula_review": bool(book.formula_gaps)}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"dump: {(out / 'index.json').resolve()}  (sheets: {(out / 'sheets').resolve()}/)")
    if any(v.get("file") for s in index for v in s["visuals"]):
        print(f"images: {(out / 'images').resolve()}/  (embedded pictures, readable directly)")
    for s in index:
        v = len([x for x in s["visuals"] if x["kind"] != "legacy-vml"])
        pics = len([x for x in s["visuals"] if x.get("file")])
        note = " (chart sheet — needs screenshot)" if s.get("chartsheet") else ""
        print(f"{s['no']:>3} {s['state']:<7} cells={s['cells']:<5} struck={s['struck']:<3} visuals={v:<3} (pictures extracted {pics}) {s['name']}{note}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(usage=__doc__)
    ap.add_argument("spec"); ap.add_argument("out_dir"); ap.add_argument("--hints")
    a = ap.parse_args()
    set_hints(a.hints)
    main(a.spec, a.out_dir)
