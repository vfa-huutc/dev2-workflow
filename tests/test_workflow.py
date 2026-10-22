"""Local synthetic journeys only. No skills, subprocesses, network or application code."""
import base64
import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
from contracts import atomic_write_json, case_revision, workspace_lock
from workflow import Workflow
import run_results
import task_lifecycle as lifecycle
import workflow_cli


class JourneyFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='dev2-workflow-test-', dir='/private/tmp')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.flow = Workflow(self.root)
        self.count = 0
        self.spec = {'items': [{'id': 'S-01-01', 'text': 'Save the mock record'},
                               {'id': 'S-02-01', 'text': 'Show the mock record'}]}
        self.cases = {'cases': [
            {'id': 'TC-mock-0001', 'small': 'Save', 'expected': ['Saved'], 'kind': 'happy', 'trace': 'S-01-01', 'type': 'api'},
            {'id': 'TC-mock-0002', 'small': 'Show', 'expected': ['Shown'], 'kind': 'happy', 'trace': 'S-02-01', 'type': 'batch'}]}

    def put(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str): path.write_text(data)
        else: atomic_write_json(path, data)
        return path

    def prepare(self, goal='verify', mode='documents-only', config=None):
        self.flow.init('mock', mode, goal, config)
        self.flow.ingest('spec', self.spec)
        self.flow.ingest('cases', self.cases)
        self.flow.ingest('coverage', {'text': '\n'.join(
            '- ' + item['id'] + ' ' + kind + ': n/a — synthetic contract fixture' for item in self.spec['items']
            for kind in ('edge', 'boundary', 'negative'))})
        self.flow.finalize()
        self.approve()

    def approve(self):
        state = self.flow.load()
        baseline = self.flow.baseline(state)
        proof = self.put('audit-' + baseline + '.json', {'schema_version': 1, 'author': 'independent-mock-reviewer',
            'baseline_revision': baseline, 'source_spec_revision': state['inputs']['spec']['revision'], 'findings': []})
        return self.flow.approve('audit', 'qa-reviewer', proof, baseline)

    def reconcile(self):
        changes = self.flow.load()['changes']
        self.flow.reconcile([{'id': k, 'input_revision': v['input_revision'], 'action': 'keep',
            'reason': 'Reviewed mock input; this Expected still applies'} for k, v in changes.items()], 'qa-reviewer')

    def run_mock(self, selection=None, failed=(), confirmed=True, elapsed=1, unknown=False, record=True, round_number=None):
        selection = selection or self.flow.plan('full')
        self.count += 1
        run = self.root / ('runs/r' + str(self.count)); run.mkdir(parents=True)
        current = self.flow.active_cases(self.flow.load())
        cases = [current[cid] for cid in selection['selected']]
        specs = []
        for c in cases:
            fail = c['id'] in failed
            specs.append({'title': c['id'] + ' ' + c['small'], 'tests': [{'status': 'unexpected' if fail else 'expected',
                'results': [{'status': 'failed' if fail else 'passed', 'steps': [
                    {'title': 'EXP: ' + exp, **({'error': {'message': 'synthetic failure'}} if fail else {})} for exp in c['expected']],
                    'attachments': [{'name': 'response', 'contentType': 'application/json',
                        'body': base64.b64encode(b'{"synthetic":true}').decode()}]}]}]})
        if unknown:
            extra = copy.deepcopy(specs[0]); extra['title'] = 'TC-mock-9999 unknown'; specs.append(extra)
        atomic_write_json(run / 'pw-report.json', {'suites': [{'specs': specs}]})
        atomic_write_json(run / 'cases.json', {'cases': cases})
        atomic_write_json(run / 'meta.json', {'selection_id': selection['selection_id'],
            'baseline_revision': selection['baseline_revision'], 'elapsed_seconds': elapsed, 'round': round_number})
        with contextlib.redirect_stdout(io.StringIO()):
            run_results.collect(run, run / 'cases.json', run / 'meta.json')
            result = json.loads((run / 'results.json').read_text())
            if confirmed:
                atomic_write_json(run / 'verdicts.json', {**{k: result[k] for k in ('schema_version', 'run_id', 'run_revision')},
                    'cases': [{**{k: c[k] for k in ('id', 'case_revision', 'result_revision')},
                        'verdict': 'confirmed', 'reason': 'Inspected synthetic fixture evidence'} for c in result['cases'] if c['execution_status'] in run_results.SUCCESS]})
                run_results.verdicts(run, run / 'verdicts.json')
        if record: self.flow.record_run(run)
        return run

    def manual(self, cid):
        state = self.flow.load(); c = self.flow.active_cases(state)[cid]
        evidence = self.put('manual-' + cid + '.txt', 'Synthetic expected observation')
        return lifecycle.manual(self.flow, {'id': cid, 'case_revision': case_revision(c),
            'context_revision': self.flow.case_context(state, c), 'actor': 'human-qa', 'verdict': 'confirmed',
            'expectations': [{'text': e, 'verdict': 'confirmed', 'evidence': [evidence.name]} for e in c['expected']]})


