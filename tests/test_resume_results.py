"""Synthetic regression journeys for delayed verification and interrupted recollection."""
import contextlib
import copy
import io
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
from contracts import atomic_write_json
from test_workflow import JourneyFixture
import run_results
import workflow_cli


class ResumeResultsTests(JourneyFixture):
    def confirm(self, run):
        result = json.loads((run / 'results.json').read_text())
        atomic_write_json(run / 'verdicts.json', {
            **{key: result[key] for key in ('schema_version', 'run_id', 'run_revision')},
            'cases': [{**{key: case[key] for key in ('id', 'case_revision', 'result_revision')},
                       'verdict': 'confirmed', 'reason': 'Reviewed synthetic evidence'}
                      for case in result['cases'] if case['execution_status'] in run_results.SUCCESS]})
        with contextlib.redirect_stdout(io.StringIO()):
            run_results.verdicts(run, run / 'verdicts.json')

    def recollect(self, run, failed=True):
        report = json.loads((run / 'pw-report.json').read_text())
        report['suites'][0]['specs'] = report['suites'][0]['specs'][:1]
        test = report['suites'][0]['specs'][0]['tests'][0]
        test['status'] = 'unexpected' if failed else 'expected'
        test['results'][0]['status'] = 'failed' if failed else 'passed'
        if failed:
            test['results'][0]['steps'][0]['error'] = {'message': 'Synthetic retest mismatch'}
        atomic_write_json(run / 'pw-report-pass2.json', report)
        with contextlib.redirect_stdout(io.StringIO()):
            run_results.collect(run, run / 'cases.json', run / 'meta.json')

    def current(self):
        return self.flow.latest_results(self.flow.load())

    def update_metadata(self, run, **changes):
        metadata = json.loads((run / 'meta.json').read_text())
        atomic_write_json(run / 'meta.json', {**metadata, **changes})
        with contextlib.redirect_stdout(io.StringIO()):
            run_results.collect(run, run / 'cases.json', run / 'meta.json')
        self.confirm(run)

    def test_delayed_verdict_cannot_replace_a_newer_ng(self):
        self.prepare()
        old = self.run_mock(confirmed=False)
        self.run_mock(failed=('TC-mock-0001',))
        before = copy.deepcopy(self.flow.load()['runs'])
        self.confirm(old)
        self.assertTrue(self.flow.record_run(old)['recorded'])
        after = self.flow.load()['runs']
        self.assertEqual([r['run_id'] for r in after], [r['run_id'] for r in before])
        self.assertEqual([r['seq'] for r in after], [r['seq'] for r in before])
        self.assertEqual(self.current()['TC-mock-0001']['status'], 'NG')
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.flow.close('qa')

    def test_delayed_verdict_does_not_clear_newer_budget_exhaustion(self):
        self.prepare()
        old = self.run_mock(confirmed=False)
        self.run_mock(self.flow.plan('full', budget_seconds=1), elapsed=2)
        self.confirm(old)
        self.flow.record_run(old)
        self.assertEqual(self.flow.resume()['next_action'], 'budget_exhausted_incomplete')
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.flow.close('qa')

    def test_interrupted_recollect_blocks_done_and_record_run_recovers(self):
        self.prepare()
        run = self.run_mock()
        self.flow.close('qa')
        old_seq = self.flow.load()['runs'][0]['seq']
        self.recollect(run)
        current = self.current()
        self.assertEqual(current['TC-mock-0001']['status'], 'NG')
        self.assertTrue(all(c['reconcile_required'] for c in current.values()))
        self.assertNotIn(self.flow.resume()['next_action'], ('close_local', 'done_local'))
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.flow.close('qa')
        self.assertTrue(self.flow.record_run(run)['recorded'])
        self.assertGreater(self.flow.load()['runs'][0]['seq'], old_seq)
        self.assertFalse(any(c.get('reconcile_required') for c in self.current().values()))
        self.assertEqual(self.current()['TC-mock-0001']['status'], 'NG')

    def test_successful_recollect_requires_recording_even_after_verification(self):
        self.prepare()
        run = self.run_mock()
        self.recollect(run, failed=False)
        self.confirm(run)
        self.assertTrue(all(c['status'] == 'Pending' and c['reconcile_required'] for c in self.current().values()))
        self.flow.record_run(run)
        self.assertTrue(all(c['status'] == 'OK' for c in self.current().values()))
        self.assertEqual(self.flow.resume()['next_action'], 'close_local')

    def test_manual_newer_than_capture_cannot_hide_unrecorded_failure(self):
        self.prepare()
        run = self.run_mock()
        self.manual('TC-mock-0001')
        self.assertEqual(self.current()['TC-mock-0001']['origin'], 'Manual')
        self.recollect(run)
        current = self.current()['TC-mock-0001']
        self.assertEqual(current['status'], 'NG')
        self.assertTrue(current['reconcile_required'])
        self.assertNotEqual(current.get('origin'), 'Manual')

    def test_missing_live_results_invalidates_and_restoration_is_idempotent(self):
        self.prepare()
        run = self.run_mock()
        contents = (run / 'results.json').read_bytes()
        (run / 'results.json').unlink()
        self.assertTrue(all(c['status'] == 'Pending' and c['reconcile_required'] for c in self.current().values()))
        (run / 'results.json').write_bytes(contents)
        before = (self.root / 'task.json').read_bytes()
        self.assertFalse(self.flow.record_run(run)['recorded'])
        self.assertEqual((self.root / 'task.json').read_bytes(), before)
        self.assertTrue(all(c['status'] == 'OK' for c in self.current().values()))

    def test_verification_only_update_keeps_manual_order(self):
        self.prepare()
        run = self.run_mock(confirmed=False)
        self.manual('TC-mock-0001')
        old_seq = self.flow.load()['runs'][0]['seq']
        self.confirm(run)
        self.assertTrue(self.current()['TC-mock-0001']['reconcile_required'])
        self.flow.record_run(run)
        self.assertEqual(self.flow.load()['runs'][0]['seq'], old_seq)
        self.assertEqual(self.current()['TC-mock-0001']['origin'], 'Manual')

    def test_unrecorded_update_of_superseded_run_does_not_block_current_run(self):
        self.prepare()
        old = self.run_mock(confirmed=False)
        self.run_mock()
        self.confirm(old)
        self.assertTrue(all(c['status'] == 'OK' and not c.get('reconcile_required') for c in self.current().values()))
        self.assertEqual(self.flow.resume()['next_action'], 'close_local')

    def test_recollect_of_superseded_run_blocks_until_restored(self):
        self.prepare()
        old = self.run_mock()
        self.run_mock()
        previous = copy.deepcopy(self.flow.load()['runs'])
        self.flow.close('qa')
        self.recollect(old)
        current = self.current()['TC-mock-0001']
        self.assertEqual(current['status'], 'NG')
        self.assertTrue(current['reconcile_required'])
        self.assertEqual(current['run_id'], previous[0]['run_id'])
        self.assertEqual(current['run_dir'], str(old))
        self.assertEqual(self.flow.resume()['next_action'], 'reconcile_run')
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.flow.close('qa')
        # A superseded directory cannot host a new execution; previous runs stay immutable.
        with self.assertRaisesRegex(ValueError, 'newer selection'):
            self.flow.record_run(old)
        self.assertEqual(self.current()['TC-mock-0001']['status'], 'NG')
        # Recovery: drop the extra pass, then collect and verify the recorded execution again.
        (old / 'pw-report-pass2.json').unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            run_results.collect(old, old / 'cases.json', old / 'meta.json')
        self.confirm(old)
        self.flow.record_run(old)
        runs = self.flow.load()['runs']
        self.assertEqual([r['run_id'] for r in runs], [r['run_id'] for r in previous])
        self.assertEqual([r['seq'] for r in runs], [r['seq'] for r in previous])
        self.assertFalse(any(c.get('reconcile_required') for c in self.current().values()))
        self.assertEqual(self.flow.resume()['next_action'], 'close_local')

    def rebind_results(self, run, **metadata):
        """Forge provenance directly in results.json, bypassing the collector's pin, then re-verify."""
        result = json.loads((run / 'results.json').read_text())
        result['run_metadata'] = {**result['run_metadata'], **metadata}
        result.update(metadata)
        for case in result['cases']:
            if case['execution_status'] in run_results.SUCCESS:
                case.update(status='Pending', reason='verifier: not checked', note='verifier: not checked',
                            verification={'verdict': 'not_checked'})
                case.pop('verified', None)
        result['run_revision'] = run_results.run_revision(result)
        run_results.update_readiness(result)
        atomic_write_json(run / 'results.json', result)
        self.confirm(run)

    def change_spec_and_replan(self):
        self.spec['items'][0]['text'] = 'Save using the revised mock contract'
        self.flow.ingest('spec', self.spec)
        self.reconcile(); self.flow.finalize(); self.approve()
        return self.flow.plan('full')

    def test_collect_pins_selection_and_baseline_of_a_run_directory(self):
        self.prepare(); old = self.run_mock()
        selection = self.change_spec_and_replan()
        with self.assertRaisesRegex(ValueError, 'pinned'):
            self.update_metadata(old, selection_id=selection['selection_id'], baseline_revision=selection['baseline_revision'])
        self.assertEqual(self.flow.resume()['cases'][0]['status'], 'Not test')

    def test_never_recorded_run_cannot_be_collected_into_a_new_selection(self):
        self.prepare(); old = self.run_mock(record=False)
        selection = self.change_spec_and_replan()
        with self.assertRaisesRegex(ValueError, 'pinned'):
            self.update_metadata(old, selection_id=selection['selection_id'], baseline_revision=selection['baseline_revision'])
        self.assertEqual(self.flow.resume()['cases'][0]['status'], 'Not test')

    def test_recorded_execution_cannot_be_rebound_to_a_new_selection(self):
        self.prepare(); old = self.run_mock()
        selection = self.change_spec_and_replan()
        self.rebind_results(old, selection_id=selection['selection_id'], baseline_revision=selection['baseline_revision'])
        with self.assertRaisesRegex(ValueError, 'rebound'):
            self.flow.record_run(old)
        self.assertEqual(self.flow.resume()['cases'][0]['status'], 'Not test')
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.flow.close('qa')

    def test_late_first_record_of_an_older_selection_cannot_hide_a_newer_ng(self):
        self.prepare()
        old = self.run_mock(record=False)
        self.run_mock(failed=('TC-mock-0001',))
        self.assertTrue(self.flow.record_run(old)['recorded'])
        self.assertEqual([Path(r['run_dir']).name for r in self.flow.load()['runs']], ['r1', 'r2'])
        self.assertEqual(self.current()['TC-mock-0001']['status'], 'NG')
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.flow.close('qa')

    def test_a_selection_is_consumed_by_one_recorded_execution(self):
        self.prepare(); selection = self.flow.plan('full')
        self.run_mock(selection)
        again = self.run_mock(selection, failed=('TC-mock-0001',), record=False)
        with self.assertRaisesRegex(ValueError, 'already has a recorded execution'):
            self.flow.record_run(again)
        self.assertEqual(self.current()['TC-mock-0001']['status'], 'OK')

    def test_recorded_directory_cannot_be_recollected_under_a_new_run_id(self):
        self.prepare(); run = self.run_mock()
        (run / 'results.json').unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            run_results.collect(run, run / 'cases.json', run / 'meta.json')
        self.confirm(run)
        with self.assertRaisesRegex(ValueError, 'already recorded under run'):
            self.flow.record_run(run)
        self.assertTrue(all(c['reconcile_required'] for c in self.current().values()))
        atomic_write_json(run / 'results.json', self.flow.read_snapshot(self.flow.load()['runs'][0]['snapshot']))
        self.assertFalse(self.flow.record_run(run)['recorded'])
        self.assertTrue(all(c['status'] == 'OK' for c in self.current().values()))

    def test_metadata_only_recollect_keeps_older_execution_behind_newer_ng(self):
        self.prepare()
        old = self.run_mock(round_number=1)
        self.run_mock(failed=('TC-mock-0001',))
        before = copy.deepcopy(self.flow.load()['runs'])
        self.update_metadata(old, round=2, elapsed_seconds=3)
        # Updating bookkeeping is not an unrecorded execution, even before reconciliation.
        self.assertEqual(self.current()['TC-mock-0001']['status'], 'NG')
        self.assertFalse(any(c.get('reconcile_required') for c in self.current().values()))
        self.assertTrue(self.flow.record_run(old)['recorded'])
        after = self.flow.load()['runs']
        self.assertEqual([r['run_id'] for r in after], [r['run_id'] for r in before])
        self.assertEqual([r['seq'] for r in after], [r['seq'] for r in before])
        self.assertNotEqual(before[0]['run_revision'], after[0]['run_revision'])
        self.assertEqual(before[0]['execution_revision'], after[0]['execution_revision'])
        self.assertEqual(self.current()['TC-mock-0001']['status'], 'NG')
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.flow.close('qa')

    def test_metadata_only_recollect_keeps_newer_budget_failure(self):
        self.prepare()
        old = self.run_mock()
        self.run_mock(self.flow.plan('full', budget_seconds=1), elapsed=2)
        self.update_metadata(old, round=4, elapsed_seconds=0)
        self.flow.record_run(old)
        self.assertEqual(self.flow.resume()['next_action'], 'budget_exhausted_incomplete')

    def recover_prior_baseline(self, corruption):
        self.prepare()
        old = self.run_mock()
        self.spec['items'][0]['text'] = 'Save with the revised synthetic label'
        self.flow.ingest('spec', self.spec)
        self.reconcile()
        self.flow.finalize()
        self.approve()
        # TC2 remains reusable because only TC1's spec context changed.
        self.assertEqual(self.current()['TC-mock-0002']['status'], 'OK')
        if corruption == 'missing_results':
            (old / 'results.json').unlink()
        elif corruption == 'changed_results':
            self.recollect(old)
        else:
            result = json.loads((old / 'results.json').read_text())
            case = next(c for c in result['cases'] if c['id'] == 'TC-mock-0002')
            (old / 'report' / 'evidence' / case['id'] / case['evidence'][0]['file']).write_bytes(b'changed mock evidence')
        current = self.current()['TC-mock-0002']
        self.assertEqual(current['status'], 'Pending')
        self.assertTrue(current['retest_required'])
        self.assertFalse(current.get('reconcile_required'))
        self.assertIn('current-baseline', current['reason'])
        self.assertEqual(self.flow.resume()['run_sync'], [])
        with self.assertRaises((ValueError, FileNotFoundError)):
            self.flow.record_run(old)
        self.run_mock(self.flow.plan('full'))
        self.assertTrue(all(c['status'] == 'OK' and not c.get('retest_required') for c in self.current().values()))
        self.assertEqual(self.flow.resume()['next_action'], 'close_local')
        self.flow.close('qa')
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')

    def test_prior_baseline_missing_results_recovers_with_current_retest(self):
        self.recover_prior_baseline('missing_results')

    def test_prior_baseline_changed_results_recovers_with_current_retest(self):
        self.recover_prior_baseline('changed_results')

    def test_prior_baseline_changed_evidence_recovers_with_current_retest(self):
        self.recover_prior_baseline('changed_evidence')

    def test_lost_superseded_run_is_retired_explicitly(self):
        self.prepare(); old = self.run_mock(); self.run_mock()
        old_id = self.flow.load()['runs'][0]['run_id']
        os.rename(old, old.with_name('r1-moved'))
        self.assertEqual(self.flow.resume()['next_action'], 'reconcile_run')
        with self.assertRaisesRegex(ValueError, 'reconcile_run'): self.flow.plan('full')
        with self.assertRaisesRegex(ValueError, 'reason'): self.flow.retire_run(old_id, 'qa', ' ')
        with self.assertRaisesRegex(ValueError, 'Unknown recorded run'): self.flow.retire_run(str(old.with_name('r9')), 'qa', 'Lost')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            workflow_cli.main(['--workspace', str(self.root), 'retire-run', str(old), '--actor', 'qa', '--reason', 'Directory lost'])
        self.assertEqual(json.loads(out.getvalue()), {'run_id': old_id, 'retired': True})
        self.assertEqual(self.flow.resume()['next_action'], 'close_local')  # the newer run still proves both cases
        newest = self.run_mock()
        self.assertEqual(self.flow.retire_run(newest, 'qa', 'Environment was wrong; results discarded'), {'run_id': self.flow.load()['runs'][-1]['run_id'], 'retired': True})
        current = self.current()
        self.assertEqual({k: (v['status'], v.get('retest_required')) for k, v in current.items()},
                         {'TC-mock-0001': ('Pending', True), 'TC-mock-0002': ('Pending', True)})  # never OK again
        with self.assertRaisesRegex(ValueError, 'was retired'): self.flow.record_run(newest)
        self.assertEqual(self.flow.resume()['next_action'], 'review_results')
        self.assertEqual(self.flow.plan('affected')['selected'], ['TC-mock-0001', 'TC-mock-0002'])

    def test_retired_run_keeps_its_failure_visible(self):
        import task_lifecycle as lifecycle
        self.prepare(); run = self.run_mock(failed=('TC-mock-0001',))
        self.flow.retire_run(run, 'qa', 'Environment was wrong')
        current = self.current()
        self.assertEqual((current['TC-mock-0001']['status'], current['TC-mock-0001'].get('retest_required')), ('NG', True))
        with self.assertRaisesRegex(ValueError, 'Cannot override an automated NG'): self.manual('TC-mock-0001')

    def test_legacy_schema1_verdicts_apply_unbound_and_never_record(self):
        self.prepare(); run = self.run_mock(confirmed=False, record=False)
        atomic_write_json(run / 'legacy-verdicts.json', {'cases': [{'id': 'TC-mock-0001', 'verdict': 'confirmed', 'reason': 'Looked at the evidence'},
                                                                   {'id': 'TC-mock-0002', 'verdict': 'confirmed', 'reason': 'Looked at the evidence'}]})
        with contextlib.redirect_stdout(io.StringIO()):
            run_results.verdicts(run, run / 'legacy-verdicts.json')
        result = json.loads((run / 'results.json').read_text())
        self.assertEqual([c['status'] for c in result['cases']], ['OK', 'OK'])
        self.assertTrue(all(c['verification']['unbound'] for c in result['cases']))
        self.assertEqual(result['verifier']['unbound'], 2)
        with self.assertRaisesRegex(ValueError, 'Legacy schema-1 verdicts'): self.flow.record_run(run)

    def test_malformed_results_file_needs_reconciliation_not_a_crash(self):
        self.prepare(); run = self.run_mock()
        for text in ('null', '[]', '"x"', '{"cases": null}', '{"cases": [1]}'):
            (run / 'results.json').write_text(text)
            self.assertEqual(self.flow.resume()['next_action'], 'reconcile_run', text)

    def test_missing_snapshot_is_restored_by_record_run(self):
        self.prepare(); run = self.run_mock()
        snapshot = self.root / self.flow.load()['runs'][0]['snapshot']['path']
        snapshot.unlink()
        self.assertEqual(self.flow.resume()['next_action'], 'reconcile_run')
        self.assertFalse(self.flow.record_run(run)['recorded'])
        self.assertTrue(snapshot.exists())
        self.assertEqual(self.flow.resume()['next_action'], 'close_local')


if __name__ == '__main__':
    unittest.main()
