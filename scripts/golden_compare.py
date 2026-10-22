# /// script
# requires-python = ">=3.10"
# dependencies = ["openpyxl>=3.1"]
# ///
"""Golden check: measure generated test cases against a trusted manual test case sheet (the golden set).

  uv run golden_compare.py freeze  <WS>/qa/<feature> <WS>/golden/<case> --golden <manual.xlsx> --sheet S [--rows 544-633]
                                   [--layout L] [--reference-drop "<sheet copied from the golden one>" …]
  uv run golden_compare.py prepare <WS>/golden/<case> <WS>/qa/_golden-<case> [--reference <ref.xlsx>]
  uv run golden_compare.py score   <WS>/golden/<case> <WS>/qa/_golden-<case> <match.json> [<match-02.json> …] [--max-drop 0.05] [--plugin-rev R]

freeze   copies the feature's approved inputs (spec/, analysis.md, trace.json with tc cleared, qa.json, qa-answers-*.md,
         scope.md) to <case>/inputs/ and extracts the manual cases to <case>/golden.json (G-<No>), read like
         `tc_xlsx.py import` reads a team sheet: labels carried down, struck runs dropped, struck rows left out, hidden
         rows kept and counted (a filter hides rows the same way).
prepare  recreates the scratch feature folder from <case>/inputs/ (outputs of the last run removed). With --reference,
         writes <scratch>/reference.xlsx = that workbook without the golden sheet (and the --reference-drop sheets given
         at freeze), so generation can't copy the answers.
score    reads the golden-matcher's match.json, writes <scratch>/score.json, appends <case>/history.jsonl and compares
         with the last run that did not regress: exit 1 when recall or audit catch dropped by more than --max-drop
         (--accept records an intended drop, and the run becomes the new baseline). freeze starts a new history.

match.json: {"golden": [{"id": "G-12", "cases": ["TC-x-0003"], "audit": "<audit finding quoted> | null",
             "out_of_spec": "<why the frozen spec can't support it> | null"}]}
"""
import argparse, datetime, json, re, shutil, sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tc_xlsx import DEFAULT_LAYOUT, expected_lines, load_layout, team_rows  # noqa: E402  (one reader for hand-written sheets)

INPUTS = ["spec", "analysis.md", "trace.json", "qa.json", "scope.md", "QA_*.xlsx"]
OUTPUTS = ["cases.json", "coverage.md", "audit.md", "audit-*.md", "Testcase_*.xlsx", "status.json", "reference.xlsx",
           "score.json", "match.json", "run-*", "code-review-*.md"]


def extract(xlsx, sheet, L, rows=None):
    """Manual cases of one sheet (or a row range of it), read like tc_xlsx import reads a team sheet."""
    ws = openpyxl.load_workbook(xlsx, rich_text=True, data_only=True)[sheet]
    found, struck = team_rows(ws, L, rows)
    out, seen = [], set()
    for c in found:
        c["id"] = f"G-{c['no']}" if c["no"] is not None and f"G-{c['no']}" not in seen else f"G-r{c['row']}"
        seen.add(c["id"])
        c["expected"] = expected_lines(c.get("expected"))
        out.append(c)
    return out, {"struck": len(struck), "hidden_kept": sum(c["hidden"] for c in found)}


