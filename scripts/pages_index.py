# /// script
# requires-python = ">=3.10"
# ///
"""runs.html of a project's report site: every deployed run, newest first, grouped by feature. Production serves the
latest deployed report with this page next to it (linked from its header as "All reports").

  uv run pages_index.py <deployments.json> <out_dir> <pages_project>     -> <out_dir>/runs.html

deployments.json = `wrangler pages deployment list --project-name P --environment preview --json` (newest first).
Each run is a preview branch <feature>-run-YYYYMMDD-HHMM[SS]; the newest deployment of a branch is linked by its own
deployment URL (branch aliases are cut to 28 characters by Pages, so they are not reliable for long feature names).
The probe branch (access-check) and branches that are not runs are left out.
"""
import datetime, html, json, re, sys
from pathlib import Path

RUN = re.compile(r"^(?P<feature>.+)-run-(?P<date>\d{8})-(?P<time>\d{4}(?:\d{2})?)$")


def runs(deployments):
    seen, out = set(), []
    for d in deployments:  # newest first: the first deployment of a branch is its current one
        b = d.get("Branch") or ""
        m = RUN.match(b)
        if not m or b in seen or not d.get("Deployment"):
            continue
        seen.add(b)
        when = datetime.datetime.strptime(m["date"] + m["time"].ljust(6, "0"), "%Y%m%d%H%M%S")
        out.append({"feature": m["feature"], "run": f"run-{m['date']}-{m['time']}", "when": when, "url": d["Deployment"]})
    return sorted(out, key=lambda r: r["when"], reverse=True)


def page(items, project):
    esc = html.escape
    by = {}
    for r in items:
        by.setdefault(r["feature"], []).append(r)
    blocks = "".join(
        f"<section><h2>{esc(f)}</h2><ul>" + "".join(
            f"<li><a href='{esc(r['url'])}/'>{esc(r['run'])}</a> <span>{r['when']:%Y-%m-%d %H:%M}</span>"
            + (" <b>latest</b>" if i == 0 else "") + "</li>" for i, r in enumerate(rs)) + "</ul></section>"
        for f, rs in sorted(by.items(), key=lambda kv: kv[1][0]["when"], reverse=True))
    return f"""<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>{esc(project)} — QA reports</title><style>
:root{{--bg:#fff;--fg:#1d1d1f;--mut:#6e6e73;--line:#e5e5ea;--link:#0969da}}
@media (prefers-color-scheme:dark){{:root{{--bg:#111;--fg:#eee;--mut:#9a9a9f;--line:#2c2c2e;--link:#6cb6ff}}}}
body{{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,"Hiragino Sans",sans-serif;max-width:860px;margin:0 auto;padding:16px}}
a{{color:var(--link)}}h1{{font-size:20px}}h2{{font-size:16px;margin:20px 0 6px}}ul{{list-style:none;padding:0;margin:0}}
li{{padding:6px 0;border-bottom:1px solid var(--line)}}li span{{color:var(--mut);margin-left:8px}}li b{{font-size:12px;margin-left:8px}}
</style></head><body><h1>QA reports — {esc(project)}</h1>
{blocks or "<p>No report deployed yet.</p>"}</body></html>"""


def main(src, out_dir, project):
    items = runs(json.loads(Path(src).read_text()))
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    (out / "runs.html").write_text(page(items, project), encoding="utf-8")
    print(f"runs: {len(items)} -> {(out / 'runs.html').resolve()}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
