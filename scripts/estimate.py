# /// script
# requires-python = ">=3.10"
# ///
"""How long a test run will take, and what each speed-up would save — from this workspace's earlier runs.

  uv run estimate.py plan <WS>/qa/<feature> [--only TC-a,TC-b] [--gen <specs>/<feature>/cases.gen.ts] [--agents 4]
                          [--workers N] [--save <run_dir>]
  uv run estimate.py mark <run_dir> author|run|verify start|end [agents=<n>]

plan  counts the tests to write (no test yet), update (case text changed since cases.gen.ts was generated) and reuse,
      then estimates the three phases: writing tests (agent time), the Playwright pass, the expectation verifiers.
      Rates come from earlier runs in <WS>/qa/*/run-*/ and engine runs in <WS>/qa/*/runs/*/ (the feature's own when it
      has enough): Playwright time per
      test from pw-report*.json, writing and verifying from timing.json; a phase with no history uses the pilot
      figure and says so. --workers only when qa/profile.md says the tests are isolated per worker.
      --save writes the estimate into <run_dir>/timing.json, so mark can compare and later plans learn from it.
mark  stamps a phase start/end in <run_dir>/timing.json (agents = parallel authoring agents / verifier agents;
      verify start also records the cases per verifier and what the verifiers will read — cases, images, text and
      db-diff KB — as a cost proxy); end prints the actual time next to the estimate (run: also elapsed_seconds, for an
      engine run's meta.json; verify: also that read load).
"""
import argparse, datetime, json, math, statistics, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cases_ts import lines  # noqa: E402
from contracts import case_revision  # noqa: E402
from run_results import tests  # noqa: E402

# Pilot (RoboAdvisor contract-first-buy, 2026-10-22, 787 cases): 93 min of Playwright for 787 tests; each verifier
# group of ~25 cases took 4-9 min with its siblings running at the same time, so ~8/25 min per case. Writing tests
# was not timed.
PILOT = {"run_s": 7.1, "verify_case_min": 8.0 / 25, "author_min": 1.0}
MAX_AGENTS = 6        # agents dispatched at once: verifier waves and parallel authoring
GROUP, WAVE = 12, MAX_AGENTS   # cases per verifier agent; agents dispatched at once
LONG_S = 30           # a test this long is usually waiting on a client timeout


def fmt(m):
    m = round(m)
    return "<1 min" if m < 1 else f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d} min"


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def runs(feature):  # legacy qa/<feature>/run-* and engine TASK/runs/<run>
    return [*feature.glob("run-*"), *feature.glob("runs/*")]


def minutes(a, b):
    return (datetime.datetime.fromisoformat(b) - datetime.datetime.fromisoformat(a)).total_seconds() / 60


def classify(feature, only, gen_path):
    all_cases = json.loads((feature / "cases.json").read_text())["cases"]
    cases = [c for c in all_cases if not c.get("obsolete") and (not only or c["id"] in only)]
    gen = {}
    if gen_path and Path(gen_path).exists():
        t = Path(gen_path).read_text(encoding="utf-8")
        gen = json.loads(t[t.index("= {") + 2: t.index("};\n") + 1])
    tested = set()  # a case some earlier run had a test for
    for r in (x / "results.json" for x in runs(feature)):
        if r.is_file():
            tested |= {c["id"] for c in json.loads(r.read_text())["cases"]
                       if c.get("execution_reason", c.get("reason")) != "no automated test"}
    if not tested:
        tested = set(gen)
    out = {"write": [], "update": [], "reuse": []}
    for c in cases:
        g = gen.get(c["id"], {})
        changed = (g.get("case_revision") != case_revision(c) if "case_revision" in g else  # older cases.gen.ts: compare the text
                   g != {"title": f'{c["id"]} {str(c.get("small", "")).strip()}', "expected": lines(c.get("expected"))})
        if c["id"] not in tested:
            out["write"].append(c["id"])
        elif gen and changed:
            out["update"].append(c["id"])
        else:
            out["reuse"].append(c["id"])
    return cases, out, bool(gen)