class WorkflowTests(JourneyFixture):
    def test_documents_default_needs_no_install_or_execution(self):
        self.prepare('cases')
        status = self.flow.resume()
        self.assertEqual(status['next_action'], 'close_local')
        self.assertEqual(status['mode'], 'documents-only')
        self.assertFalse(any(status['capabilities'].values()))
        closure = self.flow.close('qa')
        output = self.root / closure['path']
        self.assertTrue((output / 'QA.xlsx').is_file())
        self.assertFalse(json.loads((output / 'summary.json').read_text())['test_execution_claimed'])
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')
        self.assertEqual(self.flow.close('qa'), closure)

    def test_mock_api_and_batch_run_complete_local(self):
        self.prepare(mode='attach-existing-local')
        self.run_mock()
        closure = self.flow.close('qa')
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')
        self.assertTrue((self.root / closure['path'] / 'Testcase.xlsx').is_file())
        self.assertEqual(len(json.loads((self.root / closure['path'] / 'summary.json').read_text())['results']), 2)
        state = self.flow.load()
        artifacts = self.root / state['finalized']['path']
        self.assertIn('case_revision', (artifacts / 'cases.gen.ts').read_text())
        self.assertEqual(json.loads((artifacts / 'trace.json').read_text())['items'][0]['tc'], ['TC-mock-0001'])

    def test_unverified_success_cannot_close(self):
        self.prepare(); self.run_mock(confirmed=False)
        self.assertEqual(self.flow.resume()['next_action'], 'review_results')
        with self.assertRaisesRegex(ValueError, 'incomplete'): self.flow.close('qa')

    def test_stale_spec_reconciles_and_changed_plan_selects_context(self):
        self.prepare(); self.run_mock()
        self.spec['items'][0]['text'] = 'Save using the revised label'
        result = self.flow.ingest('spec', self.spec)
        self.assertEqual(result['affected_cases'], ['TC-mock-0001'])
        with self.assertRaisesRegex(ValueError, 'reconciliation'): self.flow.finalize()
        self.reconcile(); self.flow.finalize(); self.approve()
        self.assertEqual(self.flow.plan('changed')['selected'], ['TC-mock-0001'])
        self.assertEqual(self.flow.resume()['cases'][1]['status'], 'OK')

    def test_late_partial_and_contradictory_answer_invalidates_baseline(self):
        self.prepare()
        q = {'id': 'Q-001', 'items': ['S-01-01'], 'question': 'Allow duplicates?', 'status': 'Partial', 'answer': 'Maybe', 'resolution': 'partial'}
        self.flow.ingest('questions', {'questions': [q]})
        with self.assertRaisesRegex(ValueError, 'assumption'): self.flow.finalize()
        self.cases['cases'][0]['assumption'] = True
        self.flow.ingest('cases', self.cases); self.flow.finalize(); self.approve()
        self.assertEqual(self.flow.resume()['next_action'], 'answer_questions_or_approve_assumptions')
        self.flow.approve('assumptions', 'pm', revision=self.flow.resume()['baseline_revision'])
        self.run_mock()
        q.update(answer='Never allow duplicates', status='Closed', resolution='contradicts')
        result = self.flow.ingest('questions', {'questions': [q]})
        self.assertEqual(result['affected_cases'], ['TC-mock-0001'])
        self.assertEqual(self.flow.resume()['cases'][0]['status'], 'Not test')
        self.assertFalse(self.flow.approval_valid(self.flow.load(), 'audit'))

    def test_question_edit_cannot_reuse_closed_answer(self):
        self.prepare()
        q = {'id': 'Q-001', 'items': ['S-01-01'], 'question': 'Limit 10?', 'answer': 'Yes', 'status': 'Closed', 'resolution': 'confirms'}
        self.flow.ingest('questions', {'questions': [q]})
        q['question'] = 'Limit 20?'
        self.flow.ingest('questions', {'questions': [q]})
        self.assertEqual(self.flow.resume()['unresolved_questions'], ['Q-001'])

    def test_removed_requirement_cannot_be_kept_as_active_trace(self):
        self.prepare()
        self.spec['items'].pop()
        self.flow.ingest('spec', self.spec)
        with self.assertRaisesRegex(ValueError, 'Unknown|unknown'): self.flow.finalize()

    def test_exact_revision_and_independent_audit_are_required(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError, 'exact reviewed'): self.flow.approve('audit', 'qa', revision='old')
        state = self.flow.load(); baseline = self.flow.baseline(state)
        bad = self.put('bad-audit.json', {'schema_version': 1, 'author': 'qa', 'baseline_revision': baseline,
            'source_spec_revision': state['inputs']['spec']['revision'], 'findings': []})
        with self.assertRaisesRegex(ValueError, 'independent'): self.flow.approve('audit', 'qa', bad, baseline)

    def test_finalize_is_atomic_on_failure(self):
        self.prepare(); before = (self.root / 'task.json').read_bytes()
        with patch('tc_xlsx.write', side_effect=RuntimeError('mock interrupted export')):
            with self.assertRaises(RuntimeError): self.flow.finalize()
        self.assertEqual((self.root / 'task.json').read_bytes(), before)
        self.assertTrue(self.flow.finalized_valid(self.flow.load()))

    def test_resume_ingest_and_record_are_idempotent_and_lock_is_exclusive(self):
        self.prepare(); before = (self.root / 'task.json').read_bytes()
        self.flow.resume(); self.flow.ingest('cases', self.cases)
        self.assertEqual((self.root / 'task.json').read_bytes(), before)
        with workspace_lock(self.root):
            with self.assertRaisesRegex(ValueError, 'locked|lock'): self.flow.ingest('cases', self.cases)
        run = self.run_mock(); before = (self.root / 'task.json').read_bytes()
        self.assertFalse(self.flow.record_run(run)['recorded'])
        self.assertEqual((self.root / 'task.json').read_bytes(), before)

    def test_budget_exhaustion_is_incomplete(self):
        self.prepare()
        self.run_mock(self.flow.plan(budget_seconds=1), elapsed=2)
        self.assertEqual(self.flow.resume()['next_action'], 'budget_exhausted_incomplete')
        with self.assertRaises(ValueError): self.flow.close('qa')

    def test_quarantined_report_cannot_be_recorded(self):
        self.prepare(); run = self.run_mock(unknown=True, record=False)
        with self.assertRaisesRegex(ValueError, 'Quarantined'): self.flow.record_run(run)

    def test_source_drift_blocks_completion_and_can_be_reingested(self):
        source = self.put('spec/mock.md', 'Mock specification v1')
        self.spec['sources'] = ['spec/mock.md']
        self.prepare('cases'); source.write_text('Mock specification v2')
        self.assertEqual(self.flow.resume()['next_action'], 'ingest_changed_spec_sources')
        with self.assertRaises(ValueError): self.flow.close('qa')
        self.flow.ingest('spec', self.spec)
        self.assertEqual(self.flow.resume()['next_action'], 'reconcile_or_finalize')

    def test_configuration_and_finalized_artifact_drift_block_use(self):
        import tc_xlsx
        custom = self.put('layout.json', tc_xlsx.DEFAULT_LAYOUT)
        self.prepare(config={'testcase_layout': 'layout.json'})
        custom.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'configuration file changed'): self.flow.resume()

    def test_changed_prior_workbook_is_not_silently_reused(self):
        self.prepare(); state = self.flow.load()
        (self.root / state['finalized']['path'] / 'Testcase.xlsx').write_bytes(b'mock changed workbook')
        self.assertEqual(self.flow.resume()['next_action'], 'reconcile_or_finalize')
        with self.assertRaisesRegex(ValueError, 'Previous workbook'): self.flow.finalize()

    def test_export_tamper_invalidates_done_and_close_repairs_new_export(self):
        self.prepare('cases'); first = self.flow.close('qa')
        (self.root / first['path'] / 'summary.json').write_text('{}')
        self.assertEqual(self.flow.resume()['next_action'], 'close_local')
        self.assertNotEqual(self.flow.close('qa')['path'], first['path'])

    def test_manual_needs_every_expected_and_newer_ng_wins(self):
        self.prepare(); self.manual('TC-mock-0001')
        self.run_mock(failed=('TC-mock-0001',))
        self.assertEqual(self.flow.latest_results(self.flow.load())['TC-mock-0001']['status'], 'NG')
        with self.assertRaisesRegex(ValueError, 'automated NG'): self.manual('TC-mock-0001')

    def test_manual_evidence_mutation_invalidates_verified_ok(self):
        self.prepare(); self.manual('TC-mock-0001'); self.manual('TC-mock-0002')
        self.assertEqual(self.flow.resume()['next_action'], 'close_local')
        self.put('manual-TC-mock-0001.txt', 'Changed observation')
        self.assertNotEqual(self.flow.resume()['next_action'], 'close_local')

    def test_manual_completion_preserves_human_identity_in_excel(self):
        import openpyxl
        self.prepare(); self.manual('TC-mock-0001'); self.manual('TC-mock-0002')
        closure = self.flow.close('qa')
        workbook = openpyxl.load_workbook(self.root / closure['path'] / 'Testcase.xlsx')
        self.assertEqual(workbook['Testcase_mock']['J4'].value, 'human-qa')
        self.assertIn('Manual verification', workbook['Testcase_mock']['L4'].value)

    def test_manual_incomplete_expectations_are_rejected(self):
        self.prepare(); state = self.flow.load(); case = self.cases['cases'][0]
        with self.assertRaisesRegex(ValueError, 'Every Expected'):
            lifecycle.manual(self.flow, {'id': case['id'], 'case_revision': case_revision(case),
                'context_revision': self.flow.case_context(state, case), 'actor': 'qa', 'verdict': 'confirmed', 'expectations': []})

    def test_stale_selection_cannot_record_after_input_change(self):
        self.prepare(); run = self.run_mock(record=False)
        self.flow.ingest('coverage', {'text': '\n'.join('- ' + i['id'] + ' all: n/a — fixture waiver reviewed' for i in self.spec['items'])})
        self.flow.finalize(); self.approve()
        with self.assertRaisesRegex(ValueError, 'provenance'): self.flow.record_run(run)

    def test_top_level_metadata_cannot_bypass_budget_or_selection_provenance(self):
        self.prepare(); run = self.run_mock(self.flow.plan(budget_seconds=1), elapsed=2, record=False)
        data = json.loads((run / 'results.json').read_text()); data['elapsed_seconds'] = 0
        atomic_write_json(run / 'results.json', data)
        with self.assertRaisesRegex(ValueError, 'fingerprinted provenance'): self.flow.record_run(run)

    def test_case_ids_cannot_disappear_from_updated_inputs(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError, 'obsolete=true'):
            self.flow.ingest('cases', {'cases': self.cases['cases'][:1]})

    def test_close_respects_run_round_and_explicit_export_round(self):
        import openpyxl
        self.prepare(); self.run_mock(round_number=2)
        closure = self.flow.close('qa')
        sheet = openpyxl.load_workbook(self.root / closure['path'] / 'Testcase.xlsx')['Testcase_mock']
        self.assertEqual(sheet['O4'].value, 'OK')
        self.assertNotEqual(sheet['K4'].value, 'OK')
        self.assertEqual(self.flow.close('qa', '3')['round'], '3')
        with self.assertRaisesRegex(ValueError, 'Unknown Excel round'): self.flow.close('qa', '99')

    def test_cli_documents_journey_and_rejected_legacy_state(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            workflow_cli.main(['--workspace', str(self.root), 'init', 'mock', '--goal', 'analyze'])
        self.assertEqual(json.loads(output.getvalue())['next_action'], 'ingest_spec')
        self.flow.ingest('spec', self.spec)
        self.flow.approve('analysis', 'qa', revision=self.flow.resume()['baseline_revision'])
        self.flow.close('qa')
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')
        self.put('task.json', {'schema_version': 0})
        with self.assertRaisesRegex(ValueError, 'legacy task'): self.flow.resume()


if __name__ == '__main__':
    unittest.main()
