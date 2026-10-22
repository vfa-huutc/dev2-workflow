# /// script
# requires-python = ">=3.10"
# dependencies = ["openpyxl>=3.1"]
# ///
"""Flow state of one feature: the only writer of status.json, per-run review/deploy state, and qa-flow's next step.

  uv run status.py set  <WS>/qa/<feature> <step> [<waiting_on>] [key=value …]
  uv run status.py put  <WS>/qa/<feature> key=value …            keys only, the step stays (e.g. code=<ticket>)
  uv run status.py run  <run_dir> reviewed | deployed <url>
  uv run status.py next <WS>/qa/<feature>                     -> JSON {"next", "why", "facts"}

set   merges into status.json: checks step / waiting_on against STATES, keeps every other key (imported, answers, …),
      stamps since = now and appends {step, waiting_on, since} to history. key= removes a key; true / false / null
      and [...] / {...} are stored as JSON, everything else as text (version=1.10 stays "1.10").
run   records in <run>/state.json that the dev reviewed the local preview / the report was deployed, bound to the
      results it saw (sha256 of results.json): a re-collect (a re-run pass) needs a new review and deploy. When
      status.json points at this run ("run"), the feature follows: reviewed -> test-run/reviewed, deployed -> done
      (and code mode ends).
Code mode (qa-flow --code, status key "code" = the ticket): approved cases go to spec-to-code before the full run.
next  reads status.json and the files, so it also sees what a step pointer cannot: answers in QA_<feature>.xlsx not
      processed yet (answer differs from the one recorded in qa.json; no answer recorded → only a question not Closed
      counts, so features from before answers were recorded are not re-processed), spec-diff / qa-answers files not applied,
      applied stamps newer than audit.md (partial audit), and the newest full run's verifier / review / deploy state
      and fix plan.
"""
import datetime, hashlib, json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contracts import atomic_write_json, RESOLVED_QUESTIONS  # noqa: E402
from qa_xlsx import rows as qa_rows  # noqa: E402

STATES = {  # step -> the waiting_on values it may have
    "spec-analyze": ("", "screenshots"),
    "qa-questions": ("client answers", "testcase-gen"),
    "spec-diff": ("screenshots", "testcase-gen"),
    "testcase-gen": ("testcase-audit",),
    "testcase-audit": ("dev approval", "approved"),
    "spec-to-code": ("in progress", "commit", "committed"),  # code mode only
    "test-run": ("local report review", "reviewed"),
    "done": ("",),
}
PASS_CAUSES = ("test script", "evidence gap", "environment")  # fix-plan rows a re-run pass fixes
STAMP = "Status: applied"
TC = re.compile(r"TC-[A-Za-z0-9_-]+?-\d{4}")


def now():
    return datetime.datetime.now().astimezone()


def load(p):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save(p, data):
    atomic_write_json(p, data)  # creates the folder: qa-flow --code may record the ticket before the first step


def feature_dir(run):
    """The feature a run belongs to: the nearest ancestor holding status.json or task.json (engine runs live in TASK/runs/)."""
    return next((p for p in run.parents if (p / "status.json").exists() or (p / "task.json").exists()), run.parent)


def merge(st, pairs):
    for kv in pairs:
        k, _, v = kv.partition("=")
        if k in ("step", "waiting_on", "since", "history"):
            sys.exit(f"{k} is set by status.py itself")
        if v == "":
            st.pop(k, None)
            continue
        try:  # numbers stay text: version=1.10 must not become 1.1
            st[k] = json.loads(v) if v in ("true", "false", "null") or v[0] in "[{" else v
        except ValueError:
            st[k] = v


def put(feature, pairs):
    p = Path(feature) / "status.json"
    st = load(p)
    merge(st, pairs)
    save(p, st)
    print(json.dumps({k: v for k, v in st.items() if k != "history"}, ensure_ascii=False))
    print(f"status:   {p.resolve()}")


def set_status(feature, step, waiting="", pairs=()):
    if waiting not in STATES.get(step, ()):
        sys.exit(f"not a flow state: {step!r} / {waiting!r} — one of {json.dumps(STATES)}")
    p = Path(feature) / "status.json"
    st = load(p)
    merge(st, pairs)
    t = now().isoformat(timespec="seconds")
    st.update(step=step, waiting_on=waiting, since=t)
    st["history"] = [*st.get("history", []), {"step": step, "waiting_on": waiting, "since": t}]
    save(p, st)
    print(json.dumps({k: v for k, v in st.items() if k != "history"}, ensure_ascii=False))
    print(f"status:   {p.resolve()}")