def history(feature):
    qa = feature.parent
    mine = [f for r in runs(feature) for f in r.glob("pw-report*.json")]
    reports = mine if sum(1 for f in mine for _ in tests(json.loads(f.read_text()))) >= 20 else [
        f for x in qa.iterdir() if x.is_dir() for r in runs(x) for f in r.glob("pw-report*.json")]
    wall = n = total = retry = long_n = long_s = 0
    firsts = []
    for f in reports:
        r = json.loads(f.read_text())
        ts = [t for _, t in tests(r)]
        if not ts or not r.get("stats", {}).get("duration"):
            continue
        wall += r["stats"]["duration"] / 1000; n += len(ts)
        for t in ts:
            d = [x.get("duration", 0) / 1000 for x in t.get("results", [])]
            total += sum(d); retry += sum(d[1:])
            if d:
                firsts.append(d[0])
                if d[0] > LONG_S:
                    long_n += 1; long_s += d[0]
    h = {"reports": len(reports), "tests": n, "run_s": wall / n if n else None, "retry_share": retry / total if total else 0,
         "long_share": long_n / n if n else 0, "long_s": long_s / long_n if long_n else 0,
         "median_s": statistics.median(firsts) if firsts else 0, "author": [], "verify": []}
    ok = seen = 0
    for r in (x / "results.json" for x in runs(feature)):
        if not r.is_file():
            continue
        st = [c.get("execution_status", c["status"]) for c in json.loads(r.read_text())["cases"]]
        ok += sum(s in ("OK", "Flaky", "Pending") for s in st); seen += len(st)  # legacy Pending = an OK the verifier doubted
    h["ok_share"] = ok / seen if seen else 0.8
    for f in (r / "timing.json" for x in qa.iterdir() if x.is_dir() for r in runs(x)):
        if not f.is_file():
            continue
        t = json.loads(f.read_text())
        est = t.get("estimate", {}).get("tests", {})
        units = len(est.get("write", [])) + 0.5 * len(est.get("update", []))
        a = t.get("author", {})
        if a.get("start") and a.get("end") and units >= 5:
            h["author"].append(minutes(a["start"], a["end"]) * int(a.get("agents", 1)) / units)
        v = t.get("verify", {})
        if v.get("start") and v.get("end"):  # per case, so runs timed with another group size still teach this one
            waves = math.ceil(int(v.get("agents", 1)) / int(v.get("wave", 8)))  # timing without a wave size had 8-agent waves
            h["verify"].append(minutes(v["start"], v["end"]) / max(1, waves)
                               / int(v.get("group", 25)))  # timing without a group size had ~25-case groups
    return h


def plan(feature, only=None, gen=None, agents=4, workers=1, save=None):
    feature = Path(feature)
    agents = max(1, min(agents, MAX_AGENTS))
    cases, t, changes_known = classify(feature, set(only or []), gen)
    h = history(feature)
    n, units = len(cases), len(t["write"]) + 0.5 * len(t["update"])
    run_s = h["run_s"] or PILOT["run_s"]
    author_rate = statistics.median(h["author"]) if h["author"] else PILOT["author_min"]
    wave = (statistics.median(h["verify"]) if h["verify"] else PILOT["verify_case_min"]) * GROUP
    groups = math.ceil(n * h["ok_share"] / GROUP)
    est = {"cases": n, "tests": t,
           "author": {"min": units * author_rate, "agents": 1, "min_per_test": author_rate,
                      "src": f"{len(h['author'])} timed runs" if h["author"] else "rough default, writing was never timed yet"},
           "run": {"min": n * run_s / 60, "s_per_test": round(run_s, 1),
                   "src": f"{h['tests']} tests in {h['reports']} earlier reports" if h["run_s"] else "pilot default"},
           "verify": {"min": math.ceil(groups / WAVE) * wave if groups else 0, "agents": groups,
                      "src": f"{len(h['verify'])} timed runs" if h["verify"] else "pilot default"}}
    est["total_min"] = sum(est[k]["min"] for k in ("author", "run", "verify"))
    # each written test gets at least one dry run, and dry runs take turns on the one local stack
    dry = units * run_s / 60
    par = max(est["author"]["min"] / agents, dry) if agents > 1 else est["author"]["min"]
    long_n = round(n * h["long_share"])
    levers = {
        "parallel_authoring": {"agents": agents, "saves_min": est["author"]["min"] - par},
        "overlap": {"saves_min": min(len(t["reuse"]) * run_s / 60, par)},
        "long_waits": {"tests": long_n, "min": long_n * h["long_s"] / 60,
                       "saves_min": long_n * max(0, h["long_s"] - h["median_s"]) / 60},
        "retries_0": {"saves_min": est["run"]["min"] * h["retry_share"]},
        **({"workers": {"workers": workers, "saves_min": est["run"]["min"] * (1 - 1 / workers)}} if workers > 1 else {}),
    }
    est["levers"] = levers
    w, u, r = (len(t[k]) for k in ("write", "update", "reuse"))
    print(f"Estimate for {n} cases: ~{fmt(est['total_min'])}, plus DB restore and app start")
    print(f"  write tests  {w} new, {u} to update, {r} reused{'' if changes_known else ' (no cases.gen.ts: changes unknown)'}"
          f" ~{fmt(est['author']['min'])} with one agent ({author_rate:.1f} min/test, {est['author']['src']})")
    print(f"  run          ~{fmt(est['run']['min'])} ({run_s:.1f} s/test, {est['run']['src']})")
    print(f"  verify       {groups} verifier agents ~{fmt(est['verify']['min'])} ({est['verify']['src']})")
    print("Speed-ups (estimated saving):")
    print(f"  parallel authoring, {agents} agents: ~{fmt(levers['parallel_authoring']['saves_min'])}"
          f" (dry runs take turns on the stack: ~{fmt(dry)} of them)")
    print(f"  run reused tests while the rest are written: ~{fmt(levers['overlap']['saves_min'])}")
    if long_n:
        print(f"  shorter stub timeouts: ~{fmt(levers['long_waits']['saves_min'])} ({long_n} tests expected over {LONG_S} s, ~{fmt(levers['long_waits']['min'])})")
    if h["retry_share"]:
        print(f"  retries 0 (no flaky detection): ~{fmt(levers['retries_0']['saves_min'])}")
    if workers > 1:
        print(f"  {workers} workers: ~{fmt(levers['workers']['saves_min'])}")
    if save:
        p = Path(save) / "timing.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        data = json.loads(p.read_text()) if p.exists() else {}
        data["estimate"] = est
        p.write_text(json.dumps(data, ensure_ascii=False, indent=1))
        print(f"timing:   {p.resolve()}")
    return est


