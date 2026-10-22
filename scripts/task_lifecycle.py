"""Local impact, proposal/review and manual closure contracts; never applies patches."""
import copy
from pathlib import Path
from contracts import case_revision, content_hash, SPEC_ID

CATEGORIES = ('product_defect', 'test_defect', 'spec_ambiguity', 'environment_blocked', 'manual')
TRIAGE_FIELDS = ('id', 'category', 'owner', 'reason', 'cases', 'evidence')
PROPOSAL_FIELDS = ('author', 'summary', 'changes', 'acceptance', 'baseline_revision', 'retired_cases',
                   'retirement_reason', 'impact_id')
MANUAL_FIELDS = ('id', 'case_revision', 'context_revision', 'actor', 'verdict', 'expectations', 'note')


def text(value):
    return value.strip() if isinstance(value, str) else ''


def fields(data, allowed, what):
    """Client JSON never writes engine-owned keys (status, retest, reviews, revisions)."""
    if not isinstance(data, dict): raise ValueError(what + ' input must be an object')
    extra = sorted(set(data) - set(allowed))
    if extra: raise ValueError(what + ' does not accept: ' + ', '.join(extra))
    return {k: copy.deepcopy(data[k]) for k in allowed if k in data}


def required_cases(issue):
    """The approved change owns its full retest scope, including consumers and smoke."""
    return issue.get('retest', {}).get('cases', issue['cases'])


def proofs_unchanged(flow, issue):
    refs = list(issue.get('evidence', [])) + list(issue.get('impact_evidence', []))
    refs += [issue[k] for k in ('patch',) if issue.get(k)]
    refs += [issue[k]['evidence'] for k in ('proposal_review', 'patch_review') if issue.get(k)]
    return all(flow.reference_valid(ref) for ref in refs)


def change_valid(flow, state, issue):
    proposal = issue.get('proposal', {})
    if proposal.get('baseline_revision') != flow.baseline(state): return False
    if issue.get('proposal_revision') != content_hash(proposal): return False
    if not issue.get('patch') or not flow.reference_valid(issue['patch']): return False
    for stage, target, author in (('proposal', issue['proposal_revision'], proposal.get('author')),
                                  ('patch', issue['patch']['revision'], issue.get('patch_author'))):
        review = issue.get(stage + '_review', {})
        if (review.get('decision') != 'approved' or review.get('revision') != target or
                not review.get('actor') or review['actor'] == author or not review.get('evidence') or
                not flow.reference_valid(review['evidence'])): return False
    retest = issue.get('retest', {})
    return (bool(retest.get('revision')) and retest.get('baseline_revision') == flow.baseline(state)
            and all(flow.reference_valid(e) for e in issue.get('impact_evidence', [])))


def impact(flow, mapping, changed_modules):
    if not changed_modules: raise ValueError('Impact requires at least one changed module')
    def apply(state):
        modules = {m['id']: m for m in mapping['modules']}
        if len(modules) != len(mapping['modules']):
            raise ValueError('Duplicate module ID')
        unknown = sorted(set(changed_modules) - modules.keys())
        for module in modules.values():
            unknown += sorted(set(module.get('depends_on', [])) - modules.keys())
        direct = set(changed_modules).intersection(modules)
        affected = set(direct)
        while True:
            expanded = affected | {k for k, m in modules.items() if affected.intersection(m.get('depends_on', []))}
            if expanded == affected: break
            affected = expanded
        requirements = {s for k in affected for s in modules[k].get('requirements', [])}
        spec_ids = {i['id'] for i in flow.input(state, 'spec', {'items': []})['items']}
        unknown += sorted(requirements - spec_ids)
        evidence = []
        for k in affected:
            refs = modules[k].get('evidence', [])
            if not refs: unknown.append('no evidence: ' + k)
            evidence += [flow.file_reference(flow.root / p) for p in refs]
        cases = [k for k, c in flow.active_cases(state).items() if requirements.intersection(SPEC_ID.findall(c.get('trace', '')))]
        record = {'id': 'I-' + content_hash({'mapping': mapping, 'changed': changed_modules})[:16],
                  'baseline_revision': flow.baseline(state), 'direct_modules': sorted(direct),
                  'possible_consumers': sorted(affected - direct), 'requirements': sorted(requirements),
                  'cases': sorted(cases), 'unknown': sorted(set(unknown)), 'evidence': evidence,
                  'confidence': 'needs-review' if unknown else 'explicit-map'}
        state['impacts'].append(record)
        return record
    return flow.mutate('impact', apply)


