# /// script
# requires-python = ">=3.10"
# ///
"""Turn a Playwright JSON report into results.json + evidence, then into a static HTML report.

  uv run run_results.py collect <run_dir> <cases.json> [--meta meta.json] [--only TC-a-0001,TC-a-0002]
  uv run run_results.py report  <run_dir> [--trace trace.json]
  uv run run_results.py verdicts <run_dir> <verdicts.json> [<verdicts-2.json> …]   # expectation-verifier output(s)

collect reads <run_dir>/pw-report*.json (a re-run pass with PW_PASS adds pw-report-<pass>.json; the newest
result per TC wins, and each case records the report it came from in "pass"), copies evidence to
<run_dir>/report/evidence/<TC id>/, writes <run_dir>/results.json. Status rules:
  passed -> OK, failed -> NG, flaky (NG then OK) -> Flaky, skipped -> Not test (reason from notTest()),
  test title != "<TC id> <small item>" -> Not test (guards against a test carrying the wrong TC id),
  no test for a case -> Not test, OK but an Expected line has no "EXP: <line>" step -> Not test.
--only limits the run to those cases (a subset run, e.g. the cases a code change affects): the others are left out of
results.json instead of becoming Not test, and the report's coverage covers only the spec items they trace to.
The expectation-verifier agent may then set a case to Pending (status + reason) in results.json. verdicts applies
every file given (a later file wins) and counts a verdict only when its file is newer than the report the case's
result came from: after a re-run pass, the re-run cases need the pass's own verifier.
meta.json (optional): {"feature", "round", "dump_date", "commits": {"FE": "...", "BE": "..."}} copied into results.json.
"""
import argparse, base64, html, json, re, shutil, subprocess, sys
from urllib.parse import quote
from pathlib import Path

TC_ID = re.compile(r"^(TC-[A-Za-z0-9_-]+?-\d{4})\b")
STATUS = {"expected": "OK", "unexpected": "NG", "flaky": "Flaky", "skipped": "Not test"}
MAX_BYTES = 25 * 1024 * 1024  # Cloudflare Pages per-file limit


def tests(report):
    def walk(suite):
        for spec in suite.get("specs", []):
            for t in spec["tests"]:
                yield spec["title"], t
        for s in suite.get("suites", []):
            yield from walk(s)
    for s in report.get("suites", []):
        yield from walk(s)


def step_titles(steps):
    for s in steps or []:
        yield s["title"], bool(s.get("error"))
        yield from step_titles(s.get("steps"))


def strip_ansi(s):
    return re.sub(r"\x1b\[[0-9;]*m", "", s or "")


def save_attachments(result, dest, prefix):
    out = []
    for a in result.get("attachments", []):
        ctype = a.get("contentType", "")
        ext = {"video": ".webm", "trace": ".zip", "screenshot": ".png"}.get(a["name"]) or (
            "" if Path(a["name"]).suffix else
            {"image/png": ".png", "image/jpeg": ".jpg", "video/webm": ".webm", "application/json": ".json"}.get(ctype)
            or (".md" if a["name"] == "error-context" else ".txt" if ctype.startswith("text/") else ""))
        safe = re.sub(r"[^\w.-]+", "_", a["name"]).strip("_") or "attachment"  # names may hold s3://…/#file paths
        target = dest / f"{prefix}{safe}{ext}"
        i = 1
        while target.exists():
            target = dest / f"{prefix}{safe}-{i}{ext}"; i += 1
        if a.get("path") and Path(a["path"]).exists():
            shutil.copyfile(a["path"], target)
        elif "body" in a:  # an empty body is evidence too (e.g. a 0-byte output file)
            target.write_bytes(base64.b64decode(a["body"] or ""))
        else:
            continue
        out.append({"name": a["name"], "file": target.name, "attempt": prefix.rstrip("-") or "final"})
    return out


def shrink(path):
    """Keep files under the Pages limit: re-encode big videos with ffmpeg, else mark as local-only."""
    if path.stat().st_size <= MAX_BYTES:
        return True
    if path.suffix == ".webm" and shutil.which("ffmpeg"):
        tmp = path.with_suffix(".small.webm")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-b:v", "300k", str(tmp)], check=False)
        if tmp.exists() and tmp.stat().st_size <= MAX_BYTES:
            tmp.replace(path)
            return True
        tmp.unlink(missing_ok=True)
    return False


