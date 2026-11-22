"""Local workflow state and artifact engine. Does not run skills, apps or services."""
import contextlib
import copy
import datetime
import hashlib
import io
import json
import re
import shutil
import tempfile
import uuid
from pathlib import Path

from contracts import (atomic_write_json, case_revision, content_hash, read_json, safe_path, validate_cases,
                       validate_spec, validate_trace, workspace_lock, SPEC_ID, RETIRED_QUESTIONS, RESOLVED_QUESTIONS)

MODES = ('documents-only', 'attach-existing-local', 'managed-local')
GOALS = ('analyze', 'cases', 'verify', 'change')


class Workflow:
    def __init__(self, root):
        self.root = safe_path(root).resolve()

    def load(self):
        state = read_json(self.root / 'task.json')
        if state.get('schema_version') != 1:
            raise ValueError('Unsupported or legacy task schema; preserve original and migrate explicitly')
        for kind, ref in state['inputs'].items():
            data = self.read_snapshot(ref)
            ref.setdefault('canonical', self.canonical(kind, data))  # refs from earlier builds: compared like new ones
        for ref in state.get('config_files', {}).values():
            if not self.reference_valid(ref):
                raise ValueError('Task configuration file changed; restore the pinned file or initialize a new task')
        return state

    def sources_valid(self, state):
        return all(self.reference_valid(ref) for ref in self.input(state, 'spec', {}).get('sources', []))

    def snapshot(self, value):
        revision = content_hash(value)
        path = self.root / 'snapshots' / (revision + '.json')
        if path.exists():
            if content_hash(read_json(path)) != revision:
                raise ValueError('Snapshot was modified: ' + revision)
        else:
            atomic_write_json(path, value)
        return {'revision': revision, 'path': str(path.relative_to(self.root))}

    def read_snapshot(self, ref):
        p = safe_path(self.root / ref['path']).resolve()
        if not p.is_relative_to(self.root):
            raise ValueError('Snapshot must be inside this workspace')
        data = read_json(p)
        if content_hash(data) != ref['revision']:
            raise ValueError('Snapshot fingerprint mismatch')
        return data

    def input(self, state, name, default=None):
        return self.read_snapshot(state['inputs'][name]) if name in state['inputs'] else default

    def baseline(self, state):
        inputs = {k: {'revision': ref['revision'], 'path': ref['path']} for k, ref in state['inputs'].items()}
        return content_hash({'inputs': inputs, 'config': state['config'], 'config_files': state.get('config_files', {})})

    @staticmethod
    def canonical(kind, data):
        """Row order in a workbook or spec dump is display, not content: a re-sorted input is the same input."""
        key = {'spec': 'items', 'cases': 'cases', 'questions': 'questions'}.get(kind)
        return content_hash({**data, key: sorted(data[key], key=lambda x: x['id'])} if key else data)

    @staticmethod
    def migrate(state):
        """Issues recorded before closure was bound to a post-triage selection: the next selection counts as that."""
        for issue in state['issues'].values():
            issue.setdefault('retest_from_plan', len(state['plans']))
            issue.setdefault('triage_seq', len(state['history']))
        return state

    def mutate(self, event, fn):
        with workspace_lock(self.root):
            state = self.migrate(self.load())
            result = fn(state)
            # A no-op does not create another event or change the baseline.
            before = self.migrate(self.load())
            if state != before:
                state['history'].append({'seq': len(state['history']) + 1, 'event': event,
                                         'at': datetime.datetime.now(datetime.timezone.utc).isoformat()})
                atomic_write_json(self.root / 'task.json', state)
            return result

    def init(self, feature, mode='managed-local', goal='cases', config=None):
        if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', feature):
            raise ValueError('Feature must be a kebab-case slug')
        if mode not in MODES or goal not in GOALS:
            raise ValueError('Unsupported mode or goal')
        if config and (set(config) - {'smoke_cases', 'testcase_template', 'testcase_layout', 'runner'}):
            raise ValueError('Unsupported config keys; mode/goal are explicit init options')
        if config and 'smoke_cases' in config: self.check_smoke_ids(config['smoke_cases'])
        with workspace_lock(self.root):
            if (self.root / 'task.json').exists():
                raise ValueError('Task already exists; use resume')
            state = {'schema_version': 1, 'task_id': str(uuid.uuid4()), 'feature': feature,
                     'config': {'mode': mode, 'goal': goal, 'smoke_cases': [], **(config or {})},
                     'inputs': {}, 'approvals': {}, 'changes': {}, 'finalized': None,
                     'plans': [], 'runs': [], 'manual': {}, 'issues': {}, 'impacts': [],
                     'closure': None, 'history': []}
            state['config_files'] = {k: self.file_reference(self.root / state['config'][k])
                                     for k in ('testcase_template', 'testcase_layout') if state['config'].get(k)}
            atomic_write_json(self.root / 'task.json', state)
        return self.resume()

    def case_context(self, state, case):
        spec = self.input(state, 'spec', {'items': []})
        questions = self.input(state, 'questions', {'questions': []})
        sids = set(SPEC_ID.findall(case.get('trace', '')))
        qids = set(re.findall(r'(?<![\w:])Q-\d+\b', case.get('trace', '')))
        patches = sorted(i.get('retest', {}).get('revision', 'unbound:' + i['patch']['revision'])
                         for i in state['issues'].values()
                         if case['id'] in i.get('retest', {}).get('cases', i['cases'])
                         and i.get('patch_review', {}).get('decision') == 'approved')
        return content_hash({'case': case_revision(case),
                             'spec': [i for i in spec['items'] if i['id'] in sids],
                             'sources': spec.get('sources', []),
                             'questions': [self.question_semantics(q) for q in questions['questions']
                                           if q['id'] in qids or sids.intersection(q.get('items', []))],
                             'config': state['config'], 'patches': patches})

    @staticmethod
    def check_smoke_ids(ids):
        if not isinstance(ids, list) or any(not isinstance(k, str) or not k.strip() for k in ids) or len(ids) != len(set(ids)):
            raise ValueError('Smoke case IDs must be unique strings')

    @staticmethod
    def question_semantics(question):
        """Q&A meaning that can invalidate a result: canonical text, answer, resolution, links and decisions.

        Workbook display/history metadata, answer author and priority are not part of it."""
        from qa_xlsx import question_fields
        return {'id': question['id'], 'fields': question_fields({**question, 'no': question['id']}),
                **{k: question.get(k) for k in ('answer', 'status', 'resolution', 'items', 'retirement', 'reinstatement', 'reconfirmed_revision')}}

    def active_cases(self, state):
        return {c['id']: c for c in self.input(state, 'cases', {'cases': []})['cases'] if not c.get('obsolete')}

    def ingest(self, kind, data):
        if kind not in ('spec', 'cases', 'questions', 'coverage'):
            raise ValueError('Input kind must be spec, cases, questions or coverage')
        data = copy.deepcopy(data)
        if kind == 'spec':
            validate_spec(data)
            data['sources'] = [self.file_reference(self.root / (p['path'] if isinstance(p, dict) else p))
                               for p in data.get('sources', [])]
        elif kind == 'cases':
            validate_cases(data, require_trace=True)
        elif kind == 'questions':
            from qa_xlsx import question_fields
            if not isinstance(data.get('questions'), list):
                raise ValueError('questions must be an array')
            seen = set()
            for q in data['questions']:
                if not isinstance(q, dict): raise ValueError('Each question must be an object')
                qid = q.get('id', q.get('no', ''))
                if q.get('no') not in (None, '', qid): raise ValueError('Question id and no disagree: ' + str(qid))
                if not isinstance(qid, str) or not re.fullmatch(r'Q-\d+', qid) or qid in seen:
                    raise ValueError('Question ids must be unique Q-nnn ids')
                q['id'] = qid; seen.add(qid)
                if q.get('question') is not None or any(k.startswith('question_') for k in q):
                    q['question'] = question_fields({**q, 'no': qid})['question']
                q.pop('artifact_metadata', None)  # workbook display/history metadata is not Q&A input
                q.pop('no', None)
                update = q.get('answer_update')
                if update is not None and (not isinstance(update, dict) or not update.get('actor') or not str(update.get('reason', '')).strip()
                                           or not isinstance(update.get('replaces'), str)):
                    raise ValueError('answer_update needs actor, reason and replaces (the workbook answer it overrides): ' + qid)
                for column in ('target', 'spec_ref', 'type', 'assumption', 'priority', 'answer', 'answered_by', 'impacted_tc'):
                    if q.get(column) == '': q.pop(column)  # an empty workbook cell is the same as an absent field
                if q.get('resolution') == 'partial' and q.get('status') not in RETIRED_QUESTIONS:
                    q['status'] = 'Partial'
                if q.get('status', 'Open') not in ('Open', 'Partial', 'Answered', 'Closed', 'Needs reconfirmation', *RETIRED_QUESTIONS):
                    raise ValueError('Unsupported question status')
                if q.get('status') in ('Answered', 'Closed') and (not q.get('answer') or q.get('resolution') not in ('confirms', 'contradicts')):
                    raise ValueError('Resolved questions require an answer and a complete resolution')
        elif not isinstance(data.get('text'), str):
            raise ValueError('coverage input requires text with n/a justifications')

        def apply(state):
            old_cases = self.active_cases(state)
            contexts = {k: self.case_context(state, c) for k, c in old_cases.items()}
            old_all = {c['id']: c for c in self.input(state, 'cases', {'cases': []})['cases']}
            if kind == 'cases':
                if old_all.keys() - {c['id'] for c in data['cases']}:
                    raise ValueError('Retain removed case IDs with obsolete=true; cases may not disappear silently')
            if kind == 'questions':
                from qa_xlsx import question_revision
                previous = {q['id']: q for q in self.input(state, 'questions', {'questions': []})['questions']}
                incoming = {q['id']: q for q in data['questions']}
                if previous.keys() - incoming.keys():
                    raise ValueError('Questions may not disappear; use retire-question with a reviewed reason')
                for q in data['questions']:
                    old_q = previous.get(q['id'])
                    revision = question_revision({**q, 'no': q['id']})
                    changed = old_q and question_revision({**old_q, 'no': old_q['id']}) != revision
                    if old_q and old_q.get('status') in RETIRED_QUESTIONS and q.get('status') not in RETIRED_QUESTIONS:
                        decision = q.get('reinstatement') or {}
                        if (not decision.get('actor') or not str(decision.get('reason', '')).strip()
                                or decision.get('baseline_revision') != self.baseline(state) or decision.get('question_revision') != revision):
                            raise ValueError('Retired questions require an explicit reinstatement decision with actor, reason and exact reviewed revision')
                        if q.get('retirement'): decision['previous_retirement'] = q.pop('retirement')
                    if q.get('status') in RETIRED_QUESTIONS:
                        retirement = q.get('retirement') or {}
                        unchanged = old_q and not changed and old_q.get('status') == q['status'] and old_q.get('retirement') == retirement
                        if not unchanged:
                            if not old_q:
                                raise ValueError('New questions cannot start retired; ingest them active, then retire-question: ' + q['id'])
                            if old_q.get('status') in RETIRED_QUESTIONS and changed:
                                raise ValueError('Retired question text changed; reinstate it first or keep the retired row unchanged: ' + q['id'])
                            if (not retirement.get('actor') or not str(retirement.get('reason', '')).strip() or
                                retirement.get('baseline_revision') != self.baseline(state) or retirement.get('question_revision') != revision):
                                raise ValueError('Question retirement requires actor, reason and exact reviewed revision: ' + q['id'])
                            target = incoming.get(retirement.get('superseded_by'))
                            if q['status'] == 'Superseded' and (not target or target['id'] == q['id'] or target.get('status') in RETIRED_QUESTIONS):
                                raise ValueError('Superseded questions require a different active successor')
                        continue
                    if (changed or (old_q and old_q.get('status') == 'Needs reconfirmation')) and q.get('answer') and q.get('reconfirmed_revision') != revision:
                        q['status'] = 'Needs reconfirmation'
            old = state['inputs'].get(kind)
            new = {**self.snapshot(data), 'canonical': self.canonical(kind, data)}
            if old and old['canonical'] == new['canonical']:
                return {'changed': False}  # identical content, possibly re-sorted rows: the stored snapshot stays
            state['inputs'][kind] = new
            affected = []
            for cid, c in self.active_cases(state).items():
                if cid in old_cases and self.case_context(state, c) != contexts[cid]:
                    affected.append(cid)
                    if kind in ('spec', 'questions'):
                        state['changes'][cid] = {'previous_revision': case_revision(old_cases[cid]), 'input': kind,
                                                 'input_revision': new['revision'], 'reason': 'Baseline input changed'}
                    elif kind == 'cases' and cid in state['changes'] and case_revision(c) != case_revision(old_cases[cid]):
                        state['changes'][cid]['case_updated_for_input_revision'] = state['changes'][cid]['input_revision']
                        state['changes'][cid]['updated_case_revision'] = case_revision(c)
                elif kind == 'cases' and cid in old_all and old_all[cid].get('obsolete'):
                    # A revived case was authored against an older baseline; review it like an impacted case.
                    was = old_all[cid]
                    entry = {'previous_revision': case_revision(was), 'input': 'cases', 'input_revision': new['revision'],
                             'reason': 'Case revived; review it against the current spec and Q&A'}
                    if case_revision({**was, 'obsolete': False}) != case_revision(c):
                        entry.update(case_updated_for_input_revision=new['revision'], updated_case_revision=case_revision(c))
                    state['changes'][cid] = entry
                    affected.append(cid)
            state['finalized'] = None
            state['closure'] = None
            return {'changed': True, 'affected_cases': affected}
        return self.mutate('ingest:' + kind, apply)

    def retire_question(self, question_id, actor, reason, revision, superseded_by=None):
        from qa_xlsx import question_revision
        state = self.load()
        if not actor or not isinstance(reason, str) or not reason.strip() or revision != self.baseline(state):
            raise ValueError('Question retirement requires actor, reason and exact baseline revision')
        data = self.input(state, 'questions', {'questions': []})
        question = next((q for q in data['questions'] if q['id'] == question_id), None)
        if not question: raise ValueError('Unknown question: ' + question_id)
        question['status'] = 'Superseded' if superseded_by else 'Withdrawn'
        question['retirement'] = {'actor': actor, 'reason': reason, 'baseline_revision': revision,
                                  'question_revision': question_revision({**question, 'no': question_id}),
                                  'superseded_by': superseded_by}
        # ingest rechecks the exact revision while holding the writer lock.
        return self.ingest('questions', data)

    def reinstate_question(self, question_id, actor, reason, revision):
        from qa_xlsx import question_revision
        state = self.load()
        if not actor or not isinstance(reason, str) or not reason.strip() or revision != self.baseline(state):
            raise ValueError('Question reinstatement requires actor, reason and exact baseline revision')
        data = self.input(state, 'questions', {'questions': []})
        question = next((q for q in data['questions'] if q['id'] == question_id), None)
        if not question: raise ValueError('Unknown question: ' + question_id)
        if question.get('status') not in RETIRED_QUESTIONS: raise ValueError('Only retired questions can be reinstated')
        complete = question.get('answer') and question.get('resolution') in ('confirms', 'contradicts')
        question['status'] = 'Partial' if question.get('resolution') == 'partial' else 'Answered' if complete else 'Open'
        question['reinstatement'] = {'actor': actor, 'reason': reason, 'baseline_revision': revision,
                                     'question_revision': question_revision({**question, 'no': question_id}),
                                     'previous_retirement': question.pop('retirement', None)}
        return self.ingest('questions', data)

    def configure_selection(self, config, actor, reason, revision):
        if not isinstance(config, dict) or set(config) != {'smoke_cases'} or not isinstance(config['smoke_cases'], list):
            raise ValueError('Selection config must contain only smoke_cases as an array')
        ids = config['smoke_cases']
        self.check_smoke_ids(ids)
        def apply(state):
            if not actor or not reason.strip() or revision != self.baseline(state):
                raise ValueError('Selection change requires actor, reason and exact baseline revision')
            if set(ids) - self.active_cases(state).keys(): raise ValueError('Smoke cases must be active case IDs')
            old = state['config'].get('smoke_cases', [])
            if old == ids: return {'changed': False}
            state.setdefault('selection_history', []).append({'actor': actor, 'reason': reason,
                'baseline_revision': revision, 'before': old, 'after': ids})
            state['config']['smoke_cases'] = list(ids)
            state['finalized'] = None; state['closure'] = None
            return {'changed': True, 'next_action': 'reconcile_or_finalize'}
        return self.mutate('configure_selection', apply)

    def reconcile(self, decisions, actor):
        if not actor or not isinstance(decisions, list) or not decisions or any(not isinstance(d, dict) or not d.get('id') for d in decisions):
            raise ValueError('Reconciliation needs actor and explicit decisions with case ids')
        def apply(state):
            current = self.active_cases(state)
            for decision in decisions:
                cid = decision['id']; change = state['changes'].get(cid)
                if not change or decision.get('input_revision') != change['input_revision']:
                    raise ValueError('Stale reconciliation decision: ' + cid)
                if decision.get('action') != 'keep' or not decision.get('reason', '').strip() or cid not in current:
                    raise ValueError('Unchanged impacted cases require keep + reason; changed cases finalize automatically')
                change['decision'] = {**decision, 'actor': actor, 'case_revision': case_revision(current[cid])}
        self.mutate('reconcile', apply)
        return self.resume()

    def finalize(self):
        def apply(state):
            cases = self.input(state, 'cases'); spec = self.input(state, 'spec')
            if not self.sources_valid(state): raise ValueError('Spec source changed; ingest the new spec first')
            validate_cases(cases, require_trace=True); validate_trace(cases, spec)
            active = self.active_cases(state)
            questions = self.input(state, 'questions', {'questions': []})['questions']
            known_q = {q['id']: q for q in questions}
            for c in active.values():
                if c.get('kind') not in ('happy', 'edge', 'boundary', 'negative'):
                    raise ValueError('Case needs a valid coverage kind: ' + c['id'])
                qids = set(re.findall(r'(?<![\w:])Q-\d+\b', c.get('trace', '')))
                sids = set(SPEC_ID.findall(c.get('trace', '')))
                qids |= {q['id'] for q in questions if sids.intersection(q.get('items', []))}
                if qids - known_q.keys():
                    raise ValueError('Unknown question reference: ' + c['id'])
                unresolved = [known_q[q] for q in qids if known_q[q].get('status', 'Open') not in RESOLVED_QUESTIONS]
                if unresolved and not c.get('assumption'):
                    raise ValueError('Unresolved questions require assumption=true: ' + c['id'])
            for cid, change in state['changes'].items():
                if cid in active:
                    decision = change.get('decision', {})
                    reviewed = (decision.get('input_revision') == change['input_revision'] and
                                decision.get('case_revision') == case_revision(active[cid]))
                    updated = (change.get('case_updated_for_input_revision') == change['input_revision'] and
                               change.get('updated_case_revision') == case_revision(active[cid]))
                    if not reviewed and not updated:
                        raise ValueError('Impacted unchanged case needs reconciliation: ' + cid)
            trace = copy.deepcopy(spec)
            for item in trace['items']:
                linked = [c for c in active.values() if item['id'] in SPEC_ID.findall(c.get('trace', ''))]
                item['tc'] = [c['id'] for c in linked]
                item['qa'] = [q['id'] for q in questions if item['id'] in q.get('items', []) and q.get('status') not in RETIRED_QUESTIONS]
                item['assumption_only'] = bool(linked) and all(c.get('assumption') for c in linked)
            revision = self.baseline(state)
            dest = self.root / 'artifacts' / revision
            dest.parent.mkdir(parents=True, exist_ok=True)
            staging = Path(tempfile.mkdtemp(prefix='.finalize-', dir=dest.parent))
            final_dest = dest
            dest = staging
            atomic_write_json(dest / 'cases.json', cases)
            atomic_write_json(dest / 'trace.json', trace)
            (dest / 'coverage.md').write_text(self.input(state, 'coverage', {'text': ''})['text'])
            import tc_xlsx
            with contextlib.redirect_stdout(io.StringIO()) as output:
                rc = tc_xlsx.coverage(dest / 'cases.json', dest / 'coverage.md', dest / 'trace.json')
            (dest / 'coverage.txt').write_text(output.getvalue())
            if rc:
                raise ValueError('Coverage gate failed; see ' + str(dest / 'coverage.txt'))
            # Preserve workbook history from previous finalized versions, never mutate them.
            previous = state.get('last_finalized')
            workbook = dest / 'Testcase.xlsx'
            if previous and not self.artifact_valid(previous):
                raise ValueError('Previous workbook/artifact changed; restore its pinned revision before finalizing')
            if previous and not workbook.exists():
                shutil.copyfile(self.root / previous['path'] / 'Testcase.xlsx', workbook)
                self.copy_sidecar(self.root / previous['path'] / 'Testcase.xlsx', workbook)
            normalized = {**cases, 'sheet': cases.get('sheet', 'Testcase_' + state['feature'])}
            atomic_write_json(dest / 'cases.json', normalized)
            with contextlib.redirect_stdout(io.StringIO()):
                layout = self.layout(state)
                template = self.root / state['config']['testcase_template'] if state['config'].get('testcase_template') else tc_xlsx.TEMPLATE
                tc_xlsx.write(dest / 'cases.json', workbook, template, layout, state['feature'])
                import cases_ts
                cases_ts.main(dest / 'cases.json', dest / 'cases.gen.ts')
                import qa_xlsx
                normalized_q = {'questions': [{**q, 'no': q['id']} for q in questions]}
                atomic_write_json(dest / 'questions.json', normalized_q)
                # Export the current normalized Q&A. Previous immutable exports retain client history.
                qa_xlsx.write(dest / 'questions.json', dest / 'QA.xlsx')
            # Publish a new immutable artifact directory; preserve interrupted drafts for diagnosis.
            if final_dest.exists():
                final_dest = final_dest.with_name(revision + '-' + uuid.uuid4().hex[:8])
            dest.rename(final_dest)
            ref = {'revision': revision, 'path': str(final_dest.relative_to(self.root)),
                   'files': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in final_dest.iterdir() if p.is_file()}}
            if state['finalized'] != ref: state['closure'] = None
            state['finalized'] = ref; state['last_finalized'] = ref
            state['changes'] = {}
            return ref
        return self.mutate('finalize', apply)

    @staticmethod
    def copy_sidecar(source, dest):
        """Workbook revision metadata travels in a sidecar JSON, not inside the workbook."""
        import tc_xlsx
        if tc_xlsx.sidecar(source).exists():
            shutil.copyfile(tc_xlsx.sidecar(source), tc_xlsx.sidecar(dest))

    def finalized_valid(self, state):
        ref = state['finalized']
        if not ref or ref['revision'] != self.baseline(state): return False
        return self.artifact_valid(ref)

    def artifact_valid(self, ref):
        try:
            return bool(ref.get('files')) and all(hashlib.sha256(safe_path(self.root / ref['path'] / name).read_bytes()).hexdigest() == digest
                                                 for name, digest in ref['files'].items())
        except (OSError, ValueError):
            return False

    def layout(self, state):
        import tc_xlsx
        path = state['config'].get('testcase_layout')
        if path: self.file_reference(self.root / path)
        template = state['config'].get('testcase_template')
        if template: self.file_reference(self.root / template)
        return tc_xlsx.load_layout(self.root / path if path else None)

    def approve(self, kind, actor, evidence=None, revision=None):
        if kind not in ('analysis', 'audit', 'assumptions', 'no-cases') or not actor:
            raise ValueError('Approval requires kind and actor')
        def apply(state):
            if not self.sources_valid(state): raise ValueError('Spec source changed; ingest the new spec first')
            if revision != self.baseline(state):
                raise ValueError('Approval requires the exact reviewed baseline revision')
            if kind != 'analysis' and not self.finalized_valid(state):
                raise ValueError('Finalize current inputs before approval')
            if kind == 'analysis' and 'spec' not in state['inputs']:
                raise ValueError('No spec baseline')
            proof = self.file_reference(evidence) if evidence else None
            if kind == 'audit' and not proof:
                raise ValueError('Audit approval requires the independent audit artifact')
            if kind == 'no-cases':
                cases = self.input(state, 'cases', {'cases': []})['cases']
                if not cases or self.active_cases(state) or not self.approval_valid(state, 'audit'):
                    raise ValueError('No-cases approval requires all cases obsolete and current audit approval')
                if not proof: raise ValueError('No-cases approval requires explicit scope decision evidence')
                decision = read_json(evidence)
                if (decision.get('baseline_revision') != revision or not decision.get('reason', '').strip()
                        or decision.get('retired_cases') != sorted(c['id'] for c in cases)):
                    raise ValueError('Scope decision requires exact baseline, reason and sorted retired_cases')
            if kind == 'audit':
                audit = read_json(evidence)
                if audit.get('schema_version') != 1 or audit.get('baseline_revision') != revision or audit.get('source_spec_revision') != state['inputs']['spec']['revision']:
                    raise ValueError('Audit artifact does not match current spec/baseline')
                if not audit.get('author') or audit['author'] == actor or not isinstance(audit.get('findings'), list):
                    raise ValueError('Audit requires an independent author and findings array')
                if any(f.get('disposition') not in ('resolved', 'accepted') or not f.get('reason') for f in audit['findings']):
                    raise ValueError('Unresolved audit findings prevent approval')
            state['approvals'][kind] = {'revision': self.baseline(state), 'actor': actor, 'evidence': proof}
            state['closure'] = None  # a delivery embeds the decisions that were current when it was produced
        self.mutate('approve:' + kind, apply)
        return self.resume()

    def approval_valid(self, state, kind):
        approval = state['approvals'].get(kind, {})
        return approval.get('revision') == self.baseline(state) and self.reference_valid(approval.get('evidence'))

    def file_reference(self, path):
        p = safe_path(path).resolve()
        if not p.is_relative_to(self.root) or not p.is_file():
            raise ValueError('Evidence must be an existing file inside this task workspace')
        return {'path': str(p.relative_to(self.root)), 'revision': hashlib.sha256(p.read_bytes()).hexdigest()}

    def reference_valid(self, ref):
        if ref is None:
            return True
        try:
            return self.file_reference(self.root / ref['path']) == ref
        except (ValueError, OSError):
            return False

    def latest_results(self, state):
        from result_state import latest_results
        return latest_results(self, state)

    def plan(self, scope='affected', budget_seconds=None):
        if scope not in ('full', 'affected', 'changed') or (budget_seconds is not None and budget_seconds <= 0):
            raise ValueError('Invalid scope or budget')
        def apply(state):
            status = self.describe(state)
            if status['next_action'] not in ('plan_run', 'review_results', 'close_local', 'resolve_issues', 'done_local', 'budget_exhausted_incomplete') or not self.approval_valid(state, 'audit') or not self.finalized_valid(state):
                raise ValueError('Task is not ready to plan a run: ' + status['next_action'])
            cases = self.active_cases(state); current = self.latest_results(state)
            selected = set(cases) if scope == 'full' else {k for k in cases if current.get(k, {}).get('status') != 'OK'}
            if scope == 'changed':
                previous = {}
                for run in state['runs']: previous.update(run['cases'])
                selected = {k for k, c in cases.items() if previous.get(k, {}).get('case_revision') != case_revision(c) or current.get(k, {}).get('status') != 'OK'}
            smoke = set(state['config'].get('smoke_cases', []))
            if smoke - cases.keys():
                raise ValueError('Unknown smoke case IDs')
            selected |= smoke
            from task_lifecycle import required_cases
            for issue in state['issues'].values():  # an open issue is closed only by a run planned after its triage
                if issue['status'] not in ('closed', 'retired'): selected |= set(required_cases(issue)).intersection(cases)
            # Uncertain impact expands to all active cases, never silently narrows regression.
            if state['impacts'] and state['impacts'][-1].get('baseline_revision') == self.baseline(state):
                impact = state['impacts'][-1]
                selected |= set(impact['cases'])
                if impact['unknown'] or not all(self.reference_valid(e) for e in impact['evidence']): selected = set(cases)
            selection = {'selection_id': str(uuid.uuid4()), 'baseline_revision': self.baseline(state),
                         'scope': scope, 'selected': sorted(selected), 'deferred': sorted(set(cases) - selected),
                         'budget_seconds': budget_seconds, 'case_revisions': {k: case_revision(cases[k]) for k in selected},
                         'contexts': {k: self.case_context(state, cases[k]) for k in selected}}
            state['plans'].append(selection)
            return selection
        return self.mutate('plan_run', apply)

    def record_run(self, run_dir):
        from result_state import record_run
        return record_run(self, run_dir)

    def retire_run(self, run, actor, reason):
        """Mark a recorded run as lost or unusable. Its cases need a new run; it never yields a verified result again."""
        if not actor or not isinstance(reason, str) or not reason.strip():
            raise ValueError('Run retirement requires actor and reason')
        def apply(state):
            target = str(run)
            resolved = str(safe_path(self.root / target).resolve()) if not any(r['run_id'] == target for r in state['runs']) else None
            record = next((r for r in state['runs'] if r['run_id'] == target or (resolved and Path(r['run_dir']).resolve() == Path(resolved))), None)
            if not record: raise ValueError('Unknown recorded run: ' + target)
            if record.get('retirement'): return {'run_id': record['run_id'], 'retired': True}
            record['retirement'] = {'actor': actor, 'reason': reason.strip(), 'seq': len(state['history']) + 1}
            state['closure'] = None
            return {'run_id': record['run_id'], 'retired': True}
        return self.mutate('retire_run', apply)

    def issue_valid(self, state, issue, results):
        from task_lifecycle import change_valid, required_cases, proofs_unchanged
        active = self.active_cases(state)
        if issue['status'] == 'retired':
            retirement = issue.get('retirement', {})
            all_cases = {c['id']: c for c in self.input(state, 'cases', {'cases': []})['cases']}
            return (retirement.get('baseline_revision') == self.baseline(state)
                    and set(retirement.get('case_revisions', {})) == set(issue['cases'])
                    and all(k in all_cases and all_cases[k].get('obsolete') and case_revision(all_cases[k]) == rev
                            for k, rev in retirement['case_revisions'].items())
                    and proofs_unchanged(self, issue)
                    and all(k in active and context == self.case_context(state, active[k]) and results.get(k, {}).get('status') == 'OK'
                            for k, context in retirement.get('contexts', {}).items()))
        if issue['status'] != 'closed' or not issue.get('closure'):
            return False
        if not proofs_unchanged(self, issue): return False
        if issue['category'] in ('product_defect', 'test_defect'):
            if not change_valid(self, state, issue): return False
        if set(issue['closure']['contexts']) != set(required_cases(issue)): return False
        return all(k in active and context == self.case_context(state, active[k]) and results.get(k, {}).get('status') == 'OK'
                   for k, context in issue['closure']['contexts'].items())

    def describe(self, state):
        active = self.active_cases(state)
        has_cases = bool(self.input(state, 'cases', {'cases': []})['cases'])
        questions = self.input(state, 'questions', {'questions': []})['questions']
        unresolved = [q['id'] for q in questions if q.get('status', 'Open') not in RESOLVED_QUESTIONS]
        results = self.latest_results(state)
        run_sync = {r['run_id']: {'run_id': r['run_id'], 'run_dir': r['run_dir'], 'reason': r['reason']}
                    for r in results.values() if r.get('reconcile_required')}
        invalid_smoke = sorted(set(state['config'].get('smoke_cases', [])) - active.keys())
        assumptions = [k for k, c in active.items() if c.get('assumption')]
        goal = state['config']['goal']
        if 'spec' not in state['inputs']: action = 'ingest_spec'
        elif not self.sources_valid(state): action = 'ingest_changed_spec_sources'
        elif goal == 'analyze': action = 'close_local' if self.approval_valid(state, 'analysis') else 'review_analysis'
        elif not has_cases: action = 'generate_cases'
        elif not self.finalized_valid(state): action = 'reconcile_or_finalize'
        elif invalid_smoke: action = 'reconfigure_selection'
        elif (unresolved or assumptions) and not self.approval_valid(state, 'assumptions'): action = 'answer_questions_or_approve_assumptions'
        elif not self.approval_valid(state, 'audit'): action = 'independent_audit_and_approval'
        elif run_sync: action = 'reconcile_run'
        elif any(not self.issue_valid(state, i, results) for i in state['issues'].values()): action = 'resolve_issues'
        elif not active and not self.approval_valid(state, 'no-cases'): action = 'review_retired_scope'
        elif not active: action = 'close_local'
        elif goal == 'cases': action = 'close_local'
        elif state['runs'] and state['runs'][-1]['budget_exceeded']: action = 'budget_exhausted_incomplete'
        elif active and all(results.get(k, {}).get('status') == 'OK' for k in active): action = 'close_local'
        elif results: action = 'review_results'
        else: action = 'plan_run'
        if state.get('closure') and state['closure']['baseline_revision'] == self.baseline(state) and action == 'close_local' and self.artifact_valid(state['closure']): action = 'done_local'
        return {'feature': state['feature'], 'mode': state['config']['mode'], 'goal': goal,
                'baseline_revision': self.baseline(state), 'next_action': action, 'unresolved_questions': unresolved,
                'assumption_cases': assumptions, 'invalid_smoke_cases': invalid_smoke, 'run_sync': list(run_sync.values()),
                'changes': state['changes'], 'outputs': state['finalized'] if self.finalized_valid(state) else None,
                'cases': [{'id': k, 'case_revision': case_revision(c), 'context_revision': self.case_context(state, c),
                           'status': results.get(k, {}).get('status', 'Not test'), 'expected': c['expected']} for k, c in active.items()],
                'issues': state['issues'], 'capabilities': {'requires_install': False, 'requires_login': False, 'executes_apps': False}}

    def resume(self):
        return self.describe(self.load())

    def close(self, actor, round_number=None):
        if not actor: raise ValueError('Local closure needs a reviewer')
        def apply(state):
            action = self.describe(state)['next_action']
            if action not in ('close_local', 'done_local'):
                raise ValueError('Task is incomplete: ' + action)
            if action == 'done_local' and (round_number is None or str(round_number) == state['closure'].get('round')):
                return state['closure']
            import html
            import tc_xlsx
            results = list(self.latest_results(state).values())
            layout = self.layout(state)
            rounds = {str(c['round']) for c in results if c.get('round') is not None}
            if round_number is None and len(rounds) > 1:
                raise ValueError('Current results span multiple Excel rounds; choose close --round explicitly')
            chosen_round = str(round_number) if round_number is not None else next(iter(rounds), next(iter(layout['rounds'])))
            if chosen_round not in layout['rounds']: raise ValueError('Unknown Excel round: ' + chosen_round)
            key = content_hash({'baseline': self.baseline(state), 'results': results, 'round': chosen_round})
            final_dest = self.root / 'completion' / key
            final_dest.parent.mkdir(parents=True, exist_ok=True)
            dest = Path(tempfile.mkdtemp(prefix='.close-', dir=final_dest.parent))
            writeback = ''
            for kind, ref in state['inputs'].items():
                atomic_write_json(dest / (kind + '.json'), self.read_snapshot(ref))
            if state['finalized']:
                source = self.root / state['finalized']['path']
                for name in ('Testcase.xlsx', 'QA.xlsx'):
                    shutil.copyfile(source / name, dest / name)
                    self.copy_sidecar(source / name, dest / name)
                if results:
                    atomic_write_json(dest / 'current-results.json', {'cases': results})
                    sheet = read_json(source / 'cases.json')['sheet'][:31]
                    with contextlib.redirect_stdout(io.StringIO()) as output:
                        tc_xlsx.results(dest / 'current-results.json', dest / 'Testcase.xlsx', sheet, chosen_round, datetime.date.today(), layout)
                    writeback = output.getvalue()
            summary = {'baseline_revision': self.baseline(state), 'actor': actor, 'delivery': 'local', 'results': results,
                       'runs': [{'run_id': r['run_id'], 'path': r['run_dir']} for r in state['runs']],
                       'issues': state['issues'], 'history': state['history'], 'excel_writeback': writeback, 'round': chosen_round,
                       'unresolved_questions': self.describe(state)['unresolved_questions'],
                       'goal': state['config']['goal'],
                       'test_execution_claimed': bool(results) and state['config']['goal'] in ('verify', 'change'),
                       'no_applicable_cases': not self.active_cases(state) and self.approval_valid(state, 'no-cases'),
                       'scope_decision': state['approvals'].get('no-cases') if not self.active_cases(state) else None}
            atomic_write_json(dest / 'summary.json', summary)
            rows = ''.join('<tr><td>' + html.escape(c['id']) + '</td><td>' + html.escape(c['status']) + '</td><td>' + html.escape(c.get('origin', 'Automated')) + '</td></tr>' for c in results)
            scope_note = '<p>No applicable cases; scope retirement reviewed. No test execution claimed.</p>' if summary['no_applicable_cases'] else ''
            (dest / 'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Local completion</title><h1>' + html.escape(state['feature']) + '</h1><p>Goal: ' + html.escape(state['config']['goal']) + '</p><p>Baseline: ' + html.escape(self.baseline(state)) + '</p>' + scope_note + '<table><tr><th>Case</th><th>Verified result</th><th>Origin</th></tr>' + rows + '</table><p><a href="summary.json">Decisions and run provenance</a></p><pre>' + html.escape(writeback) + '</pre>', encoding='utf-8')
            if final_dest.exists(): final_dest = final_dest.with_name(key + '-' + uuid.uuid4().hex[:8])
            dest.rename(final_dest)
            state['closure'] = {'baseline_revision': self.baseline(state), 'actor': actor, 'delivery': 'local', 'round': chosen_round, 'path': str(final_dest.relative_to(self.root)),
                                'files': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in final_dest.iterdir() if p.is_file()}}
            return state['closure']
        return self.mutate('close_local', apply)