def triage(flow, data):
    data = fields(data, TRIAGE_FIELDS, 'Triage')
    def apply(state):
        if data.get('category') not in CATEGORIES or not text(data.get('id')) or not text(data.get('owner')) or not text(data.get('reason')):
            raise ValueError('Triage requires id, category, owner and reason')
        if data['id'] in state['issues']: raise ValueError('Issue already exists')
        cases = flow.active_cases(state)
        if not isinstance(data.get('cases'), list) or not data['cases'] or set(data['cases']) - cases.keys():
            raise ValueError('Issue requires known active cases')
        if not isinstance(data.get('evidence'), list) or not data['evidence']: raise ValueError('Triage requires local evidence')
        # Closure needs verified results from a selection planned after this triage (and manual checks after it).
        record = {**data, 'status': 'open', 'baseline_revision': flow.baseline(state),
                  'evidence': [flow.file_reference(flow.root / p) for p in data['evidence']],
                  'triage_seq': len(state['history']) + 1, 'retest_from_plan': len(state['plans'])}
        state['issues'][data['id']] = record
        state['closure'] = None
        return record
    return flow.mutate('triage', apply)


def proposal(flow, issue_id, data):
    data = fields(data, PROPOSAL_FIELDS, 'Proposal')
    def apply(state):
        issue = state['issues'][issue_id]
        if not text(data.get('author')) or not text(data.get('summary')) or not data.get('changes') or not data.get('acceptance'):
            raise ValueError('Proposal needs author, summary, changes and acceptance criteria')
        if data.get('baseline_revision') != flow.baseline(state): raise ValueError('Stale proposal baseline')
        active = flow.active_cases(state)
        retired = sorted(set(issue['cases']) - active.keys())
        if not set(issue['cases']).intersection(active):
            raise ValueError('All primary cases are obsolete; retire the issue explicitly')
        if data.get('retired_cases', []) != retired or (retired and not text(data.get('retirement_reason'))):
            raise ValueError('Proposal must explicitly acknowledge retired_cases and retirement_reason')
        scope = set(issue['cases']).intersection(active) | set(state['config'].get('smoke_cases', []))
        impact_evidence = []
        if issue['category'] == 'product_defect':
            match = next((i for i in reversed(state['impacts']) if i['id'] == data.get('impact_id') and i['baseline_revision'] == flow.baseline(state)), None)
            if not match or not all(flow.reference_valid(e) for e in match['evidence']):
                raise ValueError('Product proposal needs current evidence-backed impact')
            scope |= set(flow.active_cases(state)) if match['unknown'] else set(match['cases'])
            impact_evidence = copy.deepcopy(match['evidence'])
        if scope - flow.active_cases(state).keys():
            raise ValueError('Proposal scope includes retired cases; retire the issue or reconfigure selection first')
        if issue.get('proposal'):
            issue.setdefault('history', []).append({k: copy.deepcopy(issue[k]) for k in
                ('proposal', 'proposal_revision', 'proposal_review', 'patch', 'patch_review', 'retest', 'closure') if k in issue})
        issue['proposal'] = data
        issue['proposal_revision'] = content_hash(data)
        issue['proposed_retest_cases'] = sorted(scope)
        issue['impact_evidence'] = impact_evidence
        issue['status'] = 'proposed'
        for key in ('proposal_review', 'patch', 'patch_review', 'retest', 'closure', 'retirement'): issue.pop(key, None)
        state['closure'] = None
        return {'proposal_revision': issue['proposal_revision']}
    return flow.mutate('proposal', apply)