def verify_load(run):
    """What the verifiers read: final-attempt evidence of OK/Flaky cases (videos and traces are skipped) and db-diff/.
    Token use is not visible to a script; images and bytes read are the proxy that moves with it."""
    f = run / "results.json"
    if not f.exists():
        return None
    cases = [c for c in json.loads(f.read_text()).get("cases", []) if c.get("execution_status") in ("OK", "Flaky")]
    images, text = 0, 0
    for c in cases:
        for e in c.get("evidence", []):
            path = run / "report" / "evidence" / c["id"] / (e.get("file") or "")
            if e.get("attempt") != "final" or not e.get("file") or path.suffix in (".webm", ".zip") or not path.is_file():
                continue
            if path.suffix in (".png", ".jpg", ".jpeg"):
                images += 1
            else:
                text += path.stat().st_size
    diff = sum(x.stat().st_size for x in (run / "db-diff").glob("*.json")) if (run / "db-diff").is_dir() else 0
    return {"cases": len(cases), "images": images, "text_kb": round(text / 1024), "db_diff_kb": round(diff / 1024)}


def mark(run_dir, phase, edge, pairs=()):
    p = Path(run_dir) / "timing.json"
    data = json.loads(p.read_text()) if p.exists() else {}
    ph = data.setdefault(phase, {})
    ph[edge] = now()
    if phase == "verify" and edge == "start":
        ph["group"], ph["wave"] = GROUP, WAVE  # later plans read verify time per case from them
        if load := verify_load(Path(run_dir)):
            ph["load"] = load
    ph.update(kv.split("=", 1) for kv in pairs)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    if edge == "end" and ph.get("start"):
        est = data.get("estimate", {}).get(phase, {}).get("min")
        took = minutes(ph["start"], ph["end"])
        print(f"{phase}: {fmt(took)}" + (f" (estimated {fmt(est)})" if est is not None else "")
              + (f" · elapsed_seconds={round(took * 60)}" if phase == "run" else "")
              + (" · read: {cases} cases, {images} images, {text_kb} KB text, {db_diff_kb} KB db-diff".format(**ph["load"])
                 if phase == "verify" and ph.get("load") else ""))
    print(f"timing:   {p.resolve()}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan"); p.add_argument("feature"); p.add_argument("--only"); p.add_argument("--gen")
    p.add_argument("--agents", type=int, default=4); p.add_argument("--workers", type=int, default=1); p.add_argument("--save")
    m = sub.add_parser("mark"); m.add_argument("run_dir"); m.add_argument("phase", choices=("author", "run", "verify"))
    m.add_argument("edge", choices=("start", "end")); m.add_argument("pairs", nargs="*")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        plan(a.feature, [x.strip() for x in a.only.split(",") if x.strip()] if a.only else None, a.gen, a.agents, a.workers, a.save)
    else:
        mark(a.run_dir, a.phase, a.edge, a.pairs)


if __name__ == "__main__":
    main()
