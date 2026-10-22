"""Regression and recovery journeys for audit findings F3–F8; synthetic local inputs only."""
import copy
import contextlib
import io
import json
import unittest
from test_workflow import JourneyFixture
import test_task_lifecycle as lifecycle_fixtures
from contracts import atomic_write_json, case_revision
import task_lifecycle as lifecycle
import workflow_cli


class ReauditWorkflowTests(JourneyFixture):
    impact = lifecycle_fixtures.LifecycleTests.impact
    issue = lifecycle_fixtures.LifecycleTests.issue
    propose_and_review = lifecycle_fixtures.LifecycleTests.propose_and_review

    def partial_question(self):
        q = {'id': 'Q-001', 'items': ['S-01-01'], 'question': 'May the mock record be duplicated?',
             'status': 'Partial', 'answer': 'Only some types', 'resolution': 'partial'}
        self.flow.ingest('questions', {'questions': [q]})
        self.cases['cases'][0]['assumption'] = True
        self.flow.ingest('cases', self.cases); self.flow.finalize(); self.approve()
        return q

    def obsolete_first(self):
        self.spec['items'] = self.spec['items'][1:]
        self.flow.ingest('spec', self.spec)
        self.cases['cases'][0]['obsolete'] = True
        self.flow.ingest('cases', self.cases)
        self.flow.ingest('coverage', {'text': '\n'.join('- S-02-01 ' + k + ': n/a — mock has no numeric boundaries'
                                                       for k in ('edge', 'boundary', 'negative'))})
        self.flow.finalize(); self.approve()

    def test_f3_downstream_old_ok_cannot_close_and_full_retest_recovers(self):
        self.prepare(goal='change'); self.run_mock()
        self.propose_and_review('product_defect')
        self.assertEqual(self.flow.plan('affected')['selected'], ['TC-mock-0001', 'TC-mock-0002'])
        self.manual('TC-mock-0001')
        self.assertNotEqual(self.flow.latest_results(self.flow.load()).get('TC-mock-0002', {}).get('status'), 'OK')
        with self.assertRaisesRegex(ValueError, 'retest'): lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Direct case checked')
        with self.assertRaises(ValueError): self.flow.close('qa')
        self.run_mock(self.flow.plan('affected'))
        lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Both direct and downstream verified')
        self.flow.close('qa')
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')

    def test_f3_smoke_case_is_part_of_patch_closure_scope(self):
        self.prepare(goal='change', config={'smoke_cases': ['TC-mock-0002']}); self.run_mock()
        self.propose_and_review('test_defect'); self.manual('TC-mock-0001')
        self.assertEqual(self.flow.load()['issues']['BUG-1']['retest']['cases'], ['TC-mock-0001', 'TC-mock-0002'])
        with self.assertRaisesRegex(ValueError, 'retest'): lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Direct-only')

    def test_f3_changed_impact_proof_invalidates_closed_issue(self):
        self.prepare(goal='change'); self.propose_and_review(); self.run_mock()
        lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Current results checked')
        self.flow.close('qa'); self.put('map-evidence.txt', 'New map content')
        self.assertEqual(self.flow.resume()['next_action'], 'resolve_issues')

    def test_f4_omitted_partial_question_is_rejected_without_mutating_state(self):
        self.prepare('cases'); self.partial_question()
        before = (self.root / 'task.json').read_bytes()
        with self.assertRaisesRegex(ValueError, 'retire-question'):
            self.flow.ingest('questions', {'questions': []})
        self.assertEqual(before, (self.root / 'task.json').read_bytes())
        self.assertEqual(self.flow.resume()['next_action'], 'answer_questions_or_approve_assumptions')

    def test_f4_explicit_retirement_keeps_history_and_assumption_gate(self):
        self.prepare('cases'); self.partial_question()
        with self.assertRaisesRegex(ValueError, 'exact baseline'):
            self.flow.retire_question('Q-001', 'pm', 'Not applicable', 'old')
        self.flow.retire_question('Q-001', 'pm', 'Client withdrew this question', self.flow.resume()['baseline_revision'])
        self.reconcile(); self.flow.finalize(); self.approve()
        self.assertEqual(self.flow.resume()['unresolved_questions'], [])
        self.assertEqual(self.flow.resume()['next_action'], 'answer_questions_or_approve_assumptions')
        q = self.flow.input(self.flow.load(), 'questions')['questions'][0]
        self.assertEqual(q['status'], 'Withdrawn')
        self.assertEqual(q['answer'], 'Only some types')
        self.assertEqual(q['retirement']['actor'], 'pm')
        self.flow.approve('assumptions', 'pm', revision=self.flow.resume()['baseline_revision'])
        self.flow.close('qa'); self.assertEqual(self.flow.resume()['next_action'], 'done_local')

    def test_f4_invalid_successor_does_not_retire_question(self):
        self.prepare('cases'); self.partial_question()
        with self.assertRaisesRegex(ValueError, 'active successor'):
            self.flow.retire_question('Q-001', 'pm', 'Replacement', self.flow.resume()['baseline_revision'], 'Q-404')
        self.assertEqual(self.flow.resume()['unresolved_questions'], ['Q-001'])

    def test_f4_cannot_forge_retired_status_without_decision(self):
        self.prepare('cases'); q = self.partial_question(); q['status'] = 'Withdrawn'
        with self.assertRaisesRegex(ValueError, 'retirement requires'):
            self.flow.ingest('questions', {'questions': [q]})

    def test_f5_second_spec_change_requires_reconciliation_of_current_case(self):
        self.prepare(); self.spec['items'][0]['text'] = 'Save with label B'
        self.flow.ingest('spec', self.spec)
        self.cases['cases'][0]['expected'] = ['Saved with label B']
        self.flow.ingest('cases', self.cases)
        self.spec['items'][0]['text'] = 'Save with label C'; self.flow.ingest('spec', self.spec)
        with self.assertRaisesRegex(ValueError, 'reconciliation'): self.flow.finalize()
        self.cases['cases'][0]['expected'] = ['Saved with label C']; self.flow.ingest('cases', self.cases)
        self.flow.finalize(); self.approve(); self.run_mock(); self.flow.close('qa')
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')

    def test_f5_old_keep_decision_cannot_cover_a_newer_spec(self):
        self.prepare(); self.spec['items'][0]['text'] = 'Label B'; self.flow.ingest('spec', self.spec)
        old = copy.deepcopy(self.flow.load()['changes']['TC-mock-0001']); self.reconcile()
        self.spec['items'][0]['text'] = 'Label C'; self.flow.ingest('spec', self.spec)
        with self.assertRaisesRegex(ValueError, 'Stale reconciliation'):
            self.flow.reconcile([{'id': 'TC-mock-0001', 'input_revision': old['input_revision'], 'action': 'keep', 'reason': 'Old review'}], 'qa')
        with self.assertRaisesRegex(ValueError, 'reconciliation'): self.flow.finalize()

    def test_f6_stale_patch_approval_blocks_close_and_new_review_recovers(self):
        self.prepare(goal='change'); self.propose_and_review('test_defect')
        self.spec['items'][0]['text'] = 'Revised mock label'; self.flow.ingest('spec', self.spec)
        self.reconcile(); self.flow.finalize(); self.approve(); self.run_mock()
        with self.assertRaisesRegex(ValueError, 'stale'):
            lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Tests pass against current spec')
        issue = self.flow.load()['issues']['BUG-1']; proposal = {**issue['proposal'], 'baseline_revision': self.flow.resume()['baseline_revision']}
        ref = lifecycle.proposal(self.flow, 'BUG-1', proposal)
        review = {'revision': ref['proposal_revision'], 'actor': 'reviewer', 'reason': 'Rechecked current spec',
                  'decision': 'approved', 'evidence': 'proposal-review.txt'}
        lifecycle.review(self.flow, 'BUG-1', 'proposal', review)
        patch = lifecycle.attach_patch(self.flow, 'BUG-1', self.root / 'fix.diff', 'developer')
        lifecycle.review(self.flow, 'BUG-1', 'patch', {**review, 'revision': patch['revision'], 'evidence': 'patch-review.txt'})
        with self.assertRaisesRegex(ValueError, 'retest'):
            lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Old run must not qualify')
        self.run_mock(); lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Fresh retest')
        self.assertTrue(self.flow.load()['issues']['BUG-1']['history'])
        self.flow.close('qa')

    def test_f7_retired_case_issue_has_explicit_recovery(self):
        self.prepare(goal='change'); self.run_mock(); self.issue('environment_blocked')
        self.run_mock(self.flow.plan('affected'))  # recovery is proven by a run planned after the triage
        lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Recovered'); self.flow.close('qa')
        self.obsolete_first()
        self.assertEqual(self.flow.resume()['next_action'], 'resolve_issues')
        with self.assertRaisesRegex(ValueError, 'exact baseline'):
            lifecycle.retire_issue(self.flow, 'BUG-1', 'qa', 'Requirement removed', 'old')
        result = lifecycle.retire_issue(self.flow, 'BUG-1', 'qa', 'Requirement removed in reviewed spec', self.flow.resume()['baseline_revision'])
        self.assertEqual(result['status'], 'retired')
        self.flow.close('qa'); self.assertEqual(self.flow.resume()['next_action'], 'done_local')
        self.assertEqual(self.flow.load()['issues']['BUG-1']['cases'], ['TC-mock-0001'])

    def test_f7_active_issue_cannot_be_retired_to_skip_retest(self):
        self.prepare(); self.issue('environment_blocked')
        with self.assertRaisesRegex(ValueError, 'all obsolete'):
            lifecycle.retire_issue(self.flow, 'BUG-1', 'qa', 'Skip work', self.flow.resume()['baseline_revision'])

    def test_f7_retirement_keeps_downstream_obligation_and_checks_proof(self):
        self.prepare(goal='change'); self.propose_and_review(); self.obsolete_first()
        rev = self.flow.resume()['baseline_revision']
        with self.assertRaisesRegex(ValueError, 'Surviving impacted'):
            lifecycle.retire_issue(self.flow, 'BUG-1', 'qa', 'Requirement removed', rev)
        self.run_mock(); lifecycle.retire_issue(self.flow, 'BUG-1', 'qa', 'Downstream verified', rev)
        self.flow.close('qa'); self.assertEqual(self.flow.resume()['next_action'], 'done_local')
        self.put('patch-review.txt', 'Changed after retirement')
        self.assertEqual(self.flow.resume()['next_action'], 'resolve_issues')

    def test_f7_mixed_primary_cases_need_reviewed_scope_change(self):
        self.prepare(goal='change'); self.put('failure.txt', 'Mock failure for both primary cases')
        lifecycle.triage(self.flow, {'id': 'BUG-1', 'category': 'test_defect', 'owner': 'dev',
            'reason': 'Mock failure', 'cases': ['TC-mock-0001', 'TC-mock-0002'], 'evidence': ['failure.txt']})
        self.obsolete_first()
        proposal = {'author': 'developer', 'summary': 'Correct remaining mock case', 'changes': ['Mock change'],
                    'acceptance': ['Remaining case passes'], 'baseline_revision': self.flow.resume()['baseline_revision']}
        with self.assertRaisesRegex(ValueError, 'retired_cases'):
            lifecycle.proposal(self.flow, 'BUG-1', proposal)
        proposal.update(retired_cases=['TC-mock-0001'], retirement_reason='Requirement removed from reviewed spec')
        ref = lifecycle.proposal(self.flow, 'BUG-1', proposal)
        self.put('review.txt', 'Reviewed remaining scope and removed requirement')
        review = {'revision': ref['proposal_revision'], 'actor': 'reviewer', 'reason': 'Current scope approved',
                  'decision': 'approved', 'evidence': 'review.txt'}
        lifecycle.review(self.flow, 'BUG-1', 'proposal', review)
        patch = lifecycle.attach_patch(self.flow, 'BUG-1', self.put('fix.diff', 'Synthetic patch'), 'developer')
        lifecycle.review(self.flow, 'BUG-1', 'patch', {**review, 'revision': patch['revision']})
        self.assertEqual(self.flow.load()['issues']['BUG-1']['retest']['cases'], ['TC-mock-0002'])
        self.run_mock(); lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Remaining primary case verified')
        self.flow.close('qa'); self.assertEqual(self.flow.resume()['next_action'], 'done_local')

    def test_f8_obsolete_smoke_reconfiguration_resumes_task(self):
        self.prepare(config={'smoke_cases': ['TC-mock-0001']}); self.obsolete_first()
        self.assertEqual(self.flow.resume()['next_action'], 'reconfigure_selection')
        self.assertEqual(self.flow.resume()['invalid_smoke_cases'], ['TC-mock-0001'])
        with self.assertRaisesRegex(ValueError, 'reconfigure_selection'): self.flow.plan('full')
        self.flow.configure_selection({'smoke_cases': ['TC-mock-0002']}, 'qa', 'Replace retired smoke case', self.flow.resume()['baseline_revision'])
        self.assertFalse(self.flow.approval_valid(self.flow.load(), 'audit'))
        self.flow.finalize(); self.approve(); self.run_mock(self.flow.plan('full')); self.flow.close('qa')
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')
        self.assertEqual(self.flow.load()['selection_history'][-1]['before'], ['TC-mock-0001'])

    def test_f7_last_case_retirement_requires_scope_decision_without_pass_claim(self):
        self.prepare(goal='change'); self.run_mock(); self.issue('environment_blocked')
        for case in self.cases['cases']: case['obsolete'] = True
        self.flow.ingest('cases', self.cases)
        self.flow.ingest('coverage', {'text': '\n'.join('- ' + item['id'] + ' ' + kind + ': n/a — requirement withdrawn'
            for item in self.spec['items'] for kind in ('happy', 'edge', 'boundary', 'negative'))})
        self.flow.finalize(); self.approve()
        rev = self.flow.resume()['baseline_revision']
        lifecycle.retire_issue(self.flow, 'BUG-1', 'qa', 'All requirements withdrawn', rev)
        self.assertEqual(self.flow.resume()['next_action'], 'review_retired_scope')
        with self.assertRaisesRegex(ValueError, 'incomplete'): self.flow.close('qa')
        with self.assertRaisesRegex(ValueError, 'scope decision evidence'):
            self.flow.approve('no-cases', 'pm', revision=rev)
        decision = self.put('scope.json', {'baseline_revision': rev, 'reason': 'All feature requirements withdrawn',
                                         'retired_cases': ['TC-mock-0001', 'TC-mock-0002']})
        self.flow.approve('no-cases', 'pm', decision, rev)
        delivery = self.flow.close('qa'); dest = self.root / delivery['path']
        summary = json.loads((dest / 'summary.json').read_text())
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')
        self.assertTrue(summary['no_applicable_cases'])
        self.assertFalse(summary['test_execution_claimed'])
        self.assertEqual(summary['results'], [])
        self.assertIn('No test execution claimed', (dest / 'index.html').read_text())
        self.put('scope.json', 'Changed scope decision')
        self.assertEqual(self.flow.resume()['next_action'], 'review_retired_scope')

    def test_no_cases_approval_cannot_skip_active_cases(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError, 'all cases obsolete'):
            self.flow.approve('no-cases', 'pm', revision=self.flow.resume()['baseline_revision'])

    def test_f8_invalid_or_stale_selection_change_is_rejected(self):
        self.prepare(); rev = self.flow.resume()['baseline_revision']
        with self.assertRaisesRegex(ValueError, 'exact baseline'):
            self.flow.configure_selection({'smoke_cases': []}, 'qa', 'Change', 'old')
        with self.assertRaisesRegex(ValueError, 'active case'):
            self.flow.configure_selection({'smoke_cases': ['TC-unknown-0001']}, 'qa', 'Change', rev)

    def test_revived_case_is_reviewed_against_the_current_spec(self):
        self.prepare(); self.run_mock()
        self.cases['cases'][0]['obsolete'] = True; self.flow.ingest('cases', self.cases)
        self.spec['items'][0]['text'] = 'Save with new required label C'; self.flow.ingest('spec', self.spec)
        self.cases['cases'][0]['obsolete'] = False
        self.assertEqual(self.flow.ingest('cases', self.cases)['affected_cases'], ['TC-mock-0001'])
        with self.assertRaisesRegex(ValueError, 'reconciliation'): self.flow.finalize()
        self.reconcile(); self.flow.finalize(); self.approve()
        self.assertEqual(self.flow.resume()['cases'][0]['status'], 'Not test')

    def test_revived_case_rewritten_for_the_current_spec_finalizes(self):
        self.prepare()
        self.cases['cases'][0]['obsolete'] = True; self.flow.ingest('cases', self.cases)
        self.spec['items'][0]['text'] = 'Save with new required label C'; self.flow.ingest('spec', self.spec)
        self.cases['cases'][0].update(obsolete=False, expected=['Saved with label C']); self.flow.ingest('cases', self.cases)
        self.flow.finalize(); self.approve(); self.run_mock(); self.flow.close('qa')
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')

    def test_renewed_scope_decision_regenerates_the_delivery(self):
        self.prepare(goal='change')
        for case in self.cases['cases']: case['obsolete'] = True
        self.flow.ingest('cases', self.cases)
        self.flow.ingest('coverage', {'text': '\n'.join('- ' + item['id'] + ' ' + kind + ': n/a — requirement withdrawn'
            for item in self.spec['items'] for kind in ('happy', 'edge', 'boundary', 'negative'))})
        self.flow.finalize(); self.approve(); rev = self.flow.resume()['baseline_revision']
        ids = ['TC-mock-0001', 'TC-mock-0002']
        old = self.put('scope-old.json', {'baseline_revision': rev, 'reason': 'Original withdrawal', 'retired_cases': ids})
        self.flow.approve('no-cases', 'PM-old', old, rev); first = self.flow.close('qa')
        self.put('scope-old.json', 'Superseded evidence')
        self.assertEqual(self.flow.resume()['next_action'], 'review_retired_scope')
        new = self.put('scope-new.json', {'baseline_revision': rev, 'reason': 'Renewed withdrawal', 'retired_cases': ids})
        self.flow.approve('no-cases', 'PM-new', new, rev)
        self.assertEqual(self.flow.resume()['next_action'], 'close_local')
        second = self.flow.close('qa')
        self.assertNotEqual(second['path'], first['path'])
        summary = json.loads((self.root / second['path'] / 'summary.json').read_text())
        self.assertEqual(summary['scope_decision']['actor'], 'PM-new')
        self.assertTrue(self.flow.reference_valid(summary['scope_decision']['evidence']))
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')

    def test_renewed_audit_approval_regenerates_the_delivery(self):
        self.prepare(); self.run_mock(); first = self.flow.close('qa')
        state = self.flow.load(); rev = self.flow.baseline(state)
        proof = self.put('audit-second.json', {'schema_version': 1, 'author': 'second-reviewer', 'baseline_revision': rev,
                                               'source_spec_revision': state['inputs']['spec']['revision'], 'findings': []})
        self.flow.approve('audit', 'qa-reviewer', proof, rev)
        self.assertEqual(self.flow.resume()['next_action'], 'close_local')
        second = self.flow.close('qa')
        self.assertNotEqual(second['path'], first['path'])
        delivered = json.loads((self.root / second['path'] / 'summary.json').read_text())['history']
        self.assertEqual(len(delivered), len(self.flow.load()['history']) - 1)

    def test_retired_question_needs_an_explicit_reinstatement(self):
        import qa_xlsx
        self.prepare('cases'); self.partial_question()
        self.flow.retire_question('Q-001', 'pm', 'Client withdrew this question', self.flow.resume()['baseline_revision'])
        retired = self.flow.input(self.flow.load(), 'questions')['questions'][0]
        stripped = {k: v for k, v in retired.items() if k != 'retirement'}
        for forged in ({**retired, 'status': 'Partial'}, {**stripped, 'status': 'Partial'}):
            with self.assertRaisesRegex(ValueError, 'reinstatement'): self.flow.ingest('questions', {'questions': [forged]})
        self.assertEqual(self.flow.resume()['unresolved_questions'], [])
        # The Excel round-trip carries the decision instead of reopening the question.
        source = self.put('questions.json', {'questions': [{**retired, 'no': 'Q-001'}]}); book = self.root / 'QA.xlsx'
        with contextlib.redirect_stdout(io.StringIO()): qa_xlsx.write(source, book, ('en',))
        capture = io.StringIO()
        with contextlib.redirect_stdout(capture): qa_xlsx.read(book)
        row = json.loads(capture.getvalue())['questions'][0]
        self.assertEqual(row['status'], 'Withdrawn')
        self.assertFalse(self.flow.ingest('questions', {'questions': [{**retired, **row}]})['changed'])
        with self.assertRaisesRegex(ValueError, 'exact baseline'): self.flow.reinstate_question('Q-001', 'pm', 'Back in scope', 'old')
        self.assertTrue(self.flow.reinstate_question('Q-001', 'pm', 'Back in scope', self.flow.resume()['baseline_revision'])['changed'])
        q = self.flow.input(self.flow.load(), 'questions')['questions'][0]
        self.assertEqual(q['status'], 'Partial'); self.assertNotIn('retirement', q)
        self.assertEqual(q['reinstatement']['previous_retirement']['actor'], 'pm')
        self.assertEqual(self.flow.resume()['unresolved_questions'], ['Q-001'])
        self.assertFalse(self.flow.ingest('questions', {'questions': [q]})['changed'])

    def test_non_code_issue_scope_revision_binds_without_a_patch(self):
        self.prepare(goal='change'); self.run_mock(); self.put('failure.txt', 'Environment problem affects both cases')
        lifecycle.triage(self.flow, {'id': 'ENV-1', 'category': 'environment_blocked', 'owner': 'qa', 'reason': 'Environment unavailable',
                                     'cases': ['TC-mock-0001', 'TC-mock-0002'], 'evidence': ['failure.txt']})
        self.obsolete_first(); rev = self.flow.resume()['baseline_revision']
        with self.assertRaisesRegex(ValueError, 'retest'): lifecycle.close_issue(self.flow, 'ENV-1', 'qa', 'Surviving case verified')
        proposal = {'author': 'qa-author', 'summary': 'Retire removed requirement', 'changes': ['Drop obsolete primary case'],
                    'acceptance': ['Surviving case verified'], 'baseline_revision': rev, 'retired_cases': ['TC-mock-0001'],
                    'retirement_reason': 'Requirement removed in reviewed spec'}
        ref = lifecycle.proposal(self.flow, 'ENV-1', proposal); self.put('scope-review.txt', 'Scope-only review; no code change')
        lifecycle.review(self.flow, 'ENV-1', 'proposal', {'revision': ref['proposal_revision'], 'actor': 'reviewer', 'reason': 'Scope accepted',
                                                           'decision': 'approved', 'evidence': 'scope-review.txt'})
        issue = self.flow.load()['issues']['ENV-1']
        self.assertEqual(lifecycle.required_cases(issue), ['TC-mock-0002']); self.assertTrue(issue['retest']['scope_only'])
        with self.assertRaisesRegex(ValueError, 'after the triage'): lifecycle.close_issue(self.flow, 'ENV-1', 'qa', 'Old OK')
        self.assertEqual(self.flow.plan('affected')['selected'], ['TC-mock-0002']); self.run_mock(self.flow.load()['plans'][-1])
        lifecycle.close_issue(self.flow, 'ENV-1', 'qa', 'Surviving case verified'); self.flow.close('qa')
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')
        self.put('scope-review.txt', 'Changed after closure')
        self.assertEqual(self.flow.resume()['next_action'], 'resolve_issues')

    def test_display_language_reexport_is_not_a_question_change(self):
        import qa_xlsx
        self.prepare()
        q = {'no': 'Q-001', 'question': {'en': 'Limit 10?', 'ja': '上限10件？'}, 'answer': 'Yes', 'status': 'Closed', 'resolution': 'confirms', 'items': ['S-01-01']}
        source = self.put('questions.json', {'questions': [q]}); book = self.root / 'QA.xlsx'
        def roundtrip(langs):
            atomic_write_json(source, {'questions': [q]})
            with contextlib.redirect_stdout(io.StringIO()): qa_xlsx.write(source, book, langs)
            capture = io.StringIO()
            with contextlib.redirect_stdout(capture): qa_xlsx.read(book)
            return {**q, **json.loads(capture.getvalue())['questions'][0]}
        self.flow.ingest('questions', {'questions': [roundtrip(('ja', 'en'))]})
        self.reconcile(); self.flow.finalize(); self.approve(); self.run_mock(); self.flow.close('qa')
        self.assertFalse(self.flow.ingest('questions', {'questions': [roundtrip(('en',))]})['changed'])
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')
        self.assertNotIn('artifact_metadata', self.flow.input(self.flow.load(), 'questions')['questions'][0])
        q.update(answered_by='Mock PM', priority='High')  # bookkeeping columns never invalidate verified results
        self.assertEqual(self.flow.ingest('questions', {'questions': [roundtrip(('en',))]})['affected_cases'], [])
        q.update(answer='No', resolution='contradicts', answer_update={'actor': 'qa', 'reason': 'Client corrected the answer', 'replaces': 'Yes'})
        self.assertEqual(self.flow.ingest('questions', {'questions': [roundtrip(('en',))]})['affected_cases'], ['TC-mock-0001'])

    def test_new_cli_transitions_work_without_any_runtime_setup(self):
        self.prepare('cases'); self.partial_question(); rev = self.flow.resume()['baseline_revision']
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            workflow_cli.main(['--workspace', str(self.root), 'retire-question', 'Q-001', '--actor', 'pm',
                               '--reason', 'Client withdrew', '--revision', rev])
        self.assertTrue(json.loads(out.getvalue())['changed'])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            workflow_cli.main(['--workspace', str(self.root), 'reinstate-question', 'Q-001', '--actor', 'pm',
                               '--reason', 'Client reopened it', '--revision', self.flow.resume()['baseline_revision']])
        self.assertTrue(json.loads(out.getvalue())['changed'])
        self.assertEqual(self.flow.resume()['unresolved_questions'], ['Q-001'])
        config = self.put('new-selection.json', {'smoke_cases': ['TC-mock-0002']})
        with contextlib.redirect_stdout(io.StringIO()):
            workflow_cli.main(['--workspace', str(self.root), 'configure-selection', str(config), '--actor', 'qa',
                               '--reason', 'New smoke coverage', '--revision', self.flow.resume()['baseline_revision']])
        self.assertEqual(self.flow.load()['config']['smoke_cases'], ['TC-mock-0002'])

    def env_issue_on_both_cases(self):
        self.prepare(goal='change'); self.run_mock(); self.put('failure.txt', 'Environment problem affects both cases')
        lifecycle.triage(self.flow, {'id': 'ENV-1', 'category': 'environment_blocked', 'owner': 'qa', 'reason': 'Environment unavailable',
                                     'cases': ['TC-mock-0001', 'TC-mock-0002'], 'evidence': ['failure.txt']})
        self.obsolete_first(); rev = self.flow.resume()['baseline_revision']
        proposal = {'author': 'qa-author', 'summary': 'Retire removed requirement', 'changes': ['Drop obsolete primary case'],
                    'acceptance': ['Surviving case verified'], 'baseline_revision': rev, 'retired_cases': ['TC-mock-0001'],
                    'retirement_reason': 'Requirement removed in reviewed spec'}
        ref = lifecycle.proposal(self.flow, 'ENV-1', proposal); self.put('scope-review.txt', 'Scope-only review; no code change')
        return {'revision': ref['proposal_revision'], 'actor': 'reviewer', 'reason': 'Scope accepted', 'decision': 'approved', 'evidence': 'scope-review.txt'}

    def test_client_json_cannot_carry_engine_owned_issue_keys(self):
        self.prepare(goal='change'); self.run_mock(failed=('TC-mock-0001',)); self.put('failure.txt', 'Mock failure')
        with self.assertRaisesRegex(ValueError, 'does not accept: retest'):
            lifecycle.triage(self.flow, {'id': 'ENV-1', 'category': 'environment_blocked', 'owner': 'qa', 'reason': 'Env down',
                                         'cases': ['TC-mock-0001'], 'evidence': ['failure.txt'], 'retest': {'cases': []}})
        self.issue('environment_blocked'); rev = self.flow.resume()['baseline_revision']
        with self.assertRaisesRegex(ValueError, 'does not accept: proposal_review'):
            lifecycle.proposal(self.flow, 'BUG-1', {'author': 'dev', 'summary': 'Fix', 'changes': ['x'], 'acceptance': ['y'],
                                                    'baseline_revision': rev, 'proposal_review': {'decision': 'approved'}})
        with self.assertRaisesRegex(ValueError, 'does not accept: status'):
            lifecycle.manual(self.flow, {'id': 'TC-mock-0002', 'status': 'OK'})
        with self.assertRaisesRegex(ValueError, 'actor'): lifecycle.close_issue(self.flow, 'BUG-1', ' ', 'Recovered')

    def test_non_code_issue_needs_a_run_planned_after_the_triage(self):
        self.prepare(goal='change'); self.run_mock(); self.issue('environment_blocked')
        with self.assertRaisesRegex(ValueError, 'after the triage'): lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Old OK')
        selection = self.flow.plan('affected')
        self.assertEqual(selection['selected'], ['TC-mock-0001'])  # an open issue owns its retest scope even after an old OK
        self.run_mock(selection)
        self.assertEqual(lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Recovered')['status'], 'closed')
        self.flow.close('qa'); self.assertEqual(self.flow.resume()['next_action'], 'done_local')
        lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Recovered')  # an identical repeat is a no-op
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')

    def test_issue_from_an_earlier_build_needs_a_selection_after_the_upgrade(self):
        from contracts import atomic_write_json, read_json
        self.prepare(goal='change'); self.run_mock(); self.issue('environment_blocked')
        state = read_json(self.root / 'task.json')
        for key in ('retest_from_plan', 'triage_seq'): state['issues']['BUG-1'].pop(key)
        atomic_write_json(self.root / 'task.json', state)
        with self.assertRaisesRegex(ValueError, 'after the triage'): lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Old OK')
        self.run_mock(self.flow.plan('affected'))  # the first mutation migrates the issue; this selection counts
        self.assertEqual(lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Recovered')['status'], 'closed')

    def test_manual_check_after_triage_closes_non_code_issue(self):
        self.prepare(goal='change'); self.run_mock(); self.issue('environment_blocked')
        self.manual('TC-mock-0001')
        self.assertEqual(lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Checked by hand')['status'], 'closed')

    def test_rejected_re_review_withdraws_scope_only_retest(self):
        review = self.env_issue_on_both_cases()
        lifecycle.review(self.flow, 'ENV-1', 'proposal', review)
        self.run_mock(self.flow.plan('affected'))
        lifecycle.review(self.flow, 'ENV-1', 'proposal', {**review, 'decision': 'rejected', 'reason': 'Scope withdrawn'})
        self.assertNotIn('retest', self.flow.load()['issues']['ENV-1'])
        with self.assertRaisesRegex(ValueError, 'retest'): lifecycle.close_issue(self.flow, 'ENV-1', 'qa', 'Surviving case verified')
        with self.assertRaisesRegex(ValueError, 'No patch'): lifecycle.review(self.flow, 'ENV-1', 'patch', review)

    def test_resorted_rows_are_not_a_baseline_change(self):
        self.prepare(goal='change')
        qs = [{'id': 'Q-001', 'items': ['S-01-01'], 'question': 'A?', 'status': 'Closed', 'answer': 'Yes', 'resolution': 'confirms'},
              {'id': 'Q-002', 'items': ['S-01-01'], 'question': 'B?', 'status': 'Closed', 'answer': 'No', 'resolution': 'contradicts'}]
        self.flow.ingest('questions', {'questions': qs}); self.reconcile(); self.flow.finalize(); self.approve()
        self.run_mock(); self.flow.close('qa'); before = self.flow.resume()
        self.assertFalse(self.flow.ingest('questions', {'questions': list(reversed(qs))})['changed'])
        self.assertFalse(self.flow.ingest('spec', {'items': list(reversed(self.spec['items']))})['changed'])
        self.assertFalse(self.flow.ingest('cases', {'cases': list(reversed(self.cases['cases']))})['changed'])
        after = self.flow.resume()
        self.assertEqual((after['baseline_revision'], after['next_action']), (before['baseline_revision'], 'done_local'))

    def test_finalize_after_close_invalidates_the_delivery(self):
        self.prepare(goal='cases'); self.flow.close('qa')
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')
        self.flow.finalize()
        self.assertEqual(self.flow.resume()['next_action'], 'close_local')

    def test_ingest_can_finalize_in_the_same_step(self):
        self.prepare(goal='cases')
        self.cases['cases'][0]['small'] = 'Save (renamed)'
        path = self.put('cases-edit.json', self.cases)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            workflow_cli.main(['--workspace', str(self.root), 'ingest', 'cases', str(path), '--finalize'])
        result = json.loads(out.getvalue())
        self.assertTrue(result['changed'] and result['finalized']['revision'] == result['resume']['baseline_revision'])
        self.assertEqual(result['resume']['next_action'], 'independent_audit_and_approval')

    def test_input_shape_errors_are_explicit(self):
        from workflow import Workflow
        self.prepare()
        with self.assertRaisesRegex(ValueError, 'disagree'):
            self.flow.ingest('questions', {'questions': [{'id': 'Q-001', 'no': 'Q-002', 'question': 'x'}]})
        with self.assertRaisesRegex(ValueError, 'object'): self.flow.ingest('questions', {'questions': [None]})
        with self.assertRaisesRegex(ValueError, 'start retired'):
            self.flow.ingest('questions', {'questions': [{'id': 'Q-001', 'question': 'x', 'status': 'Withdrawn'}]})
        with self.assertRaisesRegex(ValueError, 'reason'): self.flow.retire_question('Q-001', 'pm', None, 'rev')
        with self.assertRaisesRegex(ValueError, 'case ids'): self.flow.reconcile([{}], 'qa')
        with self.assertRaisesRegex(ValueError, 'Smoke'):
            Workflow(self.root / 'other').init('mock', 'documents-only', 'cases', {'smoke_cases': 'TC-1'})
        path = self.root / self.flow.resume()['outputs']['path']
        (path / 'coverage.md').write_text('tampered')
        self.assertIsNone(self.flow.resume()['outputs'])


if __name__ == '__main__':
    unittest.main()