def results_sha(run):
    return hashlib.sha256((run / "results.json").read_bytes()).hexdigest()


def run_mark(run, what, url=None):
    run = Path(run).resolve()
    if not (run / "results.json").exists():
        sys.exit(f"no results.json in {run}: collect first")
    if what == "deployed" and not url:
        sys.exit("deployed needs the report URL")
    if what == "deployed" and load(run / "results.json").get("only"):
        sys.exit("a subset run is never deployed")
    feature = feature_dir(run)
    if what == "deployed":
        if not run_facts(run)["verified"]:
            sys.exit("OK/Flaky results without applied verdicts: apply the verifier packets before deploying")
        if (feature / "task.json").exists():  # an engine task publishes only what the engine has accepted
            from workflow import Workflow
            action = Workflow(feature).resume()["next_action"]
            if action not in ("close_local", "done_local"):
                sys.exit(f"engine task is not complete (next_action {action}): resolve it through qa-flow before publishing")
    p = run / "state.json"
    st = load(p)
    st[what] = {"results": results_sha(run), "at": now().isoformat(timespec="seconds"), **({"url": url} if url else {})}
    save(p, st)
    print(f"state:    {p}")
    cur = load(feature / "status.json")
    if cur.get("run") not in (run.name, run.relative_to(feature).as_posix()):  # an older run re-published: the feature's status is about another run
        return
    if what == "reviewed" and cur.get("step") == "test-run":
        set_status(feature, "test-run", "reviewed")
    elif what == "deployed":
        set_status(feature, "done", "", [f"report_url={url}", "code=", "code_module="])  # the next cycle asks for --code again


def first_line(p):
    return next((l for l in p.read_text(encoding="utf-8").splitlines() if l.strip()), "")


def run_facts(run, status=None):
    res, st, sha = load(run / "results.json"), load(run / "state.json"), results_sha(run)
    status = status or {}
    if not (run / "state.json").exists() and status.get("run", run.name) == run.name:
        # runs from before state.json: the old status said reviewed / deployed for the whole feature
        if status.get("waiting_on") == "reviewed" or status.get("step") == "done":
            st["reviewed"] = {"results": sha}
        if status.get("step") == "done" and status.get("report_url"):
            st["deployed"] = {"results": sha, "url": status["report_url"]}
    counts = {}
    for c in res["cases"]:
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    causes, pass_ids = {}, []
    fp = run / "fix-plan.md"
    for line in fp.read_text(encoding="utf-8").splitlines() if fp.exists() else []:
        cells = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and TC.fullmatch(cells[0]):
            causes[cells[2]] = causes.get(cells[2], 0) + 1
            if cells[2] in PASS_CAUSES:
                pass_ids.append(cells[0])
    dep = st.get("deployed")
    return {"run": run.name, "path": str(run.resolve()), "counts": counts,
            "verified": "verifier" in res or not (counts.get("OK") or counts.get("Flaky")),
            "reviewed": st.get("reviewed", {}).get("results") == sha,
            "deployed": {"url": dep["url"], "current": dep["results"] == sha} if dep else None,
            "fix_plan": causes, "pass_ids": pass_ids}


def facts(feature):
    f = Path(feature)
    st = load(f / "status.json")
    since = st.get("since")
    days = (now() - datetime.datetime.fromisoformat(since).astimezone()).days if since else None
    qa = {(q.get("no") or q.get("id")): q for q in load(f / "qa.json").get("questions", [])}  # engine qa.json carries id
    xlsx = next(iter(sorted(f.glob("QA_*.xlsx"))), None)
    def new_answer(r):  # an answer qa.json does not hold yet = not processed
        q, a = qa.get(r["no"], {}), str(r["answer"]).strip()
        if "answer" not in q:  # features from before answers were recorded: Closed = already processed
            return bool(a) and q.get("status") != "Closed"
        return bool(a) and a != str(q["answer"]).strip()
    new = [r["no"] for r in (qa_rows(xlsx) if xlsx else []) if new_answer(r)]
    unapplied, stamped = [], []
    for p in sorted([*f.glob("spec-diff-*.md"), *f.glob("qa-answers-*.md")]):
        (stamped if first_line(p).startswith(STAMP) else unapplied).append(p)
    audit = f / "audit.md"
    after = [p for p in stamped if audit.exists() and p.stat().st_mtime > audit.stat().st_mtime]
    analysis = f / "analysis.md"
    full = [r for r in sorted(f.glob("run-*")) if (r / "results.json").exists() and not load(r / "results.json").get("only")]
    return {
        "status": {"step": st.get("step"), "waiting_on": st.get("waiting_on"), "since": since, "days": days,
                   "engine": (f / "task.json").exists(),
                   **{k: st[k] for k in ("code", "imported", "run", "preview", "report_url", "notes") if k in st}},
        "open_questions": [n for n, q in qa.items() if q.get("status", "Open") not in RESOLVED_QUESTIONS],  # same rule as the engine
        "answers_new": new,
        "unapplied": [p.name for p in unapplied],
        "audit": {"exists": audit.exists(), "partial": sorted({i for p in after for i in TC.findall(first_line(p))})},
        "visuals_missing": analysis.read_text(encoding="utf-8").count("image: missing") if analysis.exists() else 0,
        "run": run_facts(full[-1], st) if full else None,
    }


