"""Run: uv run --with openpyxl python tests/test_status.py"""
import contextlib, io, json, os, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import openpyxl
import qa_xlsx
import status


def nxt(f):
    return status.route(status.facts(f))[0]


def quiet(fn, *a):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a)


def main():
    f = Path(tempfile.mkdtemp()) / "qa" / "buy"; f.mkdir(parents=True)
    assert nxt(f) == "spec-analyze"

    # set validates the state, merges other keys, stamps since and keeps a history
    try:
        quiet(status.set_status, f, "testcase-gen", "client answers"); raise AssertionError("bad state accepted")
    except SystemExit:
        pass
    quiet(status.main, ["set", str(f), "spec-analyze", "screenshots", "notes=two shapes"])
    assert nxt(f) == "screenshots"
    (f / "analysis.md").write_text("## Visuals\n- 01_B2:H9 image: missing\n")
    quiet(status.main, ["set", str(f), "spec-analyze", ""])
    st = json.loads((f / "status.json").read_text())
    assert st["notes"] == "two shapes" and st["since"] and [h["waiting_on"] for h in st["history"]] == ["screenshots", ""]
    assert nxt(f) == "qa-questions:ask"

    # answers come back in the QA workbook: an answer qa.json does not hold yet is new, at any step
    qs = {"questions": [{"no": "Q-001", "question": {"en": "Limit?"}}, {"no": "Q-002", "question": {"en": "Code?"}}]}
    (f / "qa.json").write_text(json.dumps(qs))
    quiet(qa_xlsx.write, f / "qa.json", f / "QA_buy.xlsx", ("en",))
    quiet(status.main, ["set", str(f), "qa-questions", "client answers"])
    x = status.facts(f)
    assert status.route(x)[0] == "client-answers" and x["open_questions"] == ["Q-001", "Q-002"]
    wb = openpyxl.load_workbook(f / "QA_buy.xlsx"); wb["Q&A"]["H2"] = "100"; wb["Q&A"]["H3"] = "later"; wb.save(f / "QA_buy.xlsx")
    quiet(status.main, ["set", str(f), "test-run", "reviewed", "run=run-1"])
    assert nxt(f) == "qa-questions:answers"
    qs["questions"][0].update(answer="100", status="Closed"); qs["questions"][1]["answer"] = "later"  # Q-002 pending
    (f / "qa.json").write_text(json.dumps(qs))
    (f / "qa-answers-20261022.md").write_text("# Answers\n- Q-001 decided\n")
    quiet(status.main, ["set", str(f), "qa-questions", "testcase-gen", "answers=qa-answers-20261022.md"])
    x = status.facts(f)
    assert x["answers_new"] == [] and x["open_questions"] == ["Q-002"] and status.route(x)[0] == "testcase-gen"
    # a feature from before answers were recorded: Closed means processed; a changed recorded answer is new again
    legacy = json.loads(json.dumps(qs)); del legacy["questions"][0]["answer"]
    (f / "qa.json").write_text(json.dumps(legacy))
    assert status.facts(f)["answers_new"] == []
    qs["questions"][1]["answer"] = "decided: 6:00"; (f / "qa.json").write_text(json.dumps(qs))
    assert status.facts(f)["answers_new"] == ["Q-002"]
    qs["questions"][1]["answer"] = "later"; (f / "qa.json").write_text(json.dumps(qs))

    # applied stamps newer than audit.md scope a partial audit
    (f / "audit.md").write_text("old audit")
    t0 = time.time(); os.utime(f / "audit.md", (t0 - 60, t0 - 60))
    (f / "qa-answers-20261022.md").write_text("Status: applied 2026-10-22 — cases: TC-buy-0003, TC-buy-0010\n# Answers\n")
    quiet(status.main, ["set", str(f), "testcase-gen", "testcase-audit", "imported=true"])
    nx, why = status.route(status.facts(f))
    assert nx == "testcase-audit" and "TC-buy-0003, TC-buy-0010" in why and "imported" in why, why
    assert json.loads((f / "status.json").read_text())["imported"] is True
    quiet(status.main, ["set", str(f), "testcase-gen", "testcase-audit", "version=1.10"])
    assert json.loads((f / "status.json").read_text())["version"] == "1.10"
    quiet(status.main, ["set", str(f), "testcase-audit", "dev approval", "imported="])
    assert nxt(f) == "audit-approval" and "imported" not in json.loads((f / "status.json").read_text())
    quiet(status.main, ["set", str(f), "testcase-audit", "approved"])
    assert nxt(f) == "test-run"

    # the newest full run decides the rest: verifier, review, deploy — bound to the results they saw
    run = f / "run-20261022-1000"; run.mkdir()
    (run / "results.json").write_text(json.dumps({"cases": [{"id": "TC-buy-0001", "status": "OK"}]}))
    sub = f / "run-20261022-1100"; sub.mkdir()  # a later subset run does not count
    (sub / "results.json").write_text(json.dumps({"only": ["TC-buy-0001"], "cases": []}))
    quiet(status.main, ["set", str(f), "test-run", "local report review", f"run={run.name}"])
    assert nxt(f) == "verifier"
    (run / "results.json").write_text(json.dumps({"verifier": {}, "cases": [{"id": "TC-buy-0001", "status": "OK"}]}))
    assert nxt(f) == "preview-review"
    quiet(status.main, ["run", str(run), "reviewed"])
    assert json.loads((f / "status.json").read_text())["waiting_on"] == "reviewed" and nxt(f) == "report-deploy"
    try:
        quiet(status.main, ["run", str(sub), "deployed", "https://x"]); raise AssertionError("subset deployed")
    except SystemExit:
        pass
    (run / "fix-plan.md").write_text("| TC id | status | cause | what to fix | who |\n|---|---|---|---|---|\n"
                                     "| TC-buy-0002 | Pending | evidence gap | shot the toast | QA |\n"
                                     "| TC-buy-0004 | NG | app / spec mismatch | rounding | dev |\n")
    quiet(status.main, ["run", str(run), "deployed", "https://buy-run.qa.pages.dev"])
    st = json.loads((f / "status.json").read_text())
    assert st["step"] == "done" and st["report_url"] == "https://buy-run.qa.pages.dev"
    x = status.facts(f)
    nx, why = status.route(x)
    assert nx == "done" and x["run"]["pass_ids"] == ["TC-buy-0002"] and "1 fix-plan rows" in why, why
    assert x["run"]["fix_plan"] == {"evidence gap": 1, "app / spec mismatch": 1}
    # a re-run pass re-collects: the old review and deploy no longer describe these results
    (run / "results.json").write_text(json.dumps({"verifier": {}, "cases": [{"id": "TC-buy-0001", "status": "NG"}]}))
    x = status.facts(f)
    assert status.route(x)[0] == "preview-review" and x["run"]["deployed"]["current"] is False
    # code mode (qa-flow --code): approved cases -> spec-to-code -> commit -> full run; publishing ends it
    c = f.parent / "code"
    quiet(status.main, ["put", str(c), "code=1234"])  # recorded before the first step exists
    assert nxt(c) == "spec-analyze"
    quiet(status.main, ["set", str(c), "testcase-audit", "approved"])
    nx, why = status.route(status.facts(c))
    assert nx == "spec-to-code" and "1234" in why, why
    assert json.loads((c / "status.json").read_text())["code"] == "1234"
    quiet(status.main, ["set", str(c), "spec-to-code", "in progress"])
    assert nxt(c) == "spec-to-code"
    quiet(status.main, ["set", str(c), "spec-to-code", "commit"])
    assert nxt(c) == "code-commit"
    crun = c / "run-20261022-1200"; crun.mkdir()
    (crun / "results.json").write_text(json.dumps({"verifier": {}, "cases": []}))
    quiet(status.main, ["set", str(c), "spec-to-code", "committed"])
    assert nxt(c) == "test-run"  # an older full run does not count: the code changed
    quiet(status.main, ["set", str(c), "test-run", "local report review", f"run={crun.name}"])
    quiet(status.main, ["run", str(crun), "reviewed"]); quiet(status.main, ["run", str(crun), "deployed", "https://c"])
    st = json.loads((c / "status.json").read_text())
    assert st["step"] == "done" and "code" not in st and nxt(c) == "done"
    # a run deployed before state.json existed: the old status (done + report_url, no run key) still counts
    old = f.parent / "old"; (old / "run-20261001-0900").mkdir(parents=True)
    (old / "run-20261001-0900" / "results.json").write_text(json.dumps({"verifier": {}, "cases": []}))
    (old / "status.json").write_text(json.dumps({"step": "done", "waiting_on": "", "report_url": "https://old"}))
    assert nxt(old) == "done"
    (old / "status.json").write_text(json.dumps({"step": "test-run", "waiting_on": "reviewed", "run": "run-20261001-0900"}))
    assert nxt(old) == "report-deploy"
    # re-publishing an older run leaves the feature status alone
    quiet(status.main, ["set", str(f), "test-run", "local report review", "run=run-20261023-0900"])
    quiet(status.main, ["run", str(run), "reviewed"])
    assert json.loads((f / "status.json").read_text())["waiting_on"] == "local report review"

    # deploy gates: unverified OKs are refused; an engine task publishes only once the engine accepted it;
    # engine runs live in TASK/runs/ (the feature dir is found by walking up); `next` on a task.json dir says "engine"
    raw = f / "run-20261024-0900"; raw.mkdir()
    (raw / "results.json").write_text(json.dumps({"cases": [{"id": "TC-buy-0001", "status": "OK"}]}))
    try:
        quiet(status.main, ["run", str(raw), "deployed", "https://raw"]); raise AssertionError("unverified OK deployed")
    except SystemExit as e:
        assert "verdicts" in str(e), e
    from workflow import Workflow
    task = f.parent / "task-feature"; task.mkdir()
    Workflow(task).init("task-feature", "documents-only", "cases")
    nx, why = status.route(status.facts(task))  # one router: the engine's next action in the flow's vocabulary
    assert (nx, why.startswith("engine: ingest_spec")) == ("spec-analyze", True), (nx, why)
    quiet(status.main, ["put", str(task), "code=77"])
    assert nxt(task) == "spec-analyze"  # code mode only matters once the engine reaches plan_run
    erun = task / "runs" / "r1"; erun.mkdir(parents=True)
    (erun / "results.json").write_text(json.dumps({"verifier": {}, "cases": [{"id": "TC-buy-0001", "status": "OK"}]}))
    quiet(status.main, ["set", str(task), "test-run", "local report review", "run=runs/r1"])
    try:
        quiet(status.main, ["run", str(erun), "deployed", "https://e"]); raise AssertionError("engine task deployed before completion")
    except SystemExit as e:
        assert "engine task is not complete" in str(e), e
    quiet(status.main, ["run", str(erun), "reviewed"])
    assert json.loads((task / "status.json").read_text())["waiting_on"] == "reviewed"
    (task / "qa.json").write_text(json.dumps({"questions": [{"id": "Q-001", "status": "Withdrawn"}, {"id": "Q-002", "status": "Open"}]}))
    assert status.facts(task)["open_questions"] == ["Q-002"]  # the engine's rule: retired questions are not open
    # a legacy run without its own status.json never writes a parent folder's status.json
    other = f.parent / "other"; (other / "feature-x" / "run-20261025-0900").mkdir(parents=True)
    (other / "status.json").write_text(json.dumps({"step": "test-run", "waiting_on": "local report review", "run": "run-20261025-0900"}))
    (other / "feature-x" / "run-20261025-0900" / "results.json").write_text(json.dumps({"verifier": {}, "cases": []}))
    quiet(status.main, ["run", str(other / "feature-x" / "run-20261025-0900"), "reviewed"])
    assert json.loads((other / "status.json").read_text())["waiting_on"] == "local report review"
    assert not (other / "feature-x" / "status.json").exists()
    # the newest run is the one with the latest time in its name, not the latest mtime: copying a workspace (cp -R,
    # unzip, a sync to another machine) rewrites mtimes, and must not send the flow back to an older run
    w = Path(tempfile.mkdtemp())
    old, new = w / "run-20261021-173506", w / "run-20261021-174609"
    for r in (new, old):  # written newest first, so the older run gets the later mtime
        r.mkdir(); (r / "results.json").write_text(json.dumps({"cases": []}))
    os.utime(old / "results.json", (9e9, 9e9))
    assert max([old, new], key=status.run_time) == new
    free = w / "nightly"; free.mkdir(); (free / "results.json").write_text("{}")  # no time in the name -> mtime
    assert status.run_time(free) == (free / "results.json").stat().st_mtime
    print("ok")


if __name__ == "__main__":
    main()