def freeze(feature_dir, case_dir, golden, sheet, rows, L, reference_drop=()):
    feature_dir, case_dir = Path(feature_dir), Path(case_dir)
    if not (feature_dir / "analysis.md").exists():
        sys.exit(f"no analysis.md in {feature_dir}: run spec-analyze (and approve it) first")
    inputs = case_dir / "inputs"
    if inputs.exists():
        shutil.rmtree(inputs)
    history = case_dir / "history.jsonl"
    if history.exists():  # scores against another golden set are not comparable
        history.rename(case_dir / f"history-{datetime.datetime.now():%Y%m%d-%H%M%S}.jsonl")
    inputs.mkdir(parents=True)
    for pat in INPUTS + ["qa-answers-*.md"]:
        for src in feature_dir.glob(pat):
            if src.is_dir():
                # spec/ref-dump is the dumped testcase_reference: it may hold the golden sheet itself
                shutil.copytree(src, inputs / src.name, ignore=shutil.ignore_patterns("ref-dump"))
            else:
                shutil.copy2(src, inputs / src.name)
    trace = inputs / "trace.json"
    if trace.exists():  # the frozen state is "before test cases": generation fills tc again
        t = json.loads(trace.read_text())
        for i in t.get("items", []):
            i["tc"], i["assumption_only"] = [], False
        trace.write_text(json.dumps(t, ensure_ascii=False, indent=1))
    cases, skipped = extract(golden, sheet, L, rows)
    (case_dir / "golden.json").write_text(json.dumps({"source": str(Path(golden).resolve()), "sheet": sheet,
                                                      "rows": list(rows) if rows else None, "skipped": skipped,
                                                      "cases": cases}, ensure_ascii=False, indent=1))
    (case_dir / "case.json").write_text(json.dumps({"feature": feature_dir.name, "golden": str(Path(golden).resolve()),
                                                    "sheet": sheet, "rows": list(rows) if rows else None,
                                                    "reference_drop": list(reference_drop),
                                                    "frozen_at": datetime.datetime.now().isoformat(timespec="seconds")},
                                                   ensure_ascii=False, indent=1))
    print(json.dumps({"golden_cases": len(cases), **skipped}))
    print(f"golden:  {(case_dir / 'golden.json').resolve()}")
    print(f"inputs:  {inputs.resolve()}/")


def prepare(case_dir, scratch, reference=None):
    case_dir, scratch = Path(case_dir), Path(scratch)
    if not re.match(r"_golden-", scratch.name):
        sys.exit(f"scratch folder must be named _golden-<case>, got {scratch.name} (it is deleted and recreated)")
    if scratch.exists():
        shutil.rmtree(scratch)
    shutil.copytree(case_dir / "inputs", scratch)
    for pat in OUTPUTS:
        for p in scratch.glob(pat):
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    shutil.rmtree(scratch / "spec" / "ref-dump", ignore_errors=True)
    for f in scratch.glob("qa-answers-*.md"):
        # answers count as applied in the frozen state; the real feature's case ids would trigger a partial audit
        body = re.sub(r"\AStatus: applied[^\n]*\n+", "", f.read_text())
        f.write_text("Status: applied (golden freeze)\n\n" + body)
    print(f"scratch: {scratch.resolve()}/")
    if reference:
        meta = json.loads((case_dir / "case.json").read_text())
        drop = [meta["sheet"], *meta.get("reference_drop", [])]
        wb = openpyxl.load_workbook(reference)
        for name in drop:
            if name in wb.sheetnames:
                del wb[name]
        if not wb.sheetnames:  # the golden sheet was the whole reference: nothing is left to give the generator
            print(f"reference has no sheet left without {drop}: reference.xlsx not written, generate without one")
        else:
            wb.save(scratch / "reference.xlsx")
            print(f"reference without {drop}: {(scratch / 'reference.xlsx').resolve()}")


