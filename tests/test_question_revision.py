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
        tmp = tempfile.TemporaryDirectory(prefix="dev2-question-revision-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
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
        self.q["answer_update"] = {"actor": "qa", "reason": "Copied from the client's own workbook", "replaces": "Yes"}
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
        statuses = next(dv.formula1 for dv in wb[qa_xlsx.SHEET].data_validations.dataValidation if "Closed" in dv.formula1)
        for engine_only in ("Withdrawn", "Superseded", "Needs reconfirmation"):  # decisions, not client dropdown choices
            self.assertNotIn(engine_only, statuses)

    def cell(self, key, value):
        wb = openpyxl.load_workbook(self.book); ws = wb[qa_xlsx.SHEET]
        ws.cell(2, qa_xlsx.columns(ws)[key]).value = value
        wb.save(self.book)

    def test_answer_update_is_one_shot_and_quotes_the_replaced_answer(self):
        self.write()
        self.q.update(answer="No, keep 10", resolution="contradicts")
        self.q["answer_update"] = {"actor": "qa", "reason": "Client corrected it by mail"}
        with self.assertRaisesRegex(ValueError, "replaces"): self.write()
        self.q["answer_update"]["replaces"] = "Yes"
        self.assertEqual(self.write()["answer"], "No, keep 10")
        self.assertEqual(self.write()["answer"], "No, keep 10")  # a repeat of the applied update is a no-op
        self.cell("answer", "Actually 20 is fine")  # a newer client answer arrives
        with self.assertRaisesRegex(ValueError, "newer client answer"): self.write()  # the stale update must not clobber it
        self.assertEqual(self.read()["answer"], "Actually 20 is fine")
        self.q["answer_update"]["replaces"] = "Actually 20 is fine"; self.q["answer"] = "Final: 20"
        self.assertEqual(self.write()["answer"], "Final: 20")

    def test_client_inserted_column_does_not_misattribute_cells(self):
        self.write()
        wb = openpyxl.load_workbook(self.book); ws = wb[qa_xlsx.SHEET]; answer_col = qa_xlsx.columns(ws)["answer"]
        ws.insert_cols(answer_col); ws.cell(1, answer_col, "Remarks"); ws.cell(2, answer_col, "see mail"); wb.save(self.book)
        row = self.read()
        self.assertEqual((row["answer"], row["answered_by"], row["status"]), ("Yes", "Mock PM", "Closed"))
        self.write()
        ws = openpyxl.load_workbook(self.book)[qa_xlsx.SHEET]
        self.assertEqual((ws.cell(2, answer_col).value, ws.cell(2, qa_xlsx.columns(ws)["status"]).value), ("see mail", "Closed"))
        wb = openpyxl.load_workbook(self.book); ws = wb[qa_xlsx.SHEET]; ws.cell(1, qa_xlsx.columns(ws)["status"], "Progress"); wb.save(self.book)
        with self.assertRaisesRegex(ValueError, "missing columns \\['status'\\]"): self.read()

    def test_writer_status_is_updatable_but_client_status_is_not(self):
        q = {k: v for k, v in self.q.items() if k not in ("answer", "answered_by")}; q["status"] = "Open"
        self.assertEqual(self.write(q)["status"], "Open")
        self.cell("answer", "Yes")  # the client answers but leaves the status alone
        self.assertEqual(self.write({**q, "answer": "Yes", "status": "Closed", "resolution": "confirms"})["status"], "Closed")
        self.cell("status", "Answered")  # the client's own status edit is theirs
        self.assertEqual(self.write({**q, "answer": "Yes", "status": "Open"})["status"], "Answered")

    def test_cleared_answer_and_edited_question_are_read_not_overwritten(self):
        self.write()
        self.cell("answer", None)
        with self.assertRaisesRegex(ValueError, "cleared"): self.write()
        self.assertEqual(self.read()["answer"], "")
        q = {k: v for k, v in self.q.items() if k not in ("answer", "answered_by")}; q["status"] = "Open"
        row = self.write(q)
        self.assertEqual((row["answer"], row["status"], row["artifact_metadata"]["history"][-1]["reason"]), ("", "Open", "answer_cleared"))
        self.cell("question", "Limit 10 or 20?")
        with self.assertRaisesRegex(ValueError, "edited in the workbook"): self.write(q)
        self.assertEqual(self.read()["question"], "Limit 10 or 20?")

    def test_closed_never_reopens_from_a_stale_json(self):
        import tc_xlsx
        partial = {**self.q, "status": "Partial", "resolution": "partial"}
        self.assertEqual(self.write(partial)["status"], "Partial")  # the writer advances the status it wrote itself
        self.assertEqual(self.write()["status"], "Closed")
        self.assertEqual(self.write({**self.q, "status": "Answered"})["status"], "Closed")
        self.assertEqual(self.write(partial)["status"], "Closed")  # reopening is a decision or a new answer, never a stale JSON
        # a workbook written before status_written existed: Partial/Open read as the writer's, Answered/Closed as the client's
        q2 = {**partial, "no": "Q-002"}
        self.write(q2)
        def strip(no):
            meta = tc_xlsx.load_metadata(self.book); meta[("question", qa_xlsx.SHEET, no)].pop("status_written"); tc_xlsx.save_metadata(self.book, meta)
        def status(no):
            return next(r for r in qa_xlsx.rows(self.book) if r["no"] == no)["status"]
        strip("Q-002"); self.write({**q2, "status": "Answered"})
        self.assertEqual(status("Q-002"), "Answered")
        wb = openpyxl.load_workbook(self.book); ws = wb[qa_xlsx.SHEET]; ws.cell(3, qa_xlsx.columns(ws)["status"], "Closed"); wb.save(self.book)
        strip("Q-002"); self.write({**q2, "status": "Answered"})
        self.assertEqual(status("Q-002"), "Closed")

    def test_engine_fields_survive_an_unmerged_read(self):
        row = self.write({**self.q, "items": ["S-01-01"]})
        self.assertEqual(row["items"], ["S-01-01"])
        with self.assertRaisesRegex(ValueError, "retirement decision"): self.write({**self.q, "status": "Withdrawn"})


if __name__ == "__main__":
    unittest.main()