def review(flow, issue_id, stage, data):
    if stage not in ('proposal', 'patch'): raise ValueError('Review stage must be proposal or patch')
    data = fields(data, ('revision', 'actor', 'reason', 'decision', 'evidence'), 'Review')
    def apply(state):
        issue = state['issues'][issue_id]
        if not issue.get('proposal'): raise ValueError('No proposal to review; submit one first')
        if stage == 'patch' and not issue.get('patch'): raise ValueError('No patch to review; attach one first')
        target = issue['proposal_revision'] if stage == 'proposal' else issue['patch']['revision']
        author = issue['proposal']['author'] if stage == 'proposal' else issue['patch_author']
        if data.get('revision') != target or not text(data.get('actor')) or data['actor'] == author or not text(data.get('reason')):
            raise ValueError('Review needs exact revision, reason and independent reviewer')
        if data.get('decision') not in ('approved', 'rejected'): raise ValueError('Invalid review decision')
        if issue['proposal']['baseline_revision'] != flow.baseline(state): raise ValueError('Proposal is stale')
        if stage == 'patch' and not flow.reference_valid(issue['patch']): raise ValueError('Patch changed after submission')
        if not data.get('evidence'): raise ValueError('Review requires a local review artifact')
        issue[stage + '_review'] = {**data, 'evidence': flow.file_reference(flow.root / data['evidence'])}
        # Any new review decision replaces the retest binding; only an approval below installs one.
        issue.pop('retest', None)
        if stage == 'proposal': issue.pop('patch_review', None)
        if stage == 'patch' and data['decision'] == 'approved':
            if not issue.get('proposed_retest_cases'):
                raise ValueError('Proposal lacks a bound retest scope; submit a new proposal first')
            if issue.get('proposal_review', {}).get('decision') != 'approved' or not flow.reference_valid(issue['proposal_review']['evidence']):
                raise ValueError('Current proposal approval is required')
            retest = {'cases': issue['proposed_retest_cases'], 'baseline_revision': flow.baseline(state),
                      'proposal_revision': issue['proposal_revision'], 'patch_revision': issue['patch']['revision'],
                      'review': issue['patch_review']}
            issue['retest'] = {**retest, 'revision': content_hash(retest)}
        if (stage == 'proposal' and data['decision'] == 'approved' and issue['category'] not in ('product_defect', 'test_defect')
                and issue['proposal'].get('retired_cases')):
            # No code changes: the reviewed scope revision alone binds the surviving cases; no placeholder patch.
            retest = {'cases': issue['proposed_retest_cases'], 'baseline_revision': flow.baseline(state),
                      'proposal_revision': issue['proposal_revision'], 'review': issue['proposal_review'], 'scope_only': True}
            issue['retest'] = {**retest, 'revision': content_hash(retest)}
        issue['status'] = ('approved' if stage == 'proposal' else 'needs_retest') if data['decision'] == 'approved' else stage + '_rejected'
        state['closure'] = None
        return {'status': issue['status']}
    return flow.mutate('review:' + stage, apply)


def attach_patch(flow, issue_id, path, actor):
    def apply(state):
        issue = state['issues'][issue_id]
        if issue.get('proposal_review', {}).get('decision') != 'approved' or not actor:
            raise ValueError('An approved proposal and patch author are required')
        if issue['proposal']['baseline_revision'] != flow.baseline(state) or not flow.reference_valid(issue['proposal_review']['evidence']):
            raise ValueError('Proposal/review no longer matches the baseline')
        issue['patch'] = flow.file_reference(path)
        issue['patch_author'] = actor
        issue.pop('patch_review', None)
        issue.pop('retest', None)
        issue['status'] = 'patch_review'
        state['closure'] = None
        return issue['patch']
    return flow.mutate('attach_patch', apply)


def manual(flow, data):
    data = fields(data, MANUAL_FIELDS, 'Manual verification')
    def apply(state):
        if data.get('id') not in flow.active_cases(state): raise ValueError('Manual verification needs an active case id')
        c = flow.active_cases(state)[data['id']]
        if data.get('case_revision') != case_revision(c) or data.get('context_revision') != flow.case_context(state, c):
            raise ValueError('Stale manual verification')
        if not text(data.get('actor')) or data.get('verdict') != 'confirmed': raise ValueError('Manual confirmation needs actor and confirmed verdict')
        current = flow.latest_results(state).get(c['id'], {})
        if current.get('reconcile_required'):
            raise ValueError('Reconcile the collected run with record-run before manual verification')
        if current.get('status') in ('NG', 'Flaky'):
            raise ValueError('Cannot override an automated NG/Flaky with manual OK; triage and retest first')
        exps = data.get('expectations', [])
        if (not isinstance(exps, list) or any(not isinstance(e, dict) for e in exps) or [e.get('text') for e in exps] != c['expected']
                or any(e.get('verdict') != 'confirmed' or not isinstance(e.get('evidence'), list) or not e['evidence'] for e in exps)):
            raise ValueError('Every Expected line needs explicit confirmation and evidence')
        evidence = [flow.file_reference(flow.root / p) for e in exps for p in e['evidence']]
        state['manual'][c['id']] = {**data, 'evidence': evidence, 'seq': len(state['history']) + 1}
        state['closure'] = None
        return {'status': 'OK', 'origin': 'Manual'}
    return flow.mutate('manual_verification', apply)


