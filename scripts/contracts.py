"""Shared, deterministic artifact contracts. No network, process or environment access."""
import hashlib
import json
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 1
RETIRED_QUESTIONS = ('Withdrawn', 'Superseded')  # explicit decisions, never a client dropdown choice
RESOLVED_QUESTIONS = ('Answered', 'Closed', *RETIRED_QUESTIONS)
CASE_FIELDS = ('id', 'large', 'medium', 'small', 'pre', 'data', 'steps', 'expected',
               'trace', 'kind', 'type', 'assumption', 'obsolete')
SPEC_ID = re.compile(r'\bS-\d+-\d+\b')
DENIED_DIRS = {'.git', '.terraform', 'secrets', 'credentials', '.ssh', '.aws', '.gnupg', '.azure', '.kube'}
DENIED_NAMES = {'.npmrc', '.pypirc', '.netrc', '.git-credentials'}
DENIED_SUFFIXES = {'.pem', '.key', '.p12', '.pfx', '.crt', '.cer', '.tfvars', '.mobileprovision'}


def content_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def case_revision(case):
    normalized = {k: case.get(k, False if k in ('assumption', 'obsolete') else [] if k == 'expected' else '')
                  for k in CASE_FIELDS}
    if isinstance(normalized['expected'], str):
        normalized['expected'] = [x.removeprefix('- ').strip() for x in normalized['expected'].splitlines() if x.strip()]
    return content_hash(normalized)


def safe_path(path):
    """Reject secret paths before reading; check both supplied and resolved paths."""
    p = Path(path)
    for candidate in (p, p.resolve()):
        if any(x in DENIED_DIRS for x in candidate.parts) or '.config/gcloud' in candidate.as_posix():
            raise ValueError('Secret or repository metadata paths are not valid workflow inputs')
        if candidate.name == '.env' or candidate.name.startswith('.env.') or candidate.name in DENIED_NAMES or candidate.suffix in DENIED_SUFFIXES:
            raise ValueError('Secret files are not valid workflow inputs')
    return p


def read_json(path):
    return json.loads(safe_path(path).read_text(encoding='utf-8'))


def atomic_write_json(path, value):
    p = safe_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    fd, name = tempfile.mkstemp(prefix='.' + p.name + '.', suffix='.tmp', dir=p.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(encoded)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, p)
    finally:
        Path(name).unlink(missing_ok=True)


@contextmanager
def workspace_lock(root):
    p = safe_path(Path(root) / 'workflow.lock')
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as e:
        raise ValueError('Workspace is locked. Confirm no writer is active before removing workflow.lock.') from e
    try:
        with os.fdopen(fd, 'w') as f:
            f.write(str(os.getpid()))
        yield
    finally:
        p.unlink(missing_ok=True)


def validate_cases(data, require_expected=True, require_trace=False):
    if not isinstance(data, dict) or not isinstance(data.get('cases'), list):
        raise ValueError('cases must be an array')
    ids = set()
    for c in data['cases']:
        if not isinstance(c, dict) or not isinstance(c.get('id'), str) or not c['id'].strip():
            raise ValueError('Each case needs a nonempty id')
        if c['id'] in ids:
            raise ValueError('Duplicate case id: ' + c['id'])
        ids.add(c['id'])
        if not isinstance(c.get('obsolete', False), bool) or not isinstance(c.get('assumption', False), bool):
            raise ValueError('Case obsolete/assumption must be booleans')
        if c.get('obsolete'):
            continue
        expected = c.get('expected', [])
        if isinstance(expected, str) and not require_expected:
            expected = [x for x in expected.splitlines() if x.strip()]
        if require_expected and (not isinstance(expected, list) or not expected or
                                 any(not isinstance(x, str) or not x.strip() for x in expected)):
            raise ValueError('Active case needs nonempty atomic Expected lines: ' + c['id'])
        if require_expected and len(set(expected)) != len(expected):
            raise ValueError('Duplicate Expected lines: ' + c['id'])
        if not isinstance(c.get('trace', ''), str):
            raise ValueError('Case trace must be a string')
        if require_trace and not SPEC_ID.search(c.get('trace', '')):
            raise ValueError('Active case has no requirement trace: ' + c['id'])


def validate_spec(data):
    if not isinstance(data, dict) or not isinstance(data.get('items'), list) or not data['items']:
        raise ValueError('Spec must contain nonempty items')
    ids = set()
    for item in data['items']:
        if not isinstance(item, dict) or not SPEC_ID.fullmatch(item.get('id', '')):
            raise ValueError('Spec item needs a stable S-<sheet>-<number> id')
        if item['id'] in ids:
            raise ValueError('Duplicate spec item: ' + item['id'])
        ids.add(item['id'])


def validate_trace(cases, trace):
    validate_spec(trace)
    allowed = {i['id'] for i in trace['items']}
    for c in cases['cases']:
        if not c.get('obsolete'):
            refs = set(SPEC_ID.findall(c.get('trace', '')))
            if not refs or refs - allowed:
                raise ValueError('Missing/unknown spec reference for ' + c['id'])
