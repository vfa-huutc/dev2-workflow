"""Recorded execution order and reconciliation of local, mutable run artifacts."""
from pathlib import Path

from contracts import case_revision, content_hash, read_json, safe_path
import run_results


def _execution_revision(result):
    """Execution identity excludes verifier decisions and run bookkeeping metadata."""
    cases = result['cases']
    if isinstance(cases, dict):
        cases = cases.values()  # Derive identity for records saved before this field existed.
    # Each result_revision already binds the case snapshot, attempts, history and evidence bytes.
    return content_hash({'cases': sorted(
        ({'id': case['id'], 'result_revision': case['result_revision']} for case in cases),
        key=lambda case: case['id']), 'quarantined': result.get('quarantined', [])})


def _pending_record(run, value, reason, live=None, retest=False):
    """An unrecorded update never inherits an earlier verified success."""
    current = next((c for c in (live or {}).get('cases', []) if c['id'] == value['id']), None)
    # Preserve observed failure while requiring reconciliation. An unrecorded OK is not trusted.
    status = current['status'] if not retest and current and current['status'] in ('NG', 'Flaky') else 'Pending'
    verdict = 'stale_baseline' if retest else 'unreconciled'
    return {**value, 'status': status, 'reason': reason, 'note': reason,
            'verified': verdict, 'verification': {'verdict': verdict, 'reason': reason},
            ('retest_required' if retest else 'reconcile_required'): True,
            'run_id': run['run_id'], 'run_dir': run['run_dir'], 'seq': run.get('seq', 0), 'selection_id': run.get('selection_id')}


def latest_results(flow, state):
    """Resolve by execution order, checking both captured and currently collected artifacts."""
    active = flow.active_cases(state)
    baseline = flow.baseline(state)
    contexts = {cid: flow.case_context(state, case) for cid, case in active.items()}
    found, sequence, execution_drift = {}, {}, []
    for run in reversed(state['runs']):
        eligible = {cid: value for cid, value in run['cases'].items()
                    if cid in active and run['contexts'][cid] == contexts[cid]}
        if not eligible:
            continue
        relevant = {cid: value for cid, value in eligible.items() if cid not in found}
        if run.get('retirement'):
            # A retired run proves nothing any more; its cases wait for a new selection unless a newer run covers them.
            # An observed failure stays visible: retiring a run never turns NG into something a manual check can confirm.
            for cid, value in relevant.items():
                sequence[cid] = run.get('seq', 0)
                record = _pending_record(run, value, 'Run retired: ' + run['retirement']['reason'], None, retest=True)
                if value.get('status') in ('NG', 'Flaky'): record['status'] = value['status']
                found[cid] = record
            continue
        captured, live, reason, new_execution = None, None, '', False
        recorded_baseline = run.get('baseline_revision')
        try:
            captured = flow.read_snapshot(run['snapshot'])
            recorded_baseline = captured.get('run_metadata', {}).get('baseline_revision', recorded_baseline)
            live = read_json(Path(run['run_dir']) / 'results.json')
            run_results.validate_result_integrity(live, run['run_dir'])
            if content_hash(live) != run['snapshot']['revision']:
                reason = 'Collected results changed; reconcile with record-run ' + run['run_dir']
                new_execution = (live['run_id'] != run['run_id']
                                 or _execution_revision(live) != _execution_revision(captured))
            else:
                run_results.validate_result_integrity(captured, run['run_dir'])
        except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
            # Do not use partially validated live data to claim a status.
            live = None
            reason = 'Run or evidence requires repair and record-run reconciliation: ' + str(exc)
            new_execution = True
        stale_baseline = recorded_baseline is not None and recorded_baseline != baseline
        if reason and stale_baseline:
            reason = 'Prior-baseline results or evidence changed; create a new selection and run a current-baseline retest.'
        if reason and new_execution and not stale_baseline:
            # A reused older directory may contain a newer execution than every recorded run.
            # Verdict and metadata changes keep the old order; changed execution results cannot.
            execution_drift.append((run, eligible, reason, live))
        for cid, value in relevant.items():
            sequence[cid] = run.get('seq', 0)
            if reason:
                found[cid] = _pending_record(run, value, reason, live, retest=stale_baseline)
            else:
                found[cid] = {**value, 'round': captured.get('run_metadata', {}).get('round'),
                              'seq': run.get('seq', 0), 'selection_id': run.get('selection_id')}
    for run, eligible, reason, live in reversed(execution_drift):  # the newest drifted execution has the last word
        for cid, value in eligible.items():
            found[cid] = _pending_record(run, value, reason, live)
    for cid, manual in state['manual'].items():
        current = found.get(cid, {})
        if (cid in active and manual['context_revision'] == contexts[cid]
                and manual.get('seq', 0) > sequence.get(cid, -1)
                and current.get('status') not in ('NG', 'Flaky')
                and not current.get('reconcile_required')
                and all(flow.reference_valid(ref) for ref in manual['evidence'])):
            found[cid] = {'id': cid, 'status': 'OK', 'origin': 'Manual', 'actor': manual['actor'],
                          'case_revision': case_revision(active[cid]), 'seq': manual.get('seq', 0)}
    return found


def _selection_id(flow, run):
    """Selection bound to a recorded run; older records carry it only inside the captured snapshot."""
    if run.get('selection_id'):
        return run['selection_id']
    try:
        return flow.read_snapshot(run['snapshot']).get('run_metadata', {}).get('selection_id')
    except (ValueError, OSError, KeyError, TypeError):
        return None


