"""Run: uv run python tests/test_run_results.py"""
import base64, contextlib, io, json, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import run_results


def res(status, steps=(), attachments=(), error=None):
    r = {"status": status, "steps": [{"title": t, **({"error": {"message": "x"}} if bad else {})} for t, bad in steps],
         "attachments": list(attachments)}
    if error:
        r["error"] = {"message": error}
    return r


def main():
    d = Path(tempfile.mkdtemp(prefix="dev2-results-")).resolve()
    shot = d / "shot.png"; shot.write_bytes(b"png")
    body = base64.b64encode(b'["connectSecApp://x"]').decode()
    report = {"suites": [{"specs": [], "suites": [{"specs": [
        {"title": "TC-buy-0001 ok", "tests": [{"status": "expected", "annotations": [], "results": [
            res("passed", [("EXP: Error screen", False), ("EXP: Log CO-990", False)],
                [{"name": "screenshot", "path": str(shot), "contentType": "image/png"},
                 {"name": "native-calls", "body": body, "contentType": "application/json"},
                 {"name": "users-table", "path": str(shot), "contentType": "image/png"},
                 {"name": "output s3://qa-hulft/develop/依頼/#46B1051-20261120.txt", "body": base64.b64encode(b"a,b").decode(), "contentType": "text/plain"}])]}]},
        {"title": "TC-buy-0002 assert missing", "tests": [{"status": "expected", "annotations": [], "results": [
            res("passed", [("EXP: Error screen", False)])]}]},
        {"title": "TC-buy-0003 ng", "tests": [{"status": "unexpected", "annotations": [], "results": [
            res("failed", [("EXP: Error screen", True)], error="\x1b[31mExpected visible\x1b[39m"),
            res("failed", [("EXP: Error screen", True)], error="Error: expect(received).toBe(expected)\nExpected: 1\nReceived: 0")]}]},
        {"title": "TC-buy-0004 flaky", "tests": [{"status": "flaky", "annotations": [], "results": [
            res("failed", [("EXP: Error screen", True)], [{"name": "screenshot", "path": str(shot)}]),
            res("passed", [("EXP: Error screen", False)], [{"name": "screenshot", "path": str(shot)}])]}]},
        {"title": "TC-buy-0005 native", "tests": [{"status": "skipped", "annotations": [
            {"type": "not-test", "description": "needs real native app"}], "results": [{"status": "skipped", "attachments": []}]}]},
        {"title": "helper self-check", "tests": [{"status": "expected", "annotations": [], "results": [res("passed")]}]},
    ]}]}]}
    run = d / "run-1"; run.mkdir()
    (run / "pw-report.json").write_text(json.dumps(report))
    cases = {"cases": [{"id": f"TC-buy-000{i}", "small": {1: "ok", 2: "assert missing", 3: "ng", 4: "flaky", 5: "native"}.get(i, f"c{i}"), "expected": ["Error screen", "Log CO-990"] if i in (1, 2) else "- Error screen"}
                       for i in range(1, 7)] + [{"id": "TC-buy-0009", "obsolete": True}]}
    (d / "cases.json").write_text(json.dumps(cases))
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.collect(run, d / "cases.json")
        run_results.report(run)
    got = {c["id"]: c for c in json.loads((run / "results.json").read_text())["cases"]}

    assert got["TC-buy-0001"]["status"] == "Pending" and got["TC-buy-0001"]["execution_status"] == "OK"
    files = {e["file"] for e in got["TC-buy-0001"]["evidence"]}
    assert files == {"screenshot.png", "native-calls.json", "users-table.png", "output_s3_qa-hulft_develop_依頼_46B1051-20261120.txt"}, files
    assert (run / "report/evidence/TC-buy-0001/native-calls.json").read_text() == '["connectSecApp://x"]'
    assert got["TC-buy-0002"]["status"] == "Not test" and "Log CO-990" in got["TC-buy-0002"]["reason"]
    assert got["TC-buy-0003"]["status"] == "NG" and got["TC-buy-0003"]["note"] == "NG: Error screen — Expected: 1 / Received: 0", got["TC-buy-0003"]["note"]
    assert got["TC-buy-0003"]["expectations"] == [{"text": "Error screen", "status": "fail"}]
    assert got["TC-buy-0004"]["status"] == "Pending" and got["TC-buy-0004"]["execution_status"] == "Flaky"
    assert [e["file"] for e in got["TC-buy-0004"]["evidence"]] == ["attempt1-screenshot.png", "screenshot.png"]
    assert got["TC-buy-0005"]["status"] == "Not test" and got["TC-buy-0005"]["reason"] == "needs real native app"
    assert got["TC-buy-0006"]["reason"] == "no automated test"
    assert "TC-buy-0009" not in got  # obsolete cases are not reported
    # a test whose title does not match its case (wrong id) is never trusted
    report["suites"][0]["suites"][0]["specs"][0]["title"] = "TC-buy-0001 something else"
    (run / "pw-report.json").write_text(json.dumps(report))
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.collect(run, d / "cases.json")
    c1 = next(c for c in json.loads((run / "results.json").read_text())["cases"] if c["id"] == "TC-buy-0001")
    assert c1["status"] == "Not test" and "does not match" in c1["reason"], c1
    # a re-run pass (PW_PASS) adds its own report; the newest result per TC wins, the rest stay from the first pass
    import os, time
    rerun = {"suites": [{"specs": [{"title": "TC-buy-0003 ng", "tests": [{"status": "expected", "annotations": [], "results": [
        res("passed", [("EXP: Error screen", False)])]}]}]}]}
    (run / "pw-report-pass2.json").write_text(json.dumps(rerun))
    os.utime(run / "pw-report-pass2.json", (time.time() + 5, time.time() + 5))
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.collect(run, d / "cases.json")
    by = {c["id"]: c for c in json.loads((run / "results.json").read_text())["cases"]}
    assert by["TC-buy-0003"]["status"] == "Pending" and by["TC-buy-0003"]["execution_status"] == "OK", by["TC-buy-0003"]
    assert by["TC-buy-0004"]["status"] == "Pending" and by["TC-buy-0004"]["execution_status"] == "Flaky"
    (run / "pw-report-pass2.json").unlink()
    (run / "report/evidence/TC-buy-0001/stale.png").write_bytes(b"old")   # left over from an earlier collect
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.collect(run, d / "cases.json")
    assert not (run / "report/evidence/TC-buy-0001/stale.png").exists() and not list((run / "report/evidence/TC-buy-0001").glob("*-1.*"))
    # an item whose cases are all assumption cases is listed as assumption-only even without the trace flag
    cs = json.loads((d / "cases.json").read_text()); cs["cases"][1]["assumption"] = True; (d / "cases2.json").write_text(json.dumps(cs))
    (d / "tr.json").write_text(json.dumps({"items": [{"id": "S-01-01", "title": "x", "tc": ["TC-buy-0002"]}]}))
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.collect(run, d / "cases2.json"); run_results.report(run, d / "tr.json")
    assert "Covered only by assumption-based cases (1)" in (run / "report/index.html").read_text()
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.collect(run, d / "cases.json")
    page = (run / "report/index.html").read_text()
    assert "TC-buy-0004" in page and "evidence/TC-buy-0001/screenshot.png" in page
    assert "<img class=thumb loading=lazy src='evidence/TC-buy-0001/screenshot.png'" in page  # screen visible in the table
    # a case's detail is a collapsed row right under its own row (no separate Details section)
    row = page.index("<tr class=crow data-case='TC-buy-0003'"); det = page.index("<div class=cd id='TC-buy-0003'>")
    assert row < det and "<tr class=drow hidden>" in page[row:det] and "<h2>Details</h2>" not in page
    (run / "fix-plan.md").write_text("| TC-buy-0003 | NG | test script | wait for the toast | QA |\n")
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.report(run)
    assert "<h2>Fix plan</h2>" in (run / "report/index.html").read_text() and "wait for the toast" in (run / "report/index.html").read_text()
    assert "evidence/TC-buy-0001/output_s3_qa-hulft_develop_%E4%BE%9D%E9%A0%BC_46B1051-20261120.txt" in page
    assert "<pre>a,b</pre>" in page and "connectSecApp://x" in page  # text/json evidence is inline, not a download
    import re as _re
    assert all(".zip" in a for a in _re.findall(r"<a href='[^']+' download>", page))  # only traces are downloads
    # table filters: one chip per status (disabled at 0), a search index with the full error and every Expected line,
    # the filter script before the details (it works while they load), and the run's speed settings in the header
    run3 = d / "run-3"; run3.mkdir()
    (run3 / "pw-report.json").write_text(json.dumps({"suites": [{"specs": [{"title": "TC-buy-0003 ng", "tests": [
        {"status": "unexpected", "annotations": [], "results": [res("failed", [("EXP: Error screen", True)], error="Error: " + "x" * 300 + " tail")]}]}]}]}))
    (run3 / "meta.json").write_text(json.dumps({"feature": "buy", "settings": ["retries 0"]}))
    (d / "cases3.json").write_text(json.dumps({"cases": [{"id": "TC-buy-0003", "small": "ng", "expected": ["Error screen"]},
                                                         {"id": "TC-buy-0007", "small": "c7", "expected": ["Toast 'Saved' 保存しました"]}]}, ensure_ascii=False))
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.collect(run3, d / "cases3.json", run3 / "meta.json"); run_results.report(run3)
    page = (run3 / "report/index.html").read_text()
    assert "<button type=button class=chip data-s='NG'><span class='s NG'>NG</span> <b>1</b></button>" in page
    assert "<button type=button class=chip data-s='Flaky' disabled>" in page and "All <b>2</b>" in page
    assert _re.search(r"<tr class=crow data-case='TC-buy-0007' data-s='Not test' data-q='[^']*Toast &#x27;Saved&#x27; 保存しました'>", page)
    assert _re.search(r"<tr class=crow data-case='TC-buy-0003' data-s='NG' data-q='[^']* tail[^']*'>", page) and " tail</td>" not in page  # table shows it shortened
    assert "<h2>Details</h2>" not in page and "retries 0" in page[:page.index("<h2>Cases")]
    # pass 1 run in chunks is merged into one pw-report.json for collect; a case in two chunks, or a pass 1 that was not
    # made from chunks, is refused
    run4 = d / "run-4"; (run4 / "chunks").mkdir(parents=True)
    chunk = lambda tc, small, t: {"stats": {"startTime": t, "duration": 1000, "expected": 1}, "suites": [{"specs": [{"title": f"{tc} {small}",
        "tests": [{"status": "expected", "annotations": [], "results": [res("passed", [("EXP: Error screen", False)])]}]}]}]}
    (run4 / "chunks/pw-report-c1.json").write_text(json.dumps(chunk("TC-buy-0003", "ng", "2026-10-22T10:05:00Z")))
    (run4 / "chunks/pw-report-c2.json").write_text(json.dumps(chunk("TC-buy-0004", "flaky", "2026-10-22T10:01:00Z")))
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.main(["chunks", str(run4)]); run_results.collect(run4, d / "cases.json")
    merged = json.loads((run4 / "pw-report.json").read_text())
    assert merged["stats"]["duration"] == 2000 and merged["stats"]["expected"] == 2 and merged["stats"]["startTime"] == "2026-10-22T10:01:00Z"
    assert merged["dev2_chunks"] == ["pw-report-c1.json", "pw-report-c2.json"], merged["dev2_chunks"]
    got4 = {c["id"]: c for c in json.loads((run4 / "results.json").read_text())["cases"]}
    assert got4["TC-buy-0003"]["execution_status"] == got4["TC-buy-0004"]["execution_status"] == "OK" and got4["TC-buy-0003"]["pass"] == "pw-report.json"
    (run4 / "chunks/pw-report-c3.json").write_text(json.dumps(chunk("TC-buy-0003", "ng", "2026-10-22T10:09:00Z")))
    for bad, why in ((run4, "exactly one chunk"), (run3, "no chunks")):
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                run_results.merge_chunks(bad)
            raise AssertionError(f"{bad.name}: merge must be refused")
        except ValueError as e:
            assert why in str(e), e
    (run3 / "chunks").mkdir(); (run3 / "chunks/pw-report-c1.json").write_text(json.dumps(chunk("TC-buy-0003", "ng", "2026-10-22T10:05:00Z")))
    try:
        run_results.merge_chunks(run3); raise AssertionError("a pass 1 not made from chunks must not be overwritten")
    except ValueError as e:
        assert "never overwritten" in str(e), e
    # Verification must name the exact run/case/result revision. Unconfirmed stays Pending.
    collected = json.loads((run / "results.json").read_text())
    flaky = next(c for c in collected["cases"] if c["id"] == "TC-buy-0004")
    v = {k: collected[k] for k in ("schema_version", "run_id", "run_revision")}
    v["cases"] = [{**{k: flaky[k] for k in ("id", "case_revision", "result_revision")},
                   "verdict": "unconfirmed", "reason": "evidence not captured: TBL7"}]
    (d / "v.json").write_text('here you go:\n' + json.dumps(v) + '\n1 checked')
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.verdicts(run, d / "v.json")
    got = {c["id"]: c for c in json.loads((run / "results.json").read_text())["cases"]}
    assert got["TC-buy-0004"]["status"] == "Pending" and "TBL7" in got["TC-buy-0004"]["reason"]
    assert got["TC-buy-0003"]["status"] == "NG"
    v["cases"][0].update(verdict="confirmed", reason="screen shows the expected error")
    (d / "v.json").write_text(json.dumps(v))
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.verdicts(run, d / "v.json")
        run_results.collect(run, d / "cases.json")
    got = {c["id"]: c for c in json.loads((run / "results.json").read_text())["cases"]}
    assert got["TC-buy-0004"]["status"] == "Flaky" and got["TC-buy-0004"]["verified"] == "confirmed"
    # an unchanged case keeps its verdict when another case changes; "pass" names the report a result came from
    report["suites"][0]["suites"][0]["specs"][0]["title"] = "TC-buy-0001 ok"
    (run / "pw-report.json").write_text(json.dumps(report))
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.collect(run, d / "cases.json")
    collected = json.loads((run / "results.json").read_text())
    got = {c["id"]: c for c in collected["cases"]}
    assert got["TC-buy-0004"]["status"] == "Flaky" and got["TC-buy-0004"]["verified"] == "confirmed", got["TC-buy-0004"]
    assert got["TC-buy-0001"]["status"] == "Pending" and got["TC-buy-0001"]["pass"] == "pw-report.json"
    def packet(*ids, verdict="confirmed", reason="checked"):
        return {**{k: collected[k] for k in ("schema_version", "run_id", "run_revision")},
                "cases": [{**{k: got[i][k] for k in ("id", "case_revision", "result_revision")}, "verdict": verdict, "reason": reason}
                          for i in ids]}
    # split verifiers: one packet per agent, applied together; a later file wins per case
    (d / "v1.json").write_text(json.dumps(packet("TC-buy-0001")))
    (d / "v2.json").write_text(json.dumps(packet("TC-buy-0004", verdict="unconfirmed", reason="mail cut off")))
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.main(["verdicts", str(run), str(d / "v1.json"), str(d / "v2.json")])
    res2 = json.loads((run / "results.json").read_text()); got = {c["id"]: c for c in res2["cases"]}
    assert got["TC-buy-0001"]["status"] == "OK" and got["TC-buy-0004"]["status"] == "Pending" and "mail cut off" in got["TC-buy-0004"]["reason"]
    assert {Path(f).name for f in res2["verifier"]["files"]} >= {"v1.json", "v2.json"}, res2["verifier"]  # every packet of this revision is kept
    # two packets judging one case differently are refused whatever their mtime order; an identical duplicate is fine
    (d / "v3.json").write_text(json.dumps(packet("TC-buy-0001", verdict="unconfirmed", reason="screen cut off")))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            run_results.verdicts(run, [d / "v3.json", d / "v1.json"])
        raise AssertionError("conflicting packets must be refused")
    except ValueError as e:
        assert all(x in str(e) for x in ("TC-buy-0001", "v1.json", "v3.json", "mtime")), e
    assert json.loads((run / "results.json").read_text())["cases"] == res2["cases"]  # nothing of the refused apply landed
    (d / "v1-copy.json").write_text((d / "v1.json").read_text())
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.verdicts(run, [d / "v1-copy.json", d / "v1.json"])
    assert {c["id"]: c["status"] for c in json.loads((run / "results.json").read_text())["cases"]}["TC-buy-0001"] == "OK"
    # a re-run pass changes only the cases it ran: they lose their verdict, the rest keep it; stale packets are refused
    pass2 = {"suites": [{"specs": [{"title": "TC-buy-0004 flaky", "tests": [{"status": "expected", "annotations": [], "results": [
        res("passed", [("EXP: Error screen", False)], [{"name": "screenshot", "path": str(shot)}])]}]}]}]}
    (run / "pw-report-pass2.json").write_text(json.dumps(pass2))
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.collect(run, d / "cases.json")
    res3 = json.loads((run / "results.json").read_text()); got = {c["id"]: c for c in res3["cases"]}
    assert res3["run_revision"] != res2["run_revision"]
    assert got["TC-buy-0001"]["status"] == "OK" and got["TC-buy-0001"]["verified"] == "confirmed"
    assert got["TC-buy-0004"]["status"] == "Pending" and got["TC-buy-0004"]["execution_status"] == "OK"
    assert got["TC-buy-0004"]["pass"] == "pw-report-pass2.json" and "verified" not in got["TC-buy-0004"]  # verdict dropped with the re-run
    # the packets listed under verifier judged the old revision: they are provenance now, not this revision's files
    assert res3["verifier"]["files"] == [] and {Path(f).name for f in res3["verifier"]["previous"]["files"]} >= {"v1.json", "v2.json"}, res3["verifier"]
    # only pw-report.json / pw-report-pass<n>.json are passes: another name cannot sort itself in as the newest result
    (run / "pw-report-rerun1.json").write_text(json.dumps(rerun))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            run_results.collect(run, d / "cases.json")
        raise AssertionError("unknown pass report names must be refused")
    except ValueError as e:
        assert "pw-report-rerun1.json" in str(e), e
    (run / "pw-report-rerun1.json").unlink()
    assert json.loads((run / "results.json").read_text()) == res3 and not list((run / "report").glob("evidence.*"))  # untouched, no tmp tree
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            run_results.verdicts(run, [d / "v1.json", d / "v2.json"])  # packets of the previous revision
        raise AssertionError("stale packets must be refused")
    except ValueError as e:
        assert "run_revision" in str(e), e
    collected = res3
    (d / "v-pass2.json").write_text(json.dumps(packet("TC-buy-0004")))
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.verdicts(run, [d / "v-pass2.json"])
    res4 = json.loads((run / "results.json").read_text()); got = {c["id"]: c for c in res4["cases"]}
    assert got["TC-buy-0004"]["status"] == "OK" and got["TC-buy-0001"]["status"] == "OK", got
    assert [Path(f).name for f in res4["verifier"]["files"]] == ["v-pass2.json"] and "previous" in res4["verifier"], res4["verifier"]
    # subset run (--only): other cases are ignored, not Not test and not quarantined; coverage speaks only for their items,
    # and an item shared with a case outside the subset is covered through the subset case, not an unknown reference
    (d / "trace.json").write_text(json.dumps({"items": [{"id": "S-1", "title": "a", "tc": ["TC-buy-0001"]},
                                                        {"id": "S-2", "title": "b", "tc": ["TC-buy-0006"]},
                                                        {"id": "S-3", "title": "c", "tc": ["TC-buy-0001", "TC-buy-0006"]}]}))
    sub = d / "run-sub"; sub.mkdir(); (sub / "pw-report.json").write_text(json.dumps(report))
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.main(["collect", str(sub), str(d / "cases.json"), "--only", "TC-buy-0001,TC-buy-0003,TC-buy-0009"])  # 0009 obsolete
        run_results.report(sub, d / "trace.json")
    subset = json.loads((sub / "results.json").read_text())
    assert [c["id"] for c in subset["cases"]] == ["TC-buy-0001", "TC-buy-0003"] and subset["only"] == ["TC-buy-0001", "TC-buy-0003"]
    assert not subset["quarantined"], subset["quarantined"]
    page = (sub / "report/index.html").read_text()
    assert "Spec coverage (subset run: 2 cases)" in page and "2/2 spec items" in page, page[page.find("Spec coverage"):][:200]
    assert "Unknown case references (0)" in page, page[page.find("Unknown case"):][:80]
    # a blank --only or one naming only obsolete cases never collects (no silent full run, no empty results)
    for bad, msg in (("", "empty"), (" , ", "empty"), ("TC-buy-0009", "nothing to collect")):
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                run_results.main(["collect", str(sub), str(d / "cases.json"), "--only", bad])
            raise AssertionError(f"--only {bad!r} must not collect")
        except ValueError as e:
            assert msg in str(e), (bad, e)
    assert json.loads((sub / "results.json").read_text()) == subset
    # a run collected before schema 2 (no schema_version) is reported as it is: verified OKs stay OK, the file is not
    # rewritten, and the page says the verdicts are unbound
    lg = d / "legacy-run"; (lg / "report").mkdir(parents=True)
    legacy_res = {"feature": "buy", "verifier": {"checked": 1, "pending": 0},
                  "cases": [{"id": "TC-buy-0001", "title": "TC-buy-0001 ok", "status": "OK", "note": "", "reason": "",
                             "evidence": [], "expectations": [{"text": "Error screen", "status": "pass"}]}]}
    (lg / "results.json").write_text(json.dumps(legacy_res))
    before = (lg / "results.json").read_text()
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.report(lg)
    assert (lg / "results.json").read_text() == before, "report rewrote a legacy results.json"
    page = (lg / "report/index.html").read_text()
    assert "verdicts are unbound" in page and "<b>1</b>" in page.split("class='s OK'>OK</span>")[1][:12], page[:300]
    # how to reproduce: the case's pre-condition / data / steps, then the STEP: actions and EXP: checks in run order
    rp = d / "repro-run"; rp.mkdir()
    rep = {"suites": [{"specs": [{"title": "TC-rep-0001 blocked customer", "tests": [{"status": "unexpected", "annotations": [], "results": [
        res("failed", [("STEP: Seed SNR_CUSTOMER_MST_BCP: OfficeCode=123, YCustomerType=1", False),
                       ("STEP: Open /roboad/buy/input as 123-456789", False),
                       ("EXP: Error screen", False), ("EXP: Message FWE-210", True)], error="Expected: a / Received: b")]}]}]}]}
    (rp / "pw-report.json").write_text(json.dumps(rep))
    (d / "rep.json").write_text(json.dumps({"cases": [{"id": "TC-rep-0001", "small": "blocked customer",
        "pre": "Latest REC_ID row has YCustomerType = 1", "data": "-", "steps": "- Access Process ②-1",
        "expected": ["Error screen", "Message FWE-210"]}]}))
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.collect(rp, d / "rep.json"); run_results.report(rp)
    page = (rp / "report/index.html").read_text()
    sect = page[page.index("How to reproduce"):page.index("<h4>Expected</h4>", page.index("How to reproduce"))]
    assert "Latest REC_ID row has YCustomerType = 1" in sect and "Access Process ②-1" in sect and "<dt>Data</dt>" not in sect, sect
    order = [sect.index(t) for t in ("Seed SNR_CUSTOMER_MST_BCP", "Open /roboad/buy/input", "Error screen", "Message FWE-210")]
    assert order == sorted(order) and "Message FWE-210 ✗" in sect, sect
    # --attach: the test case Excel is offered for download from the report header
    xl = d / "Testcase_rep.xlsx"; xl.write_bytes(b"PK fake xlsx")
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.report(rp, None, [xl])
    page = (rp / "report/index.html").read_text()
    assert (rp / "report/files/Testcase_rep.xlsx").read_bytes() == b"PK fake xlsx"
    assert "href='files/Testcase_rep.xlsx' download" in page and page.index("Testcase_rep.xlsx") < page.index("<h2>Cases</h2>")
    try:
        run_results.report(rp, None, [d / "missing.xlsx"]); raise AssertionError("missing attachment accepted")
    except ValueError as e:
        assert "no such file" in str(e)
    db_diff_cases()
    print("ok")