def route(x):
    s = x["status"]
    step, wait = s["step"], s["waiting_on"] or ""
    if not step and s.get("engine"):
        return "engine", "task.json present: follow `workflow_cli.py resume`" + ("; code mode is on" if s.get("code") else "")
    if not step:
        return "spec-analyze", "no status yet: start with spec-analyze (or import the team's test cases via testcase-gen)"
    if wait == "screenshots":
        return "screenshots", f"{step} waits for screenshots ({x['visuals_missing']} visuals missing)"
    if x["answers_new"]:  # answers can come back at any step
        return "qa-questions:answers", "answers not processed yet: " + ", ".join(x["answers_new"])
    if x["unapplied"]:
        return "testcase-gen", "apply " + ", ".join(x["unapplied"])
    if step == "spec-analyze":
        return "qa-questions:ask", "analysis done"
    if wait == "client answers":
        return "client-answers", f"{len(x['open_questions'])} questions open" + (
            f", waiting {s['days']} days" if s["days"] is not None else "")
    if wait == "testcase-gen":
        return "testcase-gen", "generate / update the cases"
    if step == "testcase-gen":
        scope = (f"partial audit: {', '.join(x['audit']['partial'])}" if x["audit"]["partial"]
                 else "full audit" if not x["audit"]["exists"] else "audit (cases changed since audit.md)")
        return "testcase-audit", scope + ("; imported set: ask whether to audit" if s.get("imported") else "")
    if wait == "dev approval":
        return "audit-approval", "the dev approves the audit fixes"
    if step == "testcase-audit" and s.get("code"):  # code mode: the app follows the approved cases before the run
        return "spec-to-code", f"cases approved: implement the change (ticket {s['code']})"
    if wait == "in progress":
        return "spec-to-code", "spec-to-code did not finish: continue it"
    if wait == "commit":
        return "code-commit", "code handed off uncommitted: the dev commits it (or runs on the uncommitted tree)"
    r = x["run"]
    if step in ("testcase-audit", "spec-to-code") or not r:  # approved cases (and code): a new full run
        return "test-run", "approved cases, full run"
    if not r["verified"]:
        return "verifier", f"{r['run']}: OKs not checked by the expectation-verifier"
    if not r["reviewed"]:
        return "preview-review", f"{r['run']}: the dev has not reviewed the local report of these results"
    if not (r["deployed"] or {}).get("current"):
        return "report-deploy", f"{r['run']} reviewed, not published"
    return "done", f"{r['run']} published: {r['deployed']['url']}" + (
        f"; a re-run pass can fix {len(r['pass_ids'])} fix-plan rows" if r["pass_ids"] else "")


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    if len(a) >= 3 and a[0] == "set":
        rest = a[3:]
        waiting = rest.pop(0) if rest and "=" not in rest[0] else ""
        set_status(a[1], a[2], waiting, rest)
    elif len(a) >= 3 and a[0] == "put":
        put(a[1], a[2:])
    elif len(a) in (3, 4) and a[0] == "run" and a[2] in ("reviewed", "deployed"):
        run_mark(a[1], a[2], a[3] if len(a) == 4 else None)
    elif len(a) == 2 and a[0] == "next":
        x = facts(a[1])
        nxt, why = route(x)
        print(json.dumps({"next": nxt, "why": why, "facts": x}, ensure_ascii=False, indent=1))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
