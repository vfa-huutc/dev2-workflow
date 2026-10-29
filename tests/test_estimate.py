"""Run: uv run python tests/test_estimate.py"""
import contextlib, io, json, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import cases_ts
import estimate


def quiet(fn, *a, **k):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        r = fn(*a, **k)
    return r, out.getvalue()


def main():
    f = Path(tempfile.mkdtemp()) / "qa" / "buy"; (f / "run-1").mkdir(parents=True)
    case = lambda i, exp: {"id": f"TC-buy-000{i}", "small": f"c{i}", "expected": exp}
    (f / "cases.json").write_text(json.dumps({"cases": [case(i, ["A"]) for i in range(1, 4)]}))
    gen = f / "cases.gen.ts"
    quiet(cases_ts.main, f / "cases.json", gen)  # generated before the case text changed
    (f / "cases.json").write_text(json.dumps({"cases": [case(1, ["A"]), case(2, ["A", "B"]), case(3, ["A"]), case(4, ["A"]),
                                                        case(5, ["A"]), {**case(6, ["A"]), "obsolete": True}]}))
    (f / "run-1/results.json").write_text(json.dumps({"cases": [
        {"id": "TC-buy-0001", "status": "OK"}, {"id": "TC-buy-0002", "status": "OK"}, {"id": "TC-buy-0003", "status": "NG"},
        {"id": "TC-buy-0004", "status": "Not test", "reason": "no automated test"}]}))
    t = lambda title, *d: {"title": title, "tests": [{"results": [{"duration": x * 1000} for x in d]}]}
    (f / "run-1/pw-report.json").write_text(json.dumps({"stats": {"duration": 60000}, "suites": [{"specs": [
        t("TC-buy-0001 c1", 5), t("TC-buy-0002 c2", 5), t("TC-buy-0003 c3", 5, 5), t("x", 40)]}]}))

    est, out = quiet(estimate.plan, f, gen=gen, save=f / "run-2")
    # never had a test -> write; text changed since cases.gen.ts -> update; obsolete -> left out
    assert est["tests"] == {"write": ["TC-buy-0004", "TC-buy-0005"], "update": ["TC-buy-0002"], "reuse": ["TC-buy-0001", "TC-buy-0003"]}, est["tests"]
    assert est["run"]["s_per_test"] == 15.0 and est["run"]["min"] == 5 * 15 / 60  # report wall time / tests, retries included
    assert "rough default" in est["author"]["src"] and est["author"]["min"] == 2.5 * estimate.PILOT["author_min"]
    assert est["levers"]["retries_0"]["saves_min"] > 0 and est["levers"]["long_waits"]["tests"] == 1
    assert "Estimate for 5 cases" in out and "2 new, 1 to update, 2 reused" in out
    assert json.loads((f / "run-2/timing.json").read_text())["estimate"]["cases"] == 5

    # timed phases teach the next plan: 20 min x 2 agents for 9 new + 2 updated (10 units) = 4 min per test per agent
    tm = json.loads((f / "run-2/timing.json").read_text())
    tm["estimate"]["tests"].update(write=[f"w{i}" for i in range(9)], update=["u1", "u2"])
    tm["author"] = {"start": "2026-10-22T10:00:00+07:00", "end": "2026-10-22T10:20:00+07:00", "agents": "2"}
    tm["verify"] = {"start": "2026-10-22T11:00:00+07:00", "end": "2026-10-22T11:06:00+07:00", "agents": "1"}
    (f / "run-2/timing.json").write_text(json.dumps(tm))
    est, _ = quiet(estimate.plan, f, gen=gen)
    assert est["author"]["min_per_test"] == 4 and est["author"]["src"] == "1 timed runs", est["author"]
    assert abs(est["verify"]["min"] - 6 / 25 * estimate.GROUP) < 1e-9, est["verify"]  # timed without a group size: 25 cases
    # a run timed with 12-case groups mixes in per case: median of 0.24 and 0.3 min per case
    (f / "run-3").mkdir()
    (f / "run-3/timing.json").write_text(json.dumps({"verify": {
        "start": "2026-10-23T11:00:00+07:00", "end": "2026-10-23T11:03:36+07:00", "agents": "1", "group": 12}}))
    est, _ = quiet(estimate.plan, f, gen=gen)
    assert abs(est["verify"]["min"] - 0.27 * estimate.GROUP) < 1e-9 and est["verify"]["src"] == "2 timed runs", est["verify"]
    # subset: only the given ids
    est, _ = quiet(estimate.plan, f, only=["TC-buy-0005"])
    assert est["cases"] == 1 and est["tests"]["write"] == ["TC-buy-0005"]

    # engine runs (TASK/runs/<run>) count too; schema v2 keeps "no automated test" in execution_reason
    (f / "runs/r1").mkdir(parents=True)
    (f / "runs/r1/results.json").write_text(json.dumps({"cases": [
        {"id": "TC-buy-0005", "status": "Pending", "execution_status": "OK", "reason": "verifier: not checked", "execution_reason": ""},
        {"id": "TC-buy-0004", "status": "Not test", "execution_status": "Not test", "reason": "no automated test", "execution_reason": "no automated test"}]}))
    est, _ = quiet(estimate.plan, f, gen=gen)
    assert est["tests"]["write"] == ["TC-buy-0004"] and est["tests"]["update"] == ["TC-buy-0002", "TC-buy-0005"], est["tests"]
    # mark stamps the phase and prints actual vs estimate
    _, out = quiet(estimate.main, ["mark", str(f / "run-2"), "run", "start"])
    _, out = quiet(estimate.main, ["mark", str(f / "run-2"), "run", "end"])
    assert out.startswith("run: <1 min (estimated 1 min) · elapsed_seconds="), out
    quiet(estimate.main, ["mark", str(f / "run-2"), "verify", "start", "agents=3"])
    v = json.loads((f / "run-2/timing.json").read_text())["verify"]
    assert v["group"] == estimate.GROUP and v["wave"] == estimate.WAVE == 6 and v["agents"] == "3", v
    # more authoring agents than the cap are not offered
    est, _ = quiet(estimate.plan, f, gen=gen, agents=10)
    assert est["levers"]["parallel_authoring"]["agents"] == estimate.MAX_AGENTS, est["levers"]
    # a run timed with 6-agent waves: 12 agents = 2 waves of 3 min for 12-case groups → 0.25 min per case
    for r in ("run-2", "run-3"):
        (f / r / "timing.json").unlink()
    (f / "run-3/timing.json").write_text(json.dumps({"verify": {
        "start": "2026-10-23T11:00:00+07:00", "end": "2026-10-23T11:06:00+07:00", "agents": "12", "group": 12, "wave": 6}}))
    est, _ = quiet(estimate.plan, f, gen=gen)
    assert abs(est["verify"]["min"] / estimate.GROUP / max(1, -(-est["verify"]["agents"] // estimate.WAVE)) - 0.25) < 1e-9, est["verify"]

    # verify start records what the verifiers read: final evidence of OK/Flaky cases, no video/trace, plus db-diff/
    run = f / "run-4"; ev = run / "report/evidence"
    for tc, files in {"TC-buy-0001": {"screenshot.png": 10, "db-after.json": 2048, "video.webm": 9999, "attempt1-x.png": 5},
                      "TC-buy-0002": {"screenshot.png": 10}}.items():
        (ev / tc).mkdir(parents=True)
        for name, size in files.items():
            (ev / tc / name).write_bytes(b"x" * size)
    final = lambda tc, names: [{"file": n, "attempt": "attempt1" if n.startswith("attempt1-") else "final"} for n in names]
    (run / "results.json").write_text(json.dumps({"cases": [
        {"id": "TC-buy-0001", "execution_status": "Flaky",
         "evidence": final("TC-buy-0001", ["screenshot.png", "db-after.json", "video.webm", "attempt1-x.png"])},
        {"id": "TC-buy-0002", "execution_status": "NG", "evidence": final("TC-buy-0002", ["screenshot.png"])}]}))
    (run / "db-diff").mkdir(); (run / "db-diff/TC-buy-0001.json").write_bytes(b"x" * 1024)
    quiet(estimate.main, ["mark", str(run), "verify", "start", "agents=1"])
    _, out = quiet(estimate.main, ["mark", str(run), "verify", "end"])
    load = json.loads((run / "timing.json").read_text())["verify"]["load"]
    assert load == {"cases": 1, "images": 1, "text_kb": 2, "db_diff_kb": 1}, load
    assert "read: 1 cases, 1 images, 2 KB text, 1 KB db-diff" in out, out
    print("ok")


if __name__ == "__main__":
    main()
