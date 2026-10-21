# /// script
# requires-python = ">=3.10"
# dependencies = ["openpyxl>=3.1"]
# ///
"""Dump an Excel spec into per-sheet text files the agent can read, and find visuals
(images, shapes, charts) that cell text misses.

  uv run spec_xlsx.py <spec.xlsx> <out_dir>

Writes <out_dir>/index.json and <out_dir>/sheets/NN_<name>.txt ("A1\tvalue" per non-empty cell).
index.json: {"sheets": [{"no", "name", "state", "dims", "cells", "file",
             "visuals": [{"kind": "image|shape|chart|group|connector", "from": "B12", "to": "H30", "text": "..."}]}]}
"""
import json, posixpath, re, sys, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import openpyxl
from openpyxl.utils import get_column_letter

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


def visuals_by_sheet(path):
    """{sheet name: [visual, ...]} read straight from the drawing parts."""
    out = {}
    with zipfile.ZipFile(path) as z:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        wrels = rels(z, "xl/workbook.xml")
        for s in wb.find("m:sheets", NS):
            part = wrels[s.get(f"{{{NS['r']}}}id")][1]
            found = []
            for kind, target in rels(z, part).values():
                if kind != "drawing":
                    continue
                d = ET.fromstring(z.read(target))
                for anchor in d:
                    body = next((c for c in anchor if c.tag.split("}")[1] in KINDS), None)
                    if body is None:
                        continue
                    text = " ".join(t.text for t in body.iter(f"{{{NS['a']}}}t") if t.text).strip()
                    found.append({"kind": KINDS[body.tag.split("}")[1]], "from": cell(anchor.find("xdr:from", NS)),
                                  "to": cell(anchor.find("xdr:to", NS)), "text": text[:300]})
            # legacy VML shapes/comments drawings are ignored except as a flag
            if any(k == "vmlDrawing" for k, _ in rels(z, part).values()):
                found.append({"kind": "legacy-vml", "from": None, "to": None, "text": ""})
            out[s.get("name")] = found
    return out


def text(v):
    """Stable text for a cell: 1.0 -> '1' (Excel/openpyxl may store the same number as int or float)."""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def main(spec, out_dir):
    out = Path(out_dir)
    (out / "sheets").mkdir(parents=True, exist_ok=True)
    vis = visuals_by_sheet(spec)
    wb = openpyxl.load_workbook(spec, data_only=True)
    index = []
    for no, ws in enumerate(wb.worksheets, 1):
        lines = [f"{c.coordinate}\t{text(c.value)}" for row in ws.iter_rows() for c in row
                 if c.value is not None and text(c.value)]
        fname = f"sheets/{no:02d}_{re.sub(r'[^0-9A-Za-z._-]+', '_', ws.title)}.txt"
        (out / fname).write_text("\n".join(lines), encoding="utf-8")
        index.append({"no": no, "name": ws.title, "state": ws.sheet_state, "dims": ws.dimensions,
                      "cells": len(lines), "file": fname, "visuals": vis.get(ws.title, [])})
    (out / "index.json").write_text(json.dumps({"spec": str(spec), "sheets": index}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"dump: {(out / 'index.json').resolve()}  (sheets: {(out / 'sheets').resolve()}/)")
    for s in index:
        v = len([x for x in s["visuals"] if x["kind"] != "legacy-vml"])
        print(f"{s['no']:>3} {s['state']:<7} cells={s['cells']:<5} visuals={v:<3} {s['name']}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