def collect(run_dir, cases_path, meta_path=None, only=None):
    run = Path(run_dir)
    latest = {}  # TC id -> (title, test, report name) from the newest report that ran it
    for f in sorted(run.glob("pw-report*.json"), key=lambda f: f.stat().st_mtime):
        for title, t in tests(json.loads(f.read_text())):
            if m := TC_ID.match(title):
                latest[m[1]] = (title, t, f.name)
    all_cases = json.loads(Path(cases_path).read_text())["cases"]
    cases = {c["id"]: c for c in all_cases if not c.get("obsolete")}
    if only:
        # an applied stamp also lists the cases it made obsolete: nothing to run for them
        obsolete = {c["id"] for c in all_cases if c.get("obsolete")}
        if set(only) & obsolete:
            print(f"--only: skipping obsolete {sorted(set(only) & obsolete)}")
        only = [x for x in only if x not in obsolete]
        unknown = sorted(set(only) - set(cases))
        if unknown:
            sys.exit(f"--only: not in cases.json: {unknown}")
        cases = {k: v for k, v in cases.items() if k in only}
        latest = {k: v for k, v in latest.items() if k in only}
    ev_root = run / "report" / "evidence"
    shutil.rmtree(ev_root, ignore_errors=True)  # re-collect = fresh copy; stale or duplicated files never survive
    ev_root.mkdir(parents=True, exist_ok=True)
    out = {}
    for tc, (title, t, pw) in latest.items():
        results = t.get("results", [])
        final = results[-1] if results else {}
        status = STATUS.get(t["status"], "NG")
        dest = ev_root / tc
        dest.mkdir(exist_ok=True)
        evidence = []
        if status == "Flaky" and len(results) > 1:
            evidence += save_attachments(results[0], dest, "attempt1-")
        evidence += save_attachments(final, dest, "")
        for e in evidence:
            if not shrink(dest / e["file"]):
                (dest / e["file"]).unlink()
                e["file"], e["local_only"] = None, True
        steps = dict(step_titles(final.get("steps")))
        expected = cases.get(tc, {}).get("expected", [])
        if isinstance(expected, str):
            expected = [x.lstrip("- ").strip() for x in expected.split("\n") if x.strip()]
        exps = [{"text": x, "status": ("fail" if steps[f"EXP: {x}"] else "pass") if f"EXP: {x}" in steps else "not asserted"}
                for x in expected]
        reason = ""
        if status == "Not test":
            reason = next((a.get("description", "") for a in t.get("annotations", []) if a["type"] == "not-test"), "skipped")
        missing = [e["text"] for e in exps if e["status"] == "not asserted"]
        small = str(cases.get(tc, {}).get("small", "")).strip()
        if small and title.strip() != f"{tc} {small}":  # wrong TC id on a test = its result belongs to another case
            status, reason = "Not test", f"test title does not match the case (expected '{tc} {small}')"
        if status == "OK" and missing:
            status, reason = "Not test", "expectation not asserted: " + " / ".join(missing)
        err = strip_ansi((final.get("error") or {}).get("message", ""))
        failed = [e["text"] for e in exps if e["status"] == "fail"]
        detail = " / ".join(l.strip() for l in err.splitlines() if re.match(r"\s*(Expected|Received)\b", l))[:300]
        out[tc] = {"id": tc, "title": title, "status": status, "reason": reason, "actual": err[:2000], "pass": pw,
                   "assumption": bool(cases.get(tc, {}).get("assumption")),
                   "expectations": exps, "evidence": evidence,
                   "note": reason or (f"NG: {failed[0]} — {detail}" if failed and detail else f"NG: {failed[0]}" if failed
                                      else err.splitlines()[0][:200] if err else "")}
    for tc, c in cases.items():
        out.setdefault(tc, {"id": tc, "title": c.get("small", ""), "status": "Not test", "reason": "no automated test",
                            "actual": "", "expectations": [], "evidence": [], "note": "no automated test"})
    meta = json.loads(Path(meta_path).read_text()) if meta_path else {}
    order = list(cases) + [k for k in out if k not in cases]
    res = {**meta, **({"only": sorted(only)} if only else {}), "cases": [out[k] for k in order]}
    (run / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    counts = {}
    for c in res["cases"]:
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    print(json.dumps(counts))
    print(f"results:  {(run / 'results.json').resolve()}")
    print(f"evidence: {ev_root.resolve()}/<TC id>/")


def verdicts(run_dir, verdicts_paths):
    """Apply {"cases":[{"id","verdict","reason"}]} from the expectation-verifier agent(s): unconfirmed OK/Flaky -> Pending.
    Several files = one per verifier when the cases were split between agents, or one per re-run pass.
    Deterministic on purpose — the session that ran the tests never edits verdicts by hand."""
    run = Path(run_dir)
    res = json.loads((run / "results.json").read_text())
    paths = [verdicts_paths] if isinstance(verdicts_paths, (str, Path)) else list(verdicts_paths)
    paths.sort(key=lambda p: Path(p).stat().st_mtime)  # a later verifier (a re-run pass) wins
    by_id = {}
    for path in paths:
        text = Path(path).read_text()
        data = json.loads(text[text.index("{"): text.rindex("}") + 1])  # tolerate prose around the JSON
        by_id.update({v["id"]: (v, Path(path).stat().st_mtime) for v in data["cases"]})
    checked = changed = 0
    missing = []
    for c in res["cases"]:
        if c["status"] not in ("OK", "Flaky"):
            continue
        v, at = by_id.get(c["id"], (None, 0))
        src = run / c["pass"] if c.get("pass") else None
        if v is None or (src and src.exists() and at < src.stat().st_mtime):  # judged older evidence than this result
            missing.append(c["id"]); continue
        checked += 1
        c["verified"] = v["verdict"]
        if v["verdict"] != "confirmed":
            c["status"], c["reason"] = "Pending", f"verifier: {v.get('reason', '')}"
            c["note"] = c["reason"][:300]
            changed += 1
    for c in res["cases"]:  # an OK the verifier never looked at is not trusted either
        if c["id"] in missing:
            c["status"], c["reason"], c["note"] = "Pending", "verifier: not checked", "verifier: not checked"
    res["verifier"] = {"checked": checked, "pending": changed + len(missing), "files": [str(Path(x).resolve()) for x in paths]}
    (run / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps({"checked": checked, "to_pending": changed, "not_checked": missing}))
    print(f"results:  {(run / 'results.json').resolve()}")


CSS = """
:root{--bg:#fff;--fg:#1d1d1f;--mut:#6e6e73;--line:#e5e5ea;--ok:#1a7f37;--ng:#cf222e;--fl:#9a6700;--nt:#6e6e73;--pd:#8250df;--link:#0969da}
@media (prefers-color-scheme:dark){:root{--bg:#111;--fg:#eee;--mut:#9a9a9f;--line:#2c2c2e;--link:#6cb6ff;--ok:#3fb950;--ng:#ff7b72;--fl:#d29922;--pd:#bc8cff}}
a{color:var(--link)}body{overflow-wrap:anywhere}table#t td:first-child{white-space:nowrap;font:12px ui-monospace,Menlo,monospace}
table#t :is(td,th):nth-child(3){white-space:nowrap}table#t td:nth-child(2){min-width:240px;width:45%}.tcw{overflow-x:auto}details pre{overflow-wrap:anywhere}.hint{color:var(--mut);font-size:12px;font-weight:400}
details.evd{margin:6px 0;padding:6px 10px}details.evd pre{max-height:420px}.evl{margin-top:8px}
.tw{overflow:auto;max-height:420px}table.db{font:12px/1.4 ui-monospace,Menlo,monospace}table.db th{position:sticky;top:0;background:var(--bg)}
body{background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,-apple-system,"Hiragino Sans",sans-serif;margin:0 auto;max-width:1100px;padding:16px}
h1{font-size:20px;margin:0 0 4px}.meta{color:var(--mut);margin-bottom:16px}
.tiles{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px}.tile{border:1px solid var(--line);border-radius:8px;padding:8px 14px;min-width:80px}
.tile b{display:block;font-size:22px}table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
.s{font-weight:600}.OK{color:var(--ok)}.NG{color:var(--ng)}.Flaky{color:var(--fl)}.Not.test,.Nottest{color:var(--nt)}.Pending{color:var(--pd)}
details{border:1px solid var(--line);border-radius:8px;margin:8px 0;padding:8px 12px}summary{cursor:pointer}
details[id]{border:2px solid transparent;padding:7px 11px;scroll-margin-top:12px}details[id].focus{border-color:var(--link);box-shadow:0 0 0 3px color-mix(in srgb,var(--link) 25%,transparent)}
details[id][open]>summary{font-weight:600;border-bottom:1px solid var(--line);padding-bottom:6px;margin-bottom:6px}
pre{white-space:pre-wrap;background:rgba(127,127,127,.08);padding:8px;border-radius:6px;overflow:auto;max-height:320px}
video,img{max-width:100%;max-height:600px;border:1px solid var(--line);border-radius:6px}.ev{display:flex;gap:12px;flex-wrap:wrap}
table#t td:nth-child(4){min-width:84px}img.thumb{width:80px;max-width:none;height:120px;object-fit:cover;object-position:top;display:block}.vid{font-size:11px;color:var(--mut);white-space:nowrap}
input{padding:6px 8px;width:100%;max-width:320px;margin-bottom:8px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg)}
.bar{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}.chips{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px}
.chip{border:1px solid var(--line);border-radius:999px;padding:4px 12px;background:var(--bg);color:var(--fg);font:inherit;cursor:pointer}
.chip[aria-pressed=true]{border-color:var(--link);background:color-mix(in srgb,var(--link) 14%,var(--bg))}.chip:disabled{opacity:.45;cursor:default}
"""

# Status chips (several = any of them) and search (every word, anywhere in id / case / note / reason / Expected) filter
# the table and the details together; the URL keeps the filter so a filtered link can be shared.
# Runs right after the table, so it works while the (large) details section is still loading.
FILTER_JS = """
const q=document.getElementById('q'),qn=document.getElementById('qn'),chips=[...document.querySelectorAll('.chip')],picked=new Set();
const norm=s=>s.normalize('NFKC').toLowerCase().replace(/\\s+/g,' ');
const rows=[...document.getElementById('t').tBodies[0].rows].map(r=>({r,id:r.cells[0].textContent.trim(),s:r.dataset.s,text:norm(r.dataset.q||r.textContent)}));
const apply=()=>{const words=norm(q.value).split(' ').filter(Boolean);let n=0;
for(const x of rows){const show=(!picked.size||picked.has(x.s))&&words.every(w=>x.text.includes(w));x.r.hidden=!show;n+=show;
const d=document.getElementById(x.id);if(d)d.hidden=!show}
for(const c of chips)c.setAttribute('aria-pressed',c.dataset.s?picked.has(c.dataset.s):!picked.size);
qn.textContent=picked.size||words.length?(n?`${n} of ${rows.length} cases`:'No case matches'):'';
try{const u=new URL(location.href);picked.size?u.searchParams.set('status',[...picked].join(',')):u.searchParams.delete('status');
q.value.trim()?u.searchParams.set('q',q.value.trim()):u.searchParams.delete('q');history.replaceState(history.state,'',u)}catch(e){}};
const p=new URLSearchParams(location.search);for(const s of(p.get('status')||'').split(',').filter(Boolean))picked.add(s);if(p.has('q'))q.value=p.get('q');
for(const c of chips)c.onclick=()=>{const s=c.dataset.s;if(!s)picked.clear();else if(picked.has(s))picked.delete(s);else picked.add(s);apply()};
q.addEventListener('input',apply);apply();document.addEventListener('DOMContentLoaded',apply);
"""


def short(s, n=140):
    s = str(s or '')
    return s if len(s) <= n else s[:n].rstrip() + '…'


def esc(s):
    return html.escape(str(s or ""))


INLINE_MAX = 200 * 1024  # text evidence up to this size is embedded in the page (no download needed)


def db_table(data):
    """{"sql", "params", "rows"} snapshot -> HTML table."""
    rows = data.get("rows") or []
    if not rows:
        return f"<pre>{esc(data.get('sql'))}</pre><p>(no rows)</p>"
    cols = list(rows[0].keys())
    head = "".join(f"<th>{esc(c)}</th>" for c in cols)
    body = "".join("<tr>" + "".join(f"<td>{esc(r.get(c))}</td>" for c in cols) + "</tr>" for r in rows)
    return f"<pre>{esc(data.get('sql'))}</pre><div class=tw><table class=db><tr>{head}</tr>{body}</table></div>"


def evidence_html(tc, ev, root=None):
    media, texts, links = [], [], []
    for e in ev:
        label = f"{e['name']} ({e['attempt']})"
        if not e.get("file"):
            links.append(f"<span>{esc(label)}: too large, kept locally</span>"); continue
        src = f"evidence/{quote(tc)}/{quote(e['file'])}"
        path = root / "evidence" / tc / e["file"] if root else None
        if e["file"].endswith(".webm"):
            media.append(f"<div><div>{esc(label)}</div><video controls preload=none src='{src}'></video></div>")
        elif e["file"].endswith(".png"):
            media.append(f"<div><div>{esc(label)}</div><a href='{src}' target=_blank><img loading=lazy src='{src}'></a></div>")
        elif e["file"].endswith(".zip"):
            links.append(f"<a href='{src}' download>{esc(label)} ⬇</a> <span class=hint>open with <code>npx playwright show-trace</code></span>")
        elif path and path.exists() and path.stat().st_size <= INLINE_MAX:
            text = path.read_text(encoding="utf-8", errors="replace")
            content = f"<pre>{esc(text) if text else '(empty file — 0 bytes)'}</pre>"
            if e["file"].endswith(".json"):
                try:
                    data = json.loads(text)
                    content = db_table(data) if isinstance(data, dict) and "rows" in data else f"<pre>{esc(json.dumps(data, ensure_ascii=False, indent=1))}</pre>"
                except ValueError:
                    pass
            texts.append(f"<details class=evd><summary>{esc(label)} <a href='{src}' target=_blank class=hint>raw ↗</a></summary>{content}</details>")
        else:
            links.append(f"<a href='{src}' target=_blank>{esc(label)} ↗</a>")
    return (f"<div class=ev>{''.join(media)}</div>" if media else "") + "".join(texts) + (
        f"<div class=evl>{' · '.join(links)}</div>" if links else "")


def report(run_dir, trace_path=None):
    run = Path(run_dir)
    res = json.loads((run / "results.json").read_text())
    cases = res["cases"]
    counts = {k: sum(c["status"] == k for c in cases) for k in ("OK", "NG", "Flaky", "Pending", "Not test")}
    tiles = "".join(f"<div class=tile><span class='s {k.replace(' ', '')}'>{k}</span><b>{v}</b></div>" for k, v in counts.items())
    chips = f"<button type=button class=chip data-s=''>All <b>{len(cases)}</b></button>" + "".join(
        f"<button type=button class=chip data-s='{k}'{'' if v else ' disabled'}><span class='s {k.replace(' ', '')}'>{k}</span> <b>{v}</b></button>"
        for k, v in counts.items())
    rows, details = [], []
    for c in cases:
        cls = c["status"].replace(" ", "")
        # final-screen thumbnail in the table, so UI evidence is visible without opening each case
        files = [e["file"] for e in c["evidence"] if e.get("file")]
        pngs = [f for f in files if f.endswith(".png") and not f.startswith("attempt1-")]
        shot = next((f for f in reversed(pngs) if f.startswith("screenshot")), pngs[-1] if pngs else None)  # final screen first
        thumb = (f"<a href='#{esc(c['id'])}'><img class=thumb loading=lazy src='evidence/{quote(c['id'])}/{quote(shot)}' alt=''></a>" if shot else "") + (
            "<span class=vid>▶ video</span>" if any(f.endswith(".webm") for f in files) else "")
        # search the full note and every Expected line, not only the shortened text the table shows
        find = " ".join(x for x in (c["id"], c["title"], c["status"], c.get("note"), c.get("reason"), *(e["text"] for e in c["expectations"])) if x)
        rows.append(f"<tr data-s='{esc(c['status'])}' data-q='{esc(find)}'><td><a href='#{esc(c['id'])}'>{esc(c['id'])}</a></td><td>{esc(c['title'].removeprefix(c['id']).strip())}</td>"
                    f"<td class='s {cls}'>{esc(c['status'])}</td><td>{thumb}</td><td title='{esc(c.get('note'))}'>{esc(short(c.get('note')))}</td></tr>")
        exps = "".join(f"<li class='{'OK' if e['status'] == 'pass' else 'NG' if e['status'] == 'fail' else 'Nottest'}'>"
                       f"{esc(e['status'])}: {esc(e['text'])}</li>" for e in c["expectations"])
        details.append(f"<details id='{esc(c['id'])}'{' open' if c['status'] in ('NG', 'Flaky') else ''}><summary><span class='s {cls}'>{esc(c['status'])}</span> "
                       f"{esc(c['id'])} — {esc(c['title'].removeprefix(c['id']).strip())}</summary><h4>Expected</h4><ul>{exps or '<li>-</li>'}</ul>"
                       + (f"<h4>Reason</h4><p>{esc(c['reason'])}</p>" if c.get("reason") else "")
                       + (f"<h4>Actual</h4><pre>{esc(c['actual'])}</pre>" if c.get("actual") else "")
                       + f"<h4>Evidence</h4>{evidence_html(c['id'], c['evidence'], run / 'report')}</details>")
    cov = ""
    if trace_path and Path(trace_path).exists():
        items = json.loads(Path(trace_path).read_text())["items"]
        if res.get("only"):  # a subset run speaks only for the spec items its cases trace to
            items = [i for i in items if set(i.get("tc") or []) & set(res["only"])]
        by_id = {c["id"]: c for c in cases}
        no_tc = [i for i in items if not i.get("tc")]
        all_nt = [i for i in items if i.get("tc") and all(by_id.get(t, {}).get("status", "Not test") == "Not test" for t in i["tc"])]
        assumed = [i for i in items if i.get("assumption_only") or (
            i.get("tc") and all(by_id.get(t, {}).get("assumption") for t in i["tc"]))]
        li = lambda xs: "".join(f"<li>{esc(i['id'])} {esc(i.get('title'))}</li>" for i in xs) or "<li>none</li>"
        scope = f" (subset run: {len(res['only'])} cases)" if res.get("only") else ""
        cov = (f"<h2>Spec coverage{scope}</h2><p>{len(items) - len(no_tc)}/{len(items)} spec items have test cases.</p>"
               f"<details><summary>No test case ({len(no_tc)})</summary><ul>{li(no_tc)}</ul></details>"
               f"<details><summary>Covered only by assumption-based cases ({len(assumed)})</summary><ul>{li(assumed)}</ul></details>"
               f"<details><summary>All cases Not test ({len(all_nt)})</summary><ul>{li(all_nt)}</ul></details>")
    fp = run / "fix-plan.md"
    plan = f"<h2>Fix plan</h2><pre>{esc(fp.read_text(encoding='utf-8'))}</pre>" if fp.exists() else ""
    commits = ", ".join(f"{k} {v}" for k, v in (res.get("commits") or {}).items())
    meta = " · ".join(x for x in (f"Round {res['round']}" if res.get("round") else "", f"DB dump {res['dump_date']}" if res.get("dump_date") else "",
                                  commits, res.get("run", run.name), ", ".join(res.get("settings") or [])) if x)
    page = f"""<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>{esc(res.get('feature', 'QA'))} report</title><style>{CSS}</style></head><body>
<h1>{esc(res.get('feature', 'QA run'))}</h1><div class=meta>{esc(meta)}</div><div class=tiles>{tiles}</div>{cov}
<h2>Cases</h2><div class=bar><input id=q type=search autocomplete=off placeholder="Search id / case / note / expected"><span id=qn class=hint></span></div>
<div class=chips role=group aria-label="Filter by result">{chips}</div><div class=tcw><table id=t><thead><tr><th>ID</th><th>Case</th><th>Result</th><th>Screen</th><th>Note</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div><script>{FILTER_JS}</script>{plan}<h2>Details</h2>{''.join(details)}
<script>// only the case in focus (clicked id / summary, or the URL hash) gets the border
const focusCase=d=>{{for(const x of document.querySelectorAll('details[id].focus'))x.classList.remove('focus');d&&d.classList.add('focus')}};
const openHash=()=>{{const d=document.getElementById(decodeURIComponent(location.hash.slice(1)));if(d&&d.tagName==='DETAILS'){{d.open=true;focusCase(d);requestAnimationFrame(()=>d.scrollIntoView({{block:'start'}}))}}}};
document.addEventListener('click',e=>{{const a=e.target.closest('a[href^="#"]');if(a){{e.preventDefault();history.pushState(null,'',a.getAttribute('href'));return openHash()}}
const d=e.target.closest('details[id]');if(d)focusCase(d)}});
addEventListener('popstate',openHash);openHash()</script>
</body></html>"""
    (run / "report").mkdir(exist_ok=True)
    (run / "report" / "index.html").write_text(page, encoding="utf-8")
    print(f"report:   {(run / 'report' / 'index.html').resolve()}")


def main(argv=None):
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect"); c.add_argument("run_dir"); c.add_argument("cases"); c.add_argument("--meta")
    c.add_argument("--only", help="comma-separated TC ids: a subset run")
    r = sub.add_parser("report"); r.add_argument("run_dir"); r.add_argument("--trace")
    v = sub.add_parser("verdicts"); v.add_argument("run_dir"); v.add_argument("verdicts", nargs="+")
    a = p.parse_args(argv)
    if a.cmd == "collect":
        collect(a.run_dir, a.cases, a.meta, [x.strip() for x in a.only.split(",") if x.strip()] if a.only else None)
    elif a.cmd == "report":
        report(a.run_dir, a.trace)
    else:
        verdicts(a.run_dir, a.verdicts)


if __name__ == "__main__":
    main()