def record_run(flow, run_dir):
    """Record/reconcile live results; execution order follows plan order and provenance stays bound."""
    run_dir = safe_path(run_dir).resolve()
    if not run_dir.is_relative_to(flow.root):
        raise ValueError('Run must be inside task workspace')

    def apply(state):
        result = read_json(run_dir / 'results.json')
        if not flow.sources_valid(state) or not flow.finalized_valid(state) or not flow.approval_valid(state, 'audit'):
            raise ValueError('Run requires current finalized cases and audit approval')
        run_results.validate_result_integrity(result, run_dir)
        if result.get('quarantined'):
            raise ValueError('Quarantined report entries must be resolved before recording a run')
        unbound = [c['id'] for c in result['cases'] if c.get('verification', {}).get('unbound')]
        if unbound:
            raise ValueError('Legacy schema-1 verdicts are not revision-bound: ' + ', '.join(unbound) + '; apply a schema-2 packet before recording')
        metadata = result.get('run_metadata', {})
        if any(result.get(k) != metadata.get(k) for k in ('selection_id', 'baseline_revision', 'elapsed_seconds')):
            raise ValueError('Run metadata aliases differ from the fingerprinted provenance')
        selection = next((p for p in state['plans'] if p['selection_id'] == metadata.get('selection_id')), None)
        if (not selection or metadata.get('baseline_revision') != selection['baseline_revision']
                or selection['baseline_revision'] != flow.baseline(state)):
            raise ValueError('Run lacks matching selection/baseline provenance')
        cases = {c['id']: c for c in result['cases']}
        if set(cases) != set(selection['selected']):
            raise ValueError('Run results must match the selected IDs exactly')
        active = flow.active_cases(state)
        for cid, case in cases.items():
            if (cid not in active or case.get('case_revision') != selection['case_revisions'][cid]
                    or selection['contexts'][cid] != flow.case_context(state, active[cid])):
                raise ValueError('Stale run case/context: ' + cid)
        budget = selection['budget_seconds']
        if budget is not None and (not isinstance(metadata.get('elapsed_seconds'), (int, float))
                                   or isinstance(metadata.get('elapsed_seconds'), bool) or metadata['elapsed_seconds'] < 0):
            raise ValueError('Budgeted run requires elapsed_seconds')
        budget_exceeded = budget is not None and metadata['elapsed_seconds'] > budget
        # Execution order is the plan order of each run's selection; it is fixed before the run exists.
        plans = [p['selection_id'] for p in state['plans']]
        order = {r['run_id']: (plans.index(_selection_id(flow, r)) if _selection_id(flow, r) in plans else -1) for r in state['runs']}
        mine = plans.index(selection['selection_id'])
        existing = next((r for r in state['runs'] if r['run_id'] == result['run_id'] or Path(r['run_dir']).resolve() == run_dir), None)
        if existing and existing['run_id'] != result['run_id']:
            raise ValueError('Run directory is already recorded under run ' + existing['run_id']
                             + '; restore its recorded results or use a new run directory')
        if existing and Path(existing['run_dir']).resolve() != run_dir:
            raise ValueError('Run ID already belongs to another run directory')
        if existing and existing.get('retirement'):
            raise ValueError('Run ' + existing['run_id'] + ' was retired; plan a new selection and run it in a new directory')
        if existing and existing['snapshot']['revision'] == content_hash(result):
            flow.snapshot(result)  # restore a missing snapshot file; the record itself is unchanged
            return {'recorded': False, 'budget_exceeded': existing['budget_exceeded']}
        if existing and (_selection_id(flow, existing) != selection['selection_id']
                         or existing['baseline_revision'] != metadata['baseline_revision'] or existing['contexts'] != selection['contexts']):
            raise ValueError('A recorded execution cannot be rebound to another selection or baseline; plan a new selection and run it in a new directory')
        if not existing and any(o == mine for o in order.values()):
            raise ValueError('Selection already has a recorded execution; plan a new selection for a rerun')

        execution_revision = _execution_revision(result)
        same_execution = existing is not None and _execution_revision(existing) == execution_revision
        if existing and not same_execution and any(o > mine for o in order.values()):
            raise ValueError('A recorded run directory was re-executed after a newer selection ran; previous runs stay immutable. '
                             'Restore the recorded results, or plan a new selection and run it in a new directory')
        seq = existing.get('seq', 0) if same_execution else len(state['history']) + 1
        record = {'run_id': result['run_id'], 'run_revision': result['run_revision'], 'seq': seq,
                  'execution_revision': execution_revision, 'selection_id': selection['selection_id'],
                  'baseline_revision': metadata['baseline_revision'],
                  'run_dir': str(run_dir), 'snapshot': flow.snapshot(result), 'contexts': selection['contexts'],
                  'budget_exceeded': budget_exceeded, 'cases': cases}
        if same_execution:
            # Delayed verdicts and bookkeeping corrections update this execution in place.
            state['runs'] = [record if r['run_id'] == record['run_id'] else r for r in state['runs']]
        else:
            # A first record of an older selection takes its plan position; it never becomes the newest execution.
            others = [r for r in state['runs'] if r['run_id'] != record['run_id']]
            position = sum(1 for r in others if order[r['run_id']] <= mine)
            state['runs'] = others[:position] + [record] + others[position:]
        state['closure'] = None
        return {'recorded': True, 'budget_exceeded': budget_exceeded}

    return flow.mutate('record_run', apply)
