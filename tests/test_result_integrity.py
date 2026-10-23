"""Pure local fixtures: python3 -B tests/test_result_integrity.py. No apps, DBs or services."""
import base64
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import run_results


class ResultIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="dev2-integrity-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.run = self.root / "run"; self.run.mkdir()
        self.cases = [{"id": "TC-mock-0001", "small": "mock case", "expected": ["Saved"]}]

    def record(self, status="expected", actual="passed", steps=None, evidence=True, **extra):
        attachments = [{"name": "response", "contentType": "application/json",
                        "body": base64.b64encode(b'{"saved": true}').decode()}] if evidence else []
        return {"status": status, "results": [{"status": actual, "steps": steps if steps is not None else [{"title": "EXP: Saved"}],
                                                "attachments": attachments}], **extra}

    def write_report(self, test=None, name="pw-report.json", specs=None):
        if specs is None:
            specs = [{"title": "TC-mock-0001 mock case", "tests": [test or self.record()]}]
        (self.run / name).write_text(json.dumps({"suites": [{"specs": specs}]}))

    def read(self):
        return json.loads((self.run / "results.json").read_text())

    def collect(self, meta=None, only=None):
        path = self.root / "cases.json"
        path.write_text(json.dumps({"cases": self.cases}))
        with contextlib.redirect_stdout(io.StringIO()):
            run_results.collect(self.run, path, meta, only)
        return self.read()

    def packet(self, res=None, verdict="confirmed"):
        res = res or self.read()
        return {**{k: res[k] for k in ("schema_version", "run_id", "run_revision")},
                "cases": [{**{k: c[k] for k in ("id", "case_revision", "result_revision")},
                           "verdict": verdict, "reason": "mock evidence checked"}
                          for c in res["cases"] if c["execution_status"] in run_results.SUCCESS]}

    def apply(self, packet=None):
        path = self.root / "verdicts.json"
        path.write_text(json.dumps(packet if packet is not None else self.packet()))
        with contextlib.redirect_stdout(io.StringIO()):
            run_results.verdicts(self.run, path)
        return self.read()

    def page(self):
        with contextlib.redirect_stdout(io.StringIO()):
            run_results.report(self.run, self.root / "trace.json")
        return (self.run / "report/index.html").read_text()

    def test_unverified_success_is_pending(self):
        self.write_report()
        c = self.collect()["cases"][0]
        self.assertEqual((c["status"], c["execution_status"]), ("Pending", "OK"))
        self.assertIn("Review required", self.page())

    def test_expected_failure_is_never_ok(self):
        self.write_report(self.record(actual="failed", expectedStatus="failed", steps=[{"title": "EXP: Saved", "error": {"message": "failed"}}]))
        c = self.collect()["cases"][0]
        self.assertEqual(c["status"], "NG")
        self.assertEqual(c["expectations"][0]["status"], "fail")

    def test_duplicate_exp_step_cannot_mask_failure(self):
        self.write_report(self.record(steps=[{"title": "EXP: Saved", "error": {"message": "failed"}}, {"title": "EXP: Saved"}]))
        self.assertEqual(self.collect()["cases"][0]["status"], "NG")

    def test_flaky_missing_expectation_is_not_test(self):
        test = self.record("flaky", steps=[])
        test["results"].insert(0, {"status": "failed", "steps": [], "attachments": []})
        self.write_report(test)
        self.assertEqual(self.collect()["cases"][0]["status"], "Not test")

    def test_empty_expected_is_rejected(self):
        self.cases[0]["expected"] = []
        self.write_report()
        with self.assertRaises(ValueError):
            self.collect()
        self.assertFalse((self.run / "results.json").exists())

    def test_duplicate_cases_are_rejected(self):
        self.cases += copy.deepcopy(self.cases)
        with self.assertRaises(ValueError):
            self.collect()

    def test_duplicate_result_ids_fail_without_replacing_previous_results(self):
        self.write_report(); self.collect()
        previous = (self.run / "results.json").read_bytes()
        self.write_report(specs=[{"title": "TC-mock-0001 mock case", "tests": [self.record("unexpected", "failed"), self.record()]}])
        with self.assertRaisesRegex(ValueError, "duplicate result"):
            self.collect()
        self.assertEqual((self.run / "results.json").read_bytes(), previous)

    def test_multi_project_is_explicitly_rejected(self):
        self.cases.append({"id": "TC-mock-0002", "small": "second", "expected": ["Saved"]})
        self.write_report(specs=[{"title": "TC-mock-0001 mock case", "tests": [self.record(projectName="desktop")]},
                                 {"title": "TC-mock-0002 second", "tests": [self.record(projectName="mobile")]}])
        with self.assertRaisesRegex(ValueError, "multiple Playwright projects"):
            self.collect()

    def test_obsolete_and_unknown_results_are_quarantined(self):
        self.cases.append({"id": "TC-mock-0002", "obsolete": True})
        self.write_report(specs=[{"title": "TC-mock-0002 obsolete", "tests": [self.record()]},
                                 {"title": "TC-mock-0003 unknown", "tests": [self.record()]}])
        res = self.collect()
        self.assertEqual([c["id"] for c in res["cases"]], ["TC-mock-0001"])
        self.assertEqual([q["reason"] for q in res["quarantined"]], ["obsolete case", "unknown case"])
        self.assertFalse(res["readiness"]["ready"])

    def test_not_run_keeps_expected(self):
        c = self.collect()["cases"][0]
        self.assertEqual(c["expectations"], [{"text": "Saved", "status": "not asserted"}])
        self.assertIn("not asserted: Saved", self.page())

    def test_same_inputs_keep_verification_and_stable_evidence_names(self):
        self.write_report(); first = self.collect(); verified = self.apply()
        again = self.collect()
        self.assertEqual(again["run_revision"], first["run_revision"])
        self.assertEqual(again["cases"], verified["cases"])
        self.assertEqual(again["cases"][0]["status"], "OK")
        self.assertEqual([p.name for p in (self.run / "report/evidence/TC-mock-0001").iterdir()], ["response.json"])

    def test_same_evidence_bytes_at_new_source_path_keep_verification(self):
        test = self.record()
        original = self.root / "source-one.json"; original.write_text('{"saved": true}')
        test["results"][0]["attachments"] = [{"name": "response", "path": str(original), "contentType": "application/json"}]
        self.write_report(test); first = self.collect(); self.apply()
        moved = self.root / "source-two.json"; moved.write_bytes(original.read_bytes())
        test["results"][0]["attachments"][0]["path"] = str(moved)
        self.write_report(test)
        again = self.collect()
        self.assertEqual(again["run_revision"], first["run_revision"])
        self.assertEqual(again["cases"][0]["status"], "OK")

    def test_recollect_preserves_unconfirmed_verdict(self):
        self.write_report(); self.collect(); self.apply(self.packet(verdict="unconfirmed"))
        c = self.collect()["cases"][0]
        self.assertEqual((c["status"], c["verified"]), ("Pending", "unconfirmed"))

    def test_case_ids_cannot_escape_the_evidence_directory(self):
        self.cases[0]["id"] = "../outside"
        with self.assertRaisesRegex(ValueError, "case IDs"):
            self.collect()
        self.assertFalse((self.run / "report").exists())

    def test_changed_expected_invalidates_and_stale_verdict_is_atomic(self):
        self.write_report(); self.collect(); packet = self.packet(); self.apply(packet)
        self.cases[0]["expected"] = ["Different"]
        self.write_report(self.record(steps=[{"title": "EXP: Different"}]))
        changed = self.collect()
        self.assertEqual(changed["cases"][0]["status"], "Pending")
        before = (self.run / "results.json").read_bytes()
        with self.assertRaisesRegex(ValueError, "run_revision"):
            self.apply(packet)
        self.assertEqual((self.run / "results.json").read_bytes(), before)

    def test_changed_logical_result_invalidates(self):
        self.write_report(); first = self.collect(); self.apply()
        self.write_report(self.record(steps=[{"title": "EXP: Saved"}, {"title": "extra observation"}]))
        changed = self.collect()
        self.assertNotEqual(changed["run_revision"], first["run_revision"])
        self.assertEqual(changed["cases"][0]["status"], "Pending")

    def test_changed_input_evidence_invalidates(self):
        self.write_report(); first = self.collect(); self.apply()
        test = self.record()
        test["results"][0]["attachments"][0]["body"] = base64.b64encode(b'{"saved": false}').decode()
        self.write_report(test)
        changed = self.collect()
        self.assertNotEqual(changed["run_revision"], first["run_revision"])
        self.assertEqual(changed["cases"][0]["status"], "Pending")

    def test_modified_output_evidence_rejects_verdict_and_invalidates_report(self):
        self.write_report(); self.collect(); packet = self.packet(); self.apply(packet)
        (self.run / "report/evidence/TC-mock-0001/response.json").write_text("tampered mock")
        with self.assertRaisesRegex(ValueError, "evidence missing or changed"):
            self.apply(packet)
        self.assertIn("Verification invalidated", self.page())
        self.assertEqual(self.read()["cases"][0]["status"], "Pending")
        self.assertEqual(self.read()["cases"][0]["verified"], "invalidated")

    def test_deleted_output_evidence_rejects_verdict(self):
        self.write_report(); self.collect()
        (self.run / "report/evidence/TC-mock-0001/response.json").unlink()
        with self.assertRaisesRegex(ValueError, "evidence missing or changed"):
            self.apply()

    def test_saved_result_expectations_cannot_be_tampered(self):
        self.write_report(); self.collect()
        res = self.read(); res["cases"][0]["expectations"][0]["text"] = "Tampered"
        (self.run / "results.json").write_text(json.dumps(res))
        with self.assertRaisesRegex(ValueError, "result or case revision mismatch"):
            self.apply()

    def test_other_run_verdict_rejected_even_with_same_revision(self):
        self.write_report(); self.collect(); packet = self.packet(); packet["run_id"] = "other-run"
        with self.assertRaisesRegex(ValueError, "run_id"):
            self.apply(packet)

    def test_stale_case_revision_rejected_even_with_current_run_header(self):
        self.write_report(); self.collect(); packet = self.packet(); packet["cases"][0]["case_revision"] = "old-case"
        with self.assertRaisesRegex(ValueError, "stale verdict case/result"):
            self.apply(packet)

    def test_missing_verdict_remains_pending(self):
        self.write_report(); self.collect(); packet = self.packet(); packet["cases"] = []
        c = self.apply(packet)["cases"][0]
        self.assertEqual((c["status"], c["reason"]), ("Pending", "verifier: not checked"))

    def test_duplicate_or_unknown_verdict_rejected(self):
        self.write_report(); self.collect(); packet = self.packet(); packet["cases"] *= 2
        with self.assertRaisesRegex(ValueError, "duplicate, unknown"):
            self.apply(packet)
        packet["cases"] = [{**packet["cases"][0], "id": "TC-mock-0009"}]
        with self.assertRaisesRegex(ValueError, "duplicate, unknown"):
            self.apply(packet)

    def test_missing_evidence_cannot_be_confirmed(self):
        self.write_report(self.record(evidence=False)); self.collect()
        with self.assertRaisesRegex(ValueError, "absent evidence"):
            self.apply()

    def test_rerun_history_natural_order_and_notes_are_visible(self):
        self.write_report(self.record("unexpected", "failed"))
        self.write_report(name="pw-report-pass10.json")  # pass number, not file-name order: pass10 comes after pass2
        self.write_report(self.record("unexpected", "failed"), name="pw-report-pass2.json")
        os.utime(self.run / "pw-report.json", (2000000000, 2000000000))
        (self.run / "notes.md").write_text("Mock locator fix; assertions unchanged.")
        res = self.collect()
        self.assertEqual(res["cases"][0]["execution_status"], "OK")
        self.assertEqual([h["status"] for h in res["cases"][0]["history"]], ["NG", "NG", "OK"])
        page = self.page()
        self.assertIn("Execution history", page)
        self.assertIn("Mock locator fix", page)
        self.assertIn("d.hidden=!show||!x.r.classList.contains('open')", page)  # the filter hides a case's detail row with its row

    def test_dangling_trace_is_not_coverage(self):
        self.write_report(); self.collect()
        (self.root / "trace.json").write_text(json.dumps({"items": [{"id": "REQ-1", "tc": ["TC-missing-0009"]}]}))
        page = self.page()
        self.assertIn("0/1 spec items have valid test cases.", page)
        self.assertIn("Unknown case references (1)", page)

    def test_unknown_pass_report_name_is_refused(self):
        self.write_report(); self.collect()
        for name in ("pw-report-rerun1.json", "pw-report-pass1.json", "pw-report-final.json"):
            self.write_report(name=name)
            with self.assertRaisesRegex(ValueError, name):
                self.collect()
            (self.run / name).unlink()

    def test_malformed_attachment_leaves_no_partial_evidence_and_keeps_results(self):
        self.write_report(); self.collect(); self.apply()
        before = (self.run / "results.json").read_bytes()
        for bad in ({"contentType": "image/png", "body": "eA=="}, {"name": "shot", "contentType": "image/png", "body": "abc"}):
            test = self.record(); test["results"][0]["attachments"].append(bad)  # no name / bad base64
            self.write_report(test)
            with self.assertRaisesRegex(ValueError, "TC-mock-0001: malformed attachment in pw-report.json"):
                self.collect()
            self.assertEqual((self.run / "results.json").read_bytes(), before)
            self.assertEqual([p.name for p in (self.run / "report").iterdir()], ["evidence"])  # no evidence.tmp-* left behind
            self.assertEqual([p.name for p in (self.run / "report/evidence/TC-mock-0001").iterdir()], ["response.json"])
        self.assertNotIn("Verification invalidated", self.page())
        self.assertEqual(self.read()["cases"][0]["status"], "OK")

    def test_report_invalidates_only_the_tampered_case(self):
        self.cases.append({"id": "TC-mock-0002", "small": "second", "expected": ["Saved"]})
        self.write_report(specs=[{"title": "TC-mock-0001 mock case", "tests": [self.record()]},
                                 {"title": "TC-mock-0002 second", "tests": [self.record()]}])
        self.collect(); self.apply()
        (self.run / "report/evidence/TC-mock-0002/response.json").write_text("tampered mock")
        self.assertIn("Verification invalidated: TC-mock-0002: evidence missing or changed", self.page())
        first, second = self.read()["cases"]
        self.assertEqual((first["status"], first["verified"], first["verification"]["verdict"]), ("OK", "confirmed", "confirmed"))
        self.assertEqual((second["status"], second["verified"]), ("Pending", "invalidated"))
        self.assertEqual([c["status"] for c in self.collect()["cases"]], ["OK", "Pending"])  # the intact case carries over

    def test_metadata_cannot_forge_result_keys_and_is_read_from_run_metadata(self):
        self.write_report(); meta = self.root / "meta.json"
        for key in ("only", "verifier", "run_id", "cases"):
            meta.write_text(json.dumps({"feature": "Mock", key: ["TC-mock-0001"]}))
            with self.assertRaisesRegex(ValueError, key):
                self.collect(meta)
        self.assertFalse((self.run / "results.json").exists())
        meta.write_text(json.dumps({"feature": "Mock feature", "round": 2, "commits": {"FE": "abc1234"}, "run": "run-mock"}))
        res = self.collect(meta)
        res["feature"] = "Top-level alias"; (self.run / "results.json").write_text(json.dumps(res))  # not what the report shows
        page = self.page()
        for text in ("<h1>Mock feature</h1>", "Round 2", "FE abc1234", "run-mock"):
            self.assertIn(text, page)
        self.assertNotIn("Top-level alias", page)

    def test_subset_marker_is_bound_to_the_run_revision(self):
        self.cases.append({"id": "TC-mock-0002", "small": "second", "expected": ["Saved"]})
        self.write_report(); res = self.collect(only=["TC-mock-0001"])
        self.assertEqual((res["only"], [c["id"] for c in res["cases"]]), (["TC-mock-0001"], ["TC-mock-0001"]))
        for only, error in ((["TC-mock-0001", "TC-mock-0002"], "subset marker"), (["TC-mock-0001", "TC-mock-0001"], "subset marker"), (None, "run revision mismatch")):
            edited = {k: v for k, v in res.items() if k != "only"} | ({"only": only} if only else {})
            (self.run / "results.json").write_text(json.dumps(edited))
            with self.assertRaisesRegex(ValueError, error):
                self.apply(self.packet(res))
        full = self.collect()  # a full run that gains a marker naming every case is still another revision
        (self.run / "results.json").write_text(json.dumps({**full, "only": [c["id"] for c in full["cases"]]}))
        with self.assertRaisesRegex(ValueError, "run revision mismatch"):
            self.apply(self.packet(full))

    def test_malformed_packets_name_the_file(self):
        self.write_report(); self.collect(); packet = self.packet()
        for body in ("[]", "not json", '{"cases": {}}', json.dumps({**packet, "cases": [1]}), json.dumps({**packet, "cases": [{"id": ["x"]}]})):
            (self.root / "bad.json").write_text(body)
            with self.assertRaisesRegex(ValueError, "bad.json"):
                run_results.verdicts(self.run, self.root / "bad.json")
        with self.assertRaisesRegex(ValueError, "missing.json"):
            run_results.verdicts(self.run, self.root / "missing.json")
        self.assertEqual(self.read()["cases"][0]["status"], "Pending")

    def test_flaky_needs_final_attempt_evidence_and_local_only_is_labelled(self):
        test = self.record("flaky", evidence=False)
        test["results"].insert(0, {"status": "failed", "steps": [], "attachments": [
            {"name": "response", "contentType": "application/json", "body": base64.b64encode(b'{"saved": false}').decode()}]})
        self.write_report(test); res = self.collect()
        self.assertEqual((res["cases"][0]["execution_status"], [e["attempt"] for e in res["cases"][0]["evidence"]]), ("Flaky", ["attempt1"]))
        with self.assertRaisesRegex(ValueError, "absent evidence"):
            self.apply()
        self.write_report(); limit = run_results.MAX_BYTES; run_results.MAX_BYTES = 4
        try:
            res = self.collect()
        finally:
            run_results.MAX_BYTES = limit
        self.assertTrue(res["cases"][0]["evidence"][0]["local_only"])
        with self.assertRaisesRegex(ValueError, "absent evidence"):
            self.apply()
        self.assertIn("cannot be confirmed from this report", self.page())

    def test_malformed_results_file_is_rejected_not_crashed(self):
        self.write_report(); res = self.collect()
        for body in ("null", "[]", '"str"', '{"cases": null}', '{"cases": [1]}'):
            with self.assertRaisesRegex(ValueError, "malformed results.json"):
                run_results.validate_result_integrity(json.loads(body), self.run)
            (self.run / "results.json").write_text(body)
            with self.assertRaisesRegex(ValueError, "malformed results.json"):
                self.page()
        for key in ("result_revision", "case_revision", "case_snapshot", "evidence", "execution_status"):
            broken = copy.deepcopy(res); del broken["cases"][0][key]
            with self.assertRaisesRegex(ValueError, "TC-mock-0001"):
                run_results.validate_result_integrity(broken, self.run)
        broken = copy.deepcopy(res); del broken["run_id"]
        with self.assertRaisesRegex(ValueError, "incomplete results"):
            run_results.validate_result_integrity(broken, self.run)


if __name__ == "__main__":
    unittest.main()
