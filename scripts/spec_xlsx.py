# /// script
# requires-python = ">=3.10"
# dependencies = ["openpyxl>=3.1"]
# ///
"""Dump an Excel spec into per-sheet text files the agent can read, and find visuals
(images, shapes, charts) that cell text misses.

  uv run spec_xlsx.py <spec.xlsx> <out_dir>

Writes <out_dir>/index.json and <out_dir>/sheets/NN_<name>.txt ("A1\tvalue" per non-empty cell).
Cell text keeps strikethrough as ~~text~~ (struck = removed by the client) and comments as " [comment: …]"
(cell reading shared with spec_diff.py). Embedded pictures are extracted to <out_dir>/images/ so they can be read
directly; shapes, charts and groups still need a screenshot from the dev.
index.json: {"sheets": [{"no", "name", "state", "dims", "cells", "struck", "file",
             "visuals": [{"kind": "image|shape|chart|group|connector", "from": "B12", "to": "H30", "text": "...",
                          "file": "images/04_B12.png" (pictures only)}]}]}
"""
import json, posixpath, re, sys, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import openpyxl
from openpyxl.utils import get_column_letter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from spec_diff import cell_text, shape_text, walk  # noqa: E402  (strike/comment-aware reading, by Long)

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
                         "text": text[:300]}
                    blip = body.find(".//a:blip", NS) if k == "image" else None
                    media = drels.get(blip.get(f"{{{NS['r']}}}embed"), (None, None))[1] if blip is not None else None
                    if images_dir and media in names:
                        Path(images_dir).mkdir(parents=True, exist_ok=True)
                        f = Path(images_dir) / f"{no:02d}_{v['from'] or 'x'}{Path(media).suffix.lower()}"
                        f.write_bytes(z.read(media))
                        v["file"] = f"{Path(images_dir).name}/{f.name}"
                    found.append(v)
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
    wb = openpyxl.load_workbook(spec, data_only=True, rich_text=True)
    index = []
    for no, ws in enumerate(wb.worksheets, 1):
        lines = []
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None or c.comment is not None:
                    t = cell_text(c).strip()
                    if t:
                        lines.append(f"{c.coordinate}\t{t}")
        fname = f"sheets/{no:02d}_{re.sub(r'[^0-9A-Za-z._-]+', '_', ws.title)}.txt"
        (out / fname).write_text("\n".join(lines), encoding="utf-8")
        index.append({"no": no, "name": ws.title, "state": ws.sheet_state, "dims": ws.dimensions,
                      "cells": len(lines), "struck": sum("~~" in l for l in lines), "file": fname,
                      "visuals": vis.get(ws.title, [])})
    (out / "index.json").write_text(json.dumps({"spec": str(spec), "sheets": index}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"dump: {(out / 'index.json').resolve()}  (sheets: {(out / 'sheets').resolve()}/)")
    if any(v.get("file") for s in index for v in s["visuals"]):
        print(f"images: {(out / 'images').resolve()}/  (embedded pictures, readable directly)")
    for s in index:
        v = len([x for x in s["visuals"] if x["kind"] != "legacy-vml"])
        pics = len([x for x in s["visuals"] if x.get("file")])
        print(f"{s['no']:>3} {s['state']:<7} cells={s['cells']:<5} struck={s['struck']:<3} visuals={v:<3} (pictures extracted {pics}) {s['name']}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
