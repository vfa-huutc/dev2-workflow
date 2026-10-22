"""Synthetic lifecycle contracts: impact -> proposal -> review -> mock retest -> closure."""
import unittest
from test_workflow import JourneyFixture
import task_lifecycle as lifecycle


class LifecycleTests(JourneyFixture):
    def impact(self, changed=('storage',)):
        self.put('map-evidence.txt', 'Synthetic dependency mapping reviewed')
        mapping = {'modules': [
            {'id': 'storage', 'requirements': ['S-01-01'], 'evidence': ['map-evidence.txt']},
            {'id': 'reader', 'depends_on': ['storage'], 'requirements': ['S-02-01'], 'evidence': ['map-evidence.txt']}]}
        return lifecycle.impact(self.flow, mapping, list(changed))

    def issue(self, category='product_defect'):
        self.put('failure.txt', 'Mock failure observation')
        return lifecycle.triage(self.flow, {
            'id': 'BUG-1', 'category': category, 'owner': 'dev', 'reason': 'Synthetic failure',
            'cases': ['TC-mock-0001'], 'evidence': ['failure.txt']})

    def propose_and_review(self, category='product_defect'):
        self.issue(category)
        impact = self.impact() if category == 'product_defect' else None
        p = {'author': 'developer', 'summary': 'Correct mock condition', 'changes': ['Adjust mock response'],
             'acceptance': ['Saved'], 'baseline_revision': self.flow.resume()['baseline_revision']}
        if impact: p['impact_id'] = impact['id']
        result = lifecycle.proposal(self.flow, 'BUG-1', p)
        self.put('proposal-review.txt', 'Reviewed mock proposal against requirements')
        lifecycle.review(self.flow, 'BUG-1', 'proposal', {'revision': result['proposal_revision'],
            'actor': 'reviewer', 'reason': 'Matches requirement', 'decision': 'approved', 'evidence': 'proposal-review.txt'})
        patch = self.put('fix.diff', '--- a/mock.txt\n+++ b/mock.txt\n@@ -1 +1 @@\n-false\n+true\n')
        ref = lifecycle.attach_patch(self.flow, 'BUG-1', patch, 'developer')
        self.put('patch-review.txt', 'Reviewed synthetic patch; no application source used')
        lifecycle.review(self.flow, 'BUG-1', 'patch', {'revision': ref['revision'], 'actor': 'reviewer',
            'reason': 'Matches approved proposal', 'decision': 'approved', 'evidence': 'patch-review.txt'})
        return ref

    def test_product_change_requires_retest_and_proof_survives_close(self):
        self.prepare(goal='change'); self.run_mock(failed=('TC-mock-0001',))
        self.propose_and_review()
        with self.assertRaisesRegex(ValueError, 'retest'): lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'done')
        selection = self.flow.plan('affected')
        self.assertEqual(selection['selected'], ['TC-mock-0001', 'TC-mock-0002'])
        self.run_mock(selection)
        lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Mock retest verified')
        self.flow.close('qa')
        self.assertEqual(self.flow.resume()['next_action'], 'done_local')
        self.put('fix.diff', 'changed after review')
        self.assertEqual(self.flow.resume()['next_action'], 'resolve_issues')

    def test_test_defect_uses_review_patch_and_retest(self):
        self.prepare(goal='change'); self.run_mock(failed=('TC-mock-0001',))
        self.propose_and_review('test_defect')
        self.run_mock(self.flow.plan('affected'))
        lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Fixed mock assertion verified')
        self.assertEqual(self.flow.resume()['next_action'], 'close_local')

    def test_unknown_impact_and_changed_mapping_evidence_expand_to_full(self):
        self.prepare(); self.run_mock()
        result = self.impact(('not-mapped',))
        self.assertTrue(result['unknown'])
        self.assertEqual(len(self.flow.plan('changed')['selected']), 2)
        self.impact(); self.put('map-evidence.txt', 'Changed dependency mapping')
        self.assertEqual(len(self.flow.plan('affected')['selected']), 2)

    def test_direct_and_transitive_impact_have_requirement_trace(self):
        self.prepare(); result = self.impact()
        self.assertEqual(result['direct_modules'], ['storage'])
        self.assertEqual(result['possible_consumers'], ['reader'])
        self.assertEqual(result['cases'], ['TC-mock-0001', 'TC-mock-0002'])

    def test_product_proposal_rejects_missing_or_changed_impact_proof(self):
        self.prepare(); self.issue()
        p = {'author': 'dev', 'summary': 'Mock fix', 'changes': ['mock'], 'acceptance': ['Saved'],
             'baseline_revision': self.flow.resume()['baseline_revision']}
        with self.assertRaisesRegex(ValueError, 'impact'): lifecycle.proposal(self.flow, 'BUG-1', p)
        p['impact_id'] = self.impact()['id']; self.put('map-evidence.txt', 'Changed')
        with self.assertRaisesRegex(ValueError, 'impact'): lifecycle.proposal(self.flow, 'BUG-1', p)

    def test_review_rejects_self_review_and_stale_revision(self):
        self.prepare(); self.issue('test_defect')
        result = lifecycle.proposal(self.flow, 'BUG-1', {'author': 'dev', 'summary': 'Mock fix',
            'changes': ['mock'], 'acceptance': ['Saved'], 'baseline_revision': self.flow.resume()['baseline_revision']})
        self.put('review.txt', 'mock review')
        review = {'revision': result['proposal_revision'], 'actor': 'dev', 'reason': 'mock',
                  'decision': 'approved', 'evidence': 'review.txt'}
        with self.assertRaisesRegex(ValueError, 'independent'): lifecycle.review(self.flow, 'BUG-1', 'proposal', review)
        review.update(actor='reviewer', revision='old')
        with self.assertRaisesRegex(ValueError, 'exact revision'): lifecycle.review(self.flow, 'BUG-1', 'proposal', review)

    def test_environment_block_is_not_done_until_verified_recovery(self):
        self.prepare(); self.issue('environment_blocked')
        with self.assertRaisesRegex(ValueError, 'retest'): lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'retry')
        self.run_mock(); lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'Mock environment recovered')
        self.assertEqual(self.flow.resume()['next_action'], 'close_local')

    def test_closed_issue_reopens_on_newer_ng_and_review_proof_change(self):
        self.prepare(); self.propose_and_review('test_defect'); self.run_mock()
        lifecycle.close_issue(self.flow, 'BUG-1', 'qa', 'verified')
        self.put('patch-review.txt', 'Changed review')
        self.assertEqual(self.flow.resume()['next_action'], 'resolve_issues')
        self.run_mock(failed=('TC-mock-0001',))
        self.assertEqual(self.flow.resume()['next_action'], 'resolve_issues')

    def test_case_goal_still_cannot_ignore_an_open_issue(self):
        self.prepare('cases'); self.issue('manual')
        self.assertEqual(self.flow.resume()['next_action'], 'resolve_issues')
        with self.assertRaises(ValueError): self.flow.close('qa')


if __name__ == '__main__':
    unittest.main()