def verified_after_triage(state, issue, result):
    """Recovery is proven only by a selection planned after the triage, or a manual check made after it."""
    if 'retest_from_plan' not in issue or 'triage_seq' not in issue:
        return False  # an issue from an earlier build is migrated on the next mutation; until then nothing proves recovery
    if result.get('origin') == 'Manual':
        return result.get('seq', 0) > issue['triage_seq']
    plans = [p['selection_id'] for p in state['plans']]
    return result.get('selection_id') in plans and plans.index(result['selection_id']) >= issue['retest_from_plan']


def close_issue(flow, issue_id, actor, reason):
    def apply(state):
        issue = state['issues'][issue_id]
        if not text(actor) or not text(reason): raise ValueError('Closure needs actor and reason')
        if issue['status'] == 'retired': raise ValueError('A retired issue cannot be closed')
        if not proofs_unchanged(flow, issue): raise ValueError('Issue, review or patch evidence changed')
        if issue['category'] in ('product_defect', 'test_defect'):
            if not change_valid(flow, state, issue):
                raise ValueError('Proposal/patch approval is stale or changed; propose and review against the current baseline')
        elif issue.get('retest'):
            retest, review = issue['retest'], issue.get('proposal_review', {})
            if (retest.get('baseline_revision') != flow.baseline(state) or review.get('decision') != 'approved'
                    or retest.get('review') != review or not flow.reference_valid(review.get('evidence'))):
                raise ValueError('Reviewed scope is stale or its approval was withdrawn; propose and review again')
        if issue['category'] == 'spec_ambiguity':
            if flow.describe(state)['unresolved_questions']: raise ValueError('Questions are unresolved')
        if not flow.approval_valid(state, 'audit'): raise ValueError('Current testcase audit approval is required')
        results = flow.latest_results(state); active = flow.active_cases(state)
        scope = required_cases(issue)
        if any(k not in active or results.get(k, {}).get('status') != 'OK' or not verified_after_triage(state, issue, results[k]) for k in scope):
            raise ValueError('Affected cases still require verified retest/manual completion after the triage')
        closure = {'actor': actor, 'reason': reason, 'contexts': {k: flow.case_context(state, active[k]) for k in scope}}
        if issue['status'] == 'closed' and issue.get('closure') == closure:
            return {'status': 'closed'}
        issue['status'] = 'closed'
        issue['closure'] = closure
        state['closure'] = None
        return {'status': 'closed'}
    return flow.mutate('close_issue', apply)


def retire_issue(flow, issue_id, actor, reason, revision):
    """Withdraw a no-longer-applicable issue without erasing its evidence or history."""
    def apply(state):
        if not text(actor) or not text(reason) or revision != flow.baseline(state):
            raise ValueError('Retirement requires actor, reason and exact baseline revision')
        issue = state['issues'][issue_id]
        if issue['status'] == 'retired': return {'status': 'retired'}
        cases = {c['id']: c for c in flow.input(state, 'cases', {'cases': []})['cases']}
        if any(k not in cases or not cases[k].get('obsolete') for k in issue['cases']):
            raise ValueError('Only issues whose primary cases are all obsolete can be retired')
        if not flow.finalized_valid(state) or not flow.approval_valid(state, 'audit'):
            raise ValueError('Finalize and audit current inputs before retiring an issue')
        if not proofs_unchanged(flow, issue): raise ValueError('Issue/patch evidence changed')
        active = flow.active_cases(state); results = flow.latest_results(state)
        surviving = set(required_cases(issue)).intersection(active)
        if any(results.get(k, {}).get('status') != 'OK' or not verified_after_triage(state, issue, results[k]) for k in surviving):
            raise ValueError('Surviving impacted cases still require retest before retirement')
        issue['retirement'] = {'actor': actor, 'reason': reason, 'baseline_revision': revision,
            'case_revisions': {k: case_revision(cases[k]) for k in issue['cases']},
            'contexts': {k: flow.case_context(state, active[k]) for k in surviving}}
        issue['status'] = 'retired'; state['closure'] = None
        return {'status': 'retired'}
    return flow.mutate('retire_issue', apply)
