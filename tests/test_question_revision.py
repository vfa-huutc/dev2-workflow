"""Question identity and Excel round-trips using synthetic local data only."""
import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import qa_xlsx
from contracts import atomic_write_json
from workflow import Workflow


class QuestionRevisionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="dev2-question-revision-", dir="/private/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "questions.json"
        self.book = self.root / "QA.xlsx"
        self.q = {"no": "Q-001", "target": "Save", "spec_ref": "S-01-01", "type": "Unclear",
            "question": {"ja": "上限10件？", "en": "Limit 10?"}, "assumption": "At most 10",
            "answer": "Yes", "answered_by": "Mock PM", "status": "Closed", "resolution": "confirms"}

    def write(self, q=None, langs=("ja", "en")):
        atomic_write_json(self.source, {"questions": [self.q if q is None else q]})
        with contextlib.redirect_stdout(io.StringIO()):
            qa_xlsx.write(self.source, self.book, langs)
        return self.read()

    def read(self):
        capture = io.StringIO()
        with contextlib.redirect_stdout(capture):
            qa_xlsx.read(self.book)
        return json.loads(capture.getvalue())["questions"][0]

    def test_locale_selection_and_order_do_not_change_identity(self):
        revision = qa_xlsx.question_revision(self.q)
        for langs in (("ja", "en"), ("en",), ("en", "ja"), ("ja",)):
            with self.subTest(langs=langs):
                row = self.write(langs=langs)
                self.assertEqual(row["question"], self.q["question"])
                self.assertEqual(qa_xlsx.question_revision(row), revision)
                self.assertEqual(row["artifact_metadata"]["revision"], revision)
                self.assertFalse(row["artifact_metadata"]["needs_reconfirmation"])
                self.assertEqual(row["artifact_metadata"]["history"], [])
                self.assertEqual((row["answer"], row["answered_by"], row["status"]), ("Yes", "Mock PM", "Closed"))

    def test_unrendered_translation_change_invalidates_answer_and_keeps_history(self):
        initial = self.write(langs=("ja",))
        self.q["question"]["en"] = "Limit 20?"
        row = self.write(langs=("ja",))
        self.assertNotEqual(row["artifact_metadata"]["revision"], initial["artifact_metadata"]["revision"])
        self.assertEqual(row["artifact_metadata"]["revision"], qa_xlsx.question_revision(self.q))
        self.assertEqual(row["status"], "Needs reconfirmation")
        self.assertEqual(row["answer"], "Yes")
        self.assertEqual(row["artifact_metadata"]["history"][0]["question_fields"]["question"]["en"], "Limit 10?")
        self.assertEqual(len(self.write(langs=("ja",))["artifact_metadata"]["history"]), 1)

    def test_excel_representation_recovers_semantics_but_does_not_hide_edits(self):
        row = self.write(langs=("ja",))
        rendered = copy.deepcopy(row)
        rendered["question"] = "上限10件？"
        self.assertEqual(qa_xlsx.question_revision(rendered), qa_xlsx.question_revision(self.q))
        rendered["target"] = "Other target"
        self.assertNotEqual(qa_xlsx.question_revision(rendered), qa_xlsx.question_revision(self.q))
        wb = openpyxl.load_workbook(self.book)
        wb[qa_xlsx.SHEET].cell(2, qa_xlsx.COL["question"], "上限20件？")
        wb.save(self.book)
        edited = self.read()
        self.assertEqual(edited["question"], "上限20件？")
        self.assertEqual(edited["status"], "Needs reconfirmation")
        self.assertTrue(edited["artifact_metadata"]["needs_reconfirmation"])
        self.assertEqual(edited["artifact_metadata"]["revision"], qa_xlsx.question_revision(edited))
        self.assertNotEqual(qa_xlsx.question_revision(edited), qa_xlsx.question_revision(self.q))
        edited.update(status="Closed", reconfirmed_revision=qa_xlsx.question_revision(edited))
        confirmed = self.write(edited)
        self.assertEqual(confirmed["status"], "Closed")
        self.assertEqual(confirmed["answer"], "Yes")
        self.assertEqual(confirmed["artifact_metadata"]["history"][0]["question"]["question"], "上限10件？")

    def test_reconfirmation_round_trip_agrees_with_engine(self):
        flow = Workflow(self.root / "task")
        flow.init("mock", "documents-only", "cases")
        self.write()
        flow.ingest("questions", {"questions": [self.q]})
        self.q["question"] = {"ja": "上限20件？", "en": "Limit 20?"}
        flow.ingest("questions", {"questions": [self.q]})
        changed = self.write()
        self.assertEqual(flow.resume()["unresolved_questions"], ["Q-001"])
        self.q["reconfirmed_revision"] = changed["artifact_metadata"]["revision"]
        confirmed = self.write()
        self.assertEqual(confirmed["reconfirmed_revision"], self.q["reconfirmed_revision"])
        self.assertEqual(confirmed["status"], "Closed")
        flow.ingest("questions", {"questions": [self.q]})
        self.assertEqual(flow.resume()["unresolved_questions"], [])

        # A later confirmation imported from Excel uses the same token as raw JSON.
        self.q["question"]["en"] = "Limit 30?"
        flow.ingest("questions", {"questions": [self.q]})
        changed = self.write(langs=("ja",))
        changed.update(status="Closed", reconfirmed_revision=changed["artifact_metadata"]["revision"])
        confirmed = self.write(changed, langs=("en",))
        confirmed["resolution"] = "confirms"  # resolution is not an Excel column
        flow.ingest("questions", {"questions": [confirmed]})
        self.assertEqual(flow.resume()["unresolved_questions"], [])
        self.assertEqual(qa_xlsx.question_revision(confirmed), qa_xlsx.question_revision(self.q))

    def test_legacy_language_fields_and_id_alias_share_the_canonical_hash(self):
        legacy = {k: v for k, v in self.q.items() if k not in ("question", "no")}
        legacy.update(id="Q-001", question_en="Limit 10?", question_ja="上限10件？")
        self.assertEqual(qa_xlsx.question_revision(legacy), qa_xlsx.question_revision(self.q))
        row = self.write({**legacy, "no": legacy["id"]}, langs=("en",))
        self.assertEqual(row["question"], self.q["question"])
        self.assertEqual(qa_xlsx.question_revision(row), qa_xlsx.question_revision(self.q))

    def test_unversioned_multilingual_workbook_requires_one_reconfirmation(self):
        wb = qa_xlsx.new_book(("ja", "en"))
        for field, column in qa_xlsx.COL.items():
            value = qa_xlsx.question_text(self.q, ("ja", "en")) if field == "question" else self.q.get(field, "")
            wb[qa_xlsx.SHEET].cell(2, column, value)
        wb.save(self.book)
        row = self.write()
        self.assertEqual(row["status"], "Needs reconfirmation")
        self.assertEqual(row["answer"], "Yes")
        self.assertEqual(row["answered_by"], "Mock PM")
        self.assertEqual(len(row["artifact_metadata"]["history"]), 1)
        self.q["reconfirmed_revision"] = row["artifact_metadata"]["revision"]
        self.assertEqual(self.write()["status"], "Closed")

    def test_conflicting_json_answer_needs_an_explicit_replacement(self):
        flow = Workflow(self.root / "task")
        flow.init("mock", "documents-only", "cases")
        self.write()
        flow.ingest("questions", {"questions": [self.q]})
        self.q.update(question={"ja": "上限20件？", "en": "Limit 20?"}, answer="No, keep 10", answered_by="PM-new", resolution="contradicts")
        with self.assertRaisesRegex(ValueError, "answer_update"):
            self.write()
        self.assertEqual(self.read()["answer"], "Yes")
        self.q["answer_update"] = {"actor": "qa", "reason": "Copied from the client's own workbook"}
        row = self.write()
        self.assertEqual((row["answer"], row["answered_by"], row["status"]), ("No, keep 10", "PM-new", "Closed"))
        self.assertEqual(row["reconfirmed_revision"], qa_xlsx.question_revision(self.q))
        self.assertEqual([h["reason"] for h in row["artifact_metadata"]["history"]], ["question_changed", "answer_replaced"])
        self.assertEqual(row["artifact_metadata"]["history"][1]["previous_answer"], "Yes")
        flow.ingest("questions", {"questions": [{**row, "resolution": "contradicts"}]})
        stored = flow.input(flow.load(), "questions")["questions"][0]
        self.assertEqual((stored["answer"], stored["answered_by"], stored["status"]), ("No, keep 10", "PM-new", "Closed"))
        self.assertEqual(flow.resume()["unresolved_questions"], [])

    def test_retirement_and_reinstatement_decisions_reach_the_status_cell(self):
        self.q.update(status="Partial", resolution="partial")
        self.write()
        retired = {**self.q, "status": "Withdrawn", "retirement": {"actor": "pm", "reason": "Scope removed"}}
        self.assertEqual(self.write(retired)["status"], "Withdrawn")
        self.assertEqual(self.write({**self.q, "status": "Partial"})["status"], "Withdrawn")  # no decision: cell untouched
        reinstated = {**self.q, "status": "Partial", "reinstatement": {"actor": "pm", "reason": "Scope restored"}}
        row = self.write(reinstated)
        self.assertEqual(row["status"], "Partial")
        self.assertEqual([h["reason"] for h in row["artifact_metadata"]["history"]], ["retired", "reinstated"])

    def test_retirement_metadata_is_not_question_semantics(self):
        for status in ("Withdrawn", "Superseded"):
            retired = {**self.q, "status": status, "retirement": {"actor": "Mock PM", "reason": "Scope removed"}}
            self.assertEqual(qa_xlsx.question_revision(retired), qa_xlsx.question_revision(self.q))
        wb = qa_xlsx.new_book(("en",))
        statuses = next(dv.formula1 for dv in wb[qa_xlsx.SHEET].data_validations.dataValidation if "Needs reconfirmation" in dv.formula1)
        self.assertIn("Withdrawn", statuses)
        self.assertIn("Superseded", statuses)


if __name__ == "__main__":
    unittest.main()