def db_diff_cases():
    """dbdiff: before/after snapshots paired by sql + params, reduced to added / removed / changed rows."""
    d = Path(tempfile.mkdtemp(prefix="dev2-dbdiff-")).resolve()
    snap = lambda name, sql, rows, params=None: {"name": name, "contentType": "application/json", "body": base64.b64encode(
        json.dumps({"sql": sql, "params": params or {}, "rows": rows}).encode()).decode()}
    orders = "SELECT * FROM orders WHERE user_id = @u"
    before = [{"id": 1, "status": 0, "qty": 2}, {"id": 2, "status": 0, "qty": 1}, {"id": 3, "status": 1, "qty": 5}]
    after = [{"id": 1, "status": 2, "qty": 2}, {"id": 3, "status": 1, "qty": 5}, {"id": 4, "status": 0, "qty": 7}]
    report = {"suites": [{"specs": [
        {"title": "TC-db-0001 diff", "tests": [{"status": "expected", "annotations": [], "results": [res("passed", [("EXP: Saved", False)], [
            snap("db-before", orders, before, {"u": 9}), snap("db-before", "SELECT * FROM mails", []),
            snap("db-after", orders, after, {"u": 9}), snap("db-after", "SELECT * FROM logs", [{"id": 1}])])]}]},
        {"title": "TC-db-0002 ng", "tests": [{"status": "unexpected", "annotations": [], "results": [res("failed", [("EXP: Saved", True)], [
            snap("db-before", orders, before), snap("db-after", orders, after)])]}]},
        {"title": "TC-db-0003 no snapshots", "tests": [{"status": "expected", "annotations": [], "results": [res("passed", [("EXP: Saved", False)])]}]},
    ]}]}
    run = d / "run-1"; run.mkdir()
    (run / "pw-report.json").write_text(json.dumps(report))
    (d / "cases.json").write_text(json.dumps({"cases": [{"id": f"TC-db-000{i}", "small": s, "expected": ["Saved"]}
                                                        for i, s in ((1, "diff"), (2, "ng"), (3, "no snapshots"))]}))
    with contextlib.redirect_stdout(io.StringIO()):
        run_results.collect(run, d / "cases.json")
        assert run_results.main(["dbdiff", str(run)]) is None
    # only OK/Flaky cases with snapshots get a diff
    assert sorted(f.name for f in (run / "db-diff").iterdir()) == ["TC-db-0001.json"]
    got = json.loads((run / "db-diff/TC-db-0001.json").read_text())
    res1 = next(c for c in json.loads((run / "results.json").read_text())["cases"] if c["id"] == "TC-db-0001")
    assert got["result_revision"] == res1["result_revision"]
    [t] = got["tables"]
    assert t["params"] == {"u": 9} and t["before"]["rows"] == 3 and t["after"]["rows"] == 3 and t["unchanged"] == 1, t
    assert t["changed"] == [{"key": {"id": 1}, "before": {"status": 0}, "after": {"status": 2}}], t["changed"]
    assert t["added"] == [{"id": 4, "status": 0, "qty": 7}] and t["removed"] == [{"id": 2, "status": 0, "qty": 1}], t
    assert sorted(u["sql"] for u in got["unpaired"]) == ["SELECT * FROM logs", "SELECT * FROM mails"], got["unpaired"]
    # a diff is only made from intact evidence
    (run / "report/evidence/TC-db-0001" / t["after"]["file"]).write_text("{}")
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            run_results.db_diff(run)
        raise AssertionError("changed evidence accepted")
    except ValueError as e:
        assert "evidence missing or changed" in str(e), e


if __name__ == "__main__":
    main()
