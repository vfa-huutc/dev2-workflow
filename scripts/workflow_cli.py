# /// script
# requires-python = ">=3.10"
# dependencies = ["openpyxl>=3.1"]
# ///
"""Local workflow CLI. Python only; never dispatches a skill or starts an application."""
import argparse
import json
from pathlib import Path
from contracts import read_json
from workflow import Workflow
import task_lifecycle as lifecycle


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workspace', required=True)
    sub = p.add_subparsers(dest='command', required=True)
    q = sub.add_parser('init'); q.add_argument('feature'); q.add_argument('--mode', default='managed-local'); q.add_argument('--goal', default='cases'); q.add_argument('--config')
    sub.add_parser('resume'); sub.add_parser('finalize')
    q = sub.add_parser('ingest'); q.add_argument('kind'); q.add_argument('input'); q.add_argument('--finalize', action='store_true', help='finalize right after a changed ingest (one step per case edit)')
    q = sub.add_parser('reconcile'); q.add_argument('input'); q.add_argument('--actor', required=True)
    q = sub.add_parser('retire-question'); q.add_argument('question'); q.add_argument('--actor', required=True); q.add_argument('--reason', required=True); q.add_argument('--revision', required=True); q.add_argument('--superseded-by')
    q = sub.add_parser('reinstate-question'); q.add_argument('question'); q.add_argument('--actor', required=True); q.add_argument('--reason', required=True); q.add_argument('--revision', required=True)
    q = sub.add_parser('configure-selection'); q.add_argument('input'); q.add_argument('--actor', required=True); q.add_argument('--reason', required=True); q.add_argument('--revision', required=True)
    q = sub.add_parser('approve'); q.add_argument('kind'); q.add_argument('--actor', required=True); q.add_argument('--evidence'); q.add_argument('--revision', required=True)
    q = sub.add_parser('plan'); q.add_argument('--scope', default='affected'); q.add_argument('--budget-seconds', type=int)
    q = sub.add_parser('record-run'); q.add_argument('run_dir')
    q = sub.add_parser('retire-run'); q.add_argument('run', help='recorded run id or run directory'); q.add_argument('--actor', required=True); q.add_argument('--reason', required=True)
    q = sub.add_parser('close'); q.add_argument('--actor', required=True); q.add_argument('--round')
    q = sub.add_parser('impact'); q.add_argument('input'); q.add_argument('--changed', nargs='+', required=True)
    for name in ('triage', 'manual'):
        q = sub.add_parser(name); q.add_argument('input')
    q = sub.add_parser('propose'); q.add_argument('issue'); q.add_argument('input')
    q = sub.add_parser('review'); q.add_argument('issue'); q.add_argument('stage'); q.add_argument('input')
    q = sub.add_parser('attach-patch'); q.add_argument('issue'); q.add_argument('path'); q.add_argument('--actor', required=True)
    q = sub.add_parser('close-issue'); q.add_argument('issue'); q.add_argument('--actor', required=True); q.add_argument('--reason', required=True)
    q = sub.add_parser('retire-issue'); q.add_argument('issue'); q.add_argument('--actor', required=True); q.add_argument('--reason', required=True); q.add_argument('--revision', required=True)
    a = p.parse_args(argv); f = Workflow(a.workspace)
    try:
        if a.command == 'init': result = f.init(a.feature, a.mode, a.goal, read_json(a.config) if a.config else None)
        elif a.command == 'resume': result = f.resume()
        elif a.command == 'finalize': result = f.finalize()
        elif a.command == 'ingest':
            result = f.ingest(a.kind, read_json(a.input))
            if a.finalize and result.get('changed'): result = {**result, 'finalized': f.finalize(), 'resume': f.resume()}
        elif a.command == 'reconcile': result = f.reconcile(read_json(a.input)['decisions'], a.actor)
        elif a.command == 'retire-question': result = f.retire_question(a.question, a.actor, a.reason, a.revision, a.superseded_by)
        elif a.command == 'reinstate-question': result = f.reinstate_question(a.question, a.actor, a.reason, a.revision)
        elif a.command == 'configure-selection': result = f.configure_selection(read_json(a.input), a.actor, a.reason, a.revision)
        elif a.command == 'approve': result = f.approve(a.kind, a.actor, a.evidence, a.revision)
        elif a.command == 'plan': result = f.plan(a.scope, a.budget_seconds)
        elif a.command == 'record-run': result = f.record_run(a.run_dir)
        elif a.command == 'retire-run': result = f.retire_run(a.run, a.actor, a.reason)
        elif a.command == 'close': result = f.close(a.actor, a.round)
        elif a.command == 'impact': result = lifecycle.impact(f, read_json(a.input), a.changed)
        elif a.command == 'triage': result = lifecycle.triage(f, read_json(a.input))
        elif a.command == 'manual': result = lifecycle.manual(f, read_json(a.input))
        elif a.command == 'propose': result = lifecycle.proposal(f, a.issue, read_json(a.input))
        elif a.command == 'review': result = lifecycle.review(f, a.issue, a.stage, read_json(a.input))
        elif a.command == 'attach-patch': result = lifecycle.attach_patch(f, a.issue, a.path, a.actor)
        elif a.command == 'retire-issue': result = lifecycle.retire_issue(f, a.issue, a.actor, a.reason, a.revision)
        else: result = lifecycle.close_issue(f, a.issue, a.actor, a.reason)
    except (ValueError, KeyError, OSError, TypeError, AttributeError) as e:
        p.exit(2, 'workflow: ' + type(e).__name__ + ': ' + str(e) + '\n' if not isinstance(e, ValueError) else 'workflow: ' + str(e) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