def score(case_dir, scratch, match_paths, max_drop=0.05, plugin_rev=None, accept=False):
    case_dir, scratch = Path(case_dir), Path(scratch)
    golden = {c["id"]: c for c in json.loads((case_dir / "golden.json").read_text())["cases"]}
    if not (scratch / "cases.json").exists():
        sys.exit(f"no cases.json in {scratch}: run testcase-gen on it first")
    generated = {c["id"] for c in json.loads((scratch / "cases.json").read_text())["cases"] if not c.get("obsolete")}
    rows, source = {}, {}
    for path in [match_paths] if isinstance(match_paths, (str, Path)) else match_paths:  # one file per matcher when split
        text = Path(path).read_text()
        for m in json.loads(text[text.index("{"): text.rindex("}") + 1])["golden"]:
            if m["id"] in rows:  # two matchers judged the same row: the split overlapped, neither verdict can be trusted
                sys.exit(f"two verdicts for {m['id']}: {source[m['id']]} and {path}; give each matcher disjoint golden ids")
            rows[m["id"]], source[m["id"]] = m, path
    missing_ids = sorted(set(golden) - set(rows), key=lambda x: golden[x]["row"])
    if missing_ids:
        sys.exit(f"match.json has no verdict for {len(missing_ids)} golden cases: {missing_ids[:10]}")
    unknown = sorted({t for m in rows.values() for t in m.get("cases") or []} - generated)
    if unknown:
        sys.exit(f"match.json names cases that are not in cases.json: {unknown[:10]}")
    in_spec = [g for g in golden if not rows[g].get("out_of_spec")]
    matched = [g for g in in_spec if rows[g].get("cases")]
    missed = [g for g in in_spec if not rows[g].get("cases")]
    caught = [g for g in missed if str(rows[g].get("audit") or "").strip()]  # " " is no finding
    used = {t for m in rows.values() for t in m.get("cases") or []}
    ratio = lambda a, b: round(len(a) / len(b), 3) if b else None
    s = {"date": datetime.datetime.now().isoformat(timespec="seconds"), "plugin_rev": plugin_rev,
         "golden": len(golden), "out_of_spec": len(golden) - len(in_spec), "matched": len(matched), "missed": len(missed),
         "recall": ratio(matched, in_spec), "audit_caught": len(caught), "audit_catch": ratio(caught, missed),
         "generated": len(generated), "extra": len(generated - used),
         "missed_ids": missed, "uncaught_ids": [g for g in missed if g not in caught]}
    history = case_dir / "history.jsonl"
    prev = [json.loads(l) for l in history.read_text().splitlines() if l.strip()] if history.exists() else []
    drops = []
    if s["recall"] is None:
        print("warning: recall is null — every golden case is out_of_spec, so this run measured nothing (check the matcher)")
    # the baseline is the last run that did not regress and measured something, so a re-run after a flagged drop is
    # judged against the good one and a null-recall run never becomes the yardstick
    base = next((h for h in reversed(prev) if not h.get("regression") and h.get("recall") is not None), None)
    if base:
        if s["recall"] is None:
            drops.append(f"recall {base['recall']} -> null (every golden case marked out_of_spec)")
        for k in ("recall", "audit_catch"):
            if base.get(k) is not None and s[k] is not None and base[k] - s[k] > max_drop:
                drops.append(f"{k} {base[k]} -> {s[k]}")
        s["previous"] = {k: base.get(k) for k in ("date", "plugin_rev", "recall", "audit_catch", "extra")}
    s["regression"], s["accepted"] = ([], drops) if accept else (drops, [])
    (scratch / "score.json").write_text(json.dumps(s, ensure_ascii=False, indent=1))
    with history.open("a") as f:
        f.write(json.dumps({k: v for k, v in s.items() if k not in ("missed_ids", "uncaught_ids", "previous")},
                           ensure_ascii=False) + "\n")
    print(json.dumps({k: s[k] for k in ("golden", "out_of_spec", "matched", "missed", "recall", "audit_caught",
                                        "audit_catch", "generated", "extra", "regression", "accepted")}, ensure_ascii=False))
    print(f"score:   {(scratch / 'score.json').resolve()}")
    print(f"history: {history.resolve()}")
    return 1 if s["regression"] else 0


def rows_arg(v):
    m = re.fullmatch(r"(\d+)-(\d+)", v or "")
    if v and not m:
        sys.exit(f"--rows wants FIRST-LAST, got {v!r}")
    return (int(m[1]), int(m[2])) if m else None


def main(argv=None):
    p = argparse.ArgumentParser(usage=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("freeze"); f.add_argument("feature_dir"); f.add_argument("case_dir")
    f.add_argument("--golden", required=True); f.add_argument("--sheet", required=True); f.add_argument("--rows")
    f.add_argument("--layout"); f.add_argument("--reference-drop", nargs="*", default=[])
    pr = sub.add_parser("prepare"); pr.add_argument("case_dir"); pr.add_argument("scratch"); pr.add_argument("--reference")
    s = sub.add_parser("score"); s.add_argument("case_dir"); s.add_argument("scratch"); s.add_argument("match", nargs="+")
    s.add_argument("--max-drop", type=float, default=0.05); s.add_argument("--plugin-rev")
    s.add_argument("--accept", action="store_true", help="record a drop as intended: this run becomes the baseline")
    a = p.parse_args(argv)
    if a.cmd == "freeze":
        freeze(a.feature_dir, a.case_dir, a.golden, a.sheet, rows_arg(a.rows),
               load_layout(a.layout) if a.layout else DEFAULT_LAYOUT, a.reference_drop)
    elif a.cmd == "prepare":
        prepare(a.case_dir, a.scratch, a.reference)
    else:
        return score(a.case_dir, a.scratch, a.match, a.max_drop, a.plugin_rev, a.accept)


if __name__ == "__main__":
    sys.exit(main())
