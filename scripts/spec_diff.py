# /// script
# requires-python = ">=3.10"
# ///
"""Content diff of two spec sheet dumps (spec_xlsx.py sheets/*.txt), robust to inserted/deleted rows.

  uv run spec_diff.py <old_sheet.txt> <new_sheet.txt> [--json out.json] [--trace trace.json]

Cells are compared by value in reading order, so a row inserted near the top does not mark everything below as changed.
Output: changed / added / removed cells with old and new coordinates, plus moved = cells whose text is identical but whose
coordinate changed (needed to update `ref` ranges in trace.json/analysis.md).
"""
import argparse, difflib, json, re, sys
from pathlib import Path


def load(path):
    cells = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        ref, _, value = line.partition("\t")
        if ref:
            cells.append((ref, re.sub(r"^(-?\d+)\.0$", r"\1", value)))  # dumps made before number normalisation
    return cells


def row_of(ref):
    return int(re.sub(r"^[A-Z]+", "", ref))


def diff(old, new):
    a, b = [v for _, v in old], [v for _, v in new]
    out = {"changed": [], "added": [], "removed": [], "moved": 0, "row_shift": []}
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                (ro, _), (rn, _) = old[i1 + k], new[j1 + k]
                if ro != rn:
                    out["moved"] += 1
                    shift = row_of(rn) - row_of(ro)
                    if not out["row_shift"] or out["row_shift"][-1]["shift"] != shift:
                        out["row_shift"].append({"from_old_row": row_of(ro), "shift": shift})
        elif tag == "replace":
            # pair up line by line; extras become added/removed
            for k in range(max(i2 - i1, j2 - j1)):
                o = old[i1 + k] if i1 + k < i2 else None
                n = new[j1 + k] if j1 + k < j2 else None
                if o and n:
                    out["changed"].append({"old_ref": o[0], "new_ref": n[0], "old": o[1], "new": n[1]})
                elif n:
                    out["added"].append({"new_ref": n[0], "new": n[1], "anchor_old_ref": old[i2 - 1][0]})
                else:
                    out["removed"].append({"old_ref": o[0], "old": o[1]})
        elif tag == "insert":
            anchor = old[i1 - 1][0] if i1 else None  # the unchanged cell just before the insertion
            out["added"] += [{"new_ref": r, "new": v, "anchor_old_ref": anchor} for r, v in new[j1:j2]]
        elif tag == "delete":
            out["removed"] += [{"old_ref": r, "old": v} for r, v in old[i1:i2]]
    return out


def ranges(ref):
    """'B46–C52, B334–C336' -> [(46, 52), (334, 336)]"""
    out = []
    for part in re.split(r"[,;]\s*", ref or ""):
        rows = [int(x) for x in re.findall(r"[A-Z]+(\d+)", part)]
        if rows:
            out.append((min(rows), max(rows)))
    return out


def annotate(d, trace_items):
    """Attach the spec item(s) whose ref ranges contain each change (old coordinates)."""
    for c in d["changed"] + d["removed"] + d["added"]:
        ref = c.get("old_ref") or c.get("anchor_old_ref")  # added cells belong with the cell just before them
        r = row_of(ref) if ref else 0
        c["items"] = [i["id"] for i in trace_items if any(a <= r <= b for a, b in ranges(i.get("ref")))]


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("old"); p.add_argument("new"); p.add_argument("--json"); p.add_argument("--trace")
    a = p.parse_args(argv)
    d = diff(load(a.old), load(a.new))
    if a.trace:
        annotate(d, json.loads(Path(a.trace).read_text())["items"])
    if a.json:
        Path(a.json).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    for c in d["changed"]:
        print(f"CHANGED {c['old_ref']} → {c['new_ref']} {c.get('items') or ''}\n  - {c['old'][:200]}\n  + {c['new'][:200]}")
    for c in d["added"]:
        print(f"ADDED   {c['new_ref']} {c.get('items') or '(new item?)' if 'items' in c else ''}\n  + {c['new'][:200]}")
    for c in d["removed"]:
        print(f"REMOVED {c['old_ref']} {c.get('items') or ''}\n  - {c['old'][:200]}")
    print(f"\n{len(d['changed'])} changed, {len(d['added'])} added, {len(d['removed'])} removed, "
          f"{d['moved']} unchanged cells moved (row shifts: {d['row_shift']})")
    if a.json:
        print(f"diff: {Path(a.json).resolve()}")


if __name__ == "__main__":
    main()
