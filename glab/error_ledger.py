"""Human-gated, append-only cross-run error memory."""
import json
import re
from pathlib import Path
from .core import digest, now, read, write

REQUIRED = {'error_id', 'run_id', 'role', 'error_type', 'bad_output',
            'gold_correction', 'source_evidence', 'status', 'candidate_fix',
            'evaluation', 'promoted_version', 'scope'}
ROLES = {'main', 'retrieval', 'extractor', 'linker', 'checker', 'auditor', 'literature_scout'}
MAX_LINES = 1000


def ledger_path(config, config_path):
    value = config.get('error_ledger')
    if not value:
        return None
    if not isinstance(value, str):
        raise ValueError('error_ledger must be a path string')
    path = Path(value)
    return (path if path.is_absolute() else Path(config_path).resolve().parent / path).resolve()


def _validate(entry):
    if not isinstance(entry, dict) or set(entry) != REQUIRED:
        raise ValueError('Error entry fields do not match schema')
    if not isinstance(entry['error_id'], str) or not re.fullmatch(r'[A-Za-z0-9_-]{3,80}', entry['error_id']):
        raise ValueError('Invalid error_id')
    if entry['role'] not in ROLES or entry['status'] not in ('candidate', 'confirmed_by_human', 'rejected_by_human'):
        raise ValueError('Invalid role or status')
    for field in ('run_id', 'error_type', 'bad_output', 'gold_correction', 'source_evidence', 'candidate_fix'):
        if not isinstance(entry[field], str) or not entry[field].strip() or len(entry[field]) > 2000:
            raise ValueError('Invalid ' + field)
    for field in ('evaluation', 'promoted_version'):
        if entry[field] is not None and (not isinstance(entry[field], str) or len(entry[field]) > 200):
            raise ValueError('Invalid ' + field)
    scope = entry['scope']
    if not isinstance(scope, dict) or set(scope) != {'regions', 'lakes', 'source_types', 'terms'}:
        raise ValueError('Invalid scope')
    for values in scope.values():
        if not isinstance(values, list) or len(values) > 12 or any(not isinstance(v, str) or not v.strip() or len(v) > 100 for v in values):
            raise ValueError('Invalid scope values')
    if not any(scope.values()):
        raise ValueError('Error needs a retrieval scope')
    return entry


def load_ledger(path):
    path = Path(path)
    if not path.exists():
        return []
    if path.stat().st_size > 2_000_000:
        raise ValueError('Error ledger too large')
    entries = []
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.strip():
            entries.append(_validate(json.loads(line)))
        if len(entries) > MAX_LINES:
            raise ValueError('Error ledger exceeds entry limit')
    seen = {}
    for entry in entries:
        key = entry['error_id']
        if key in seen:
            if seen[key]['status'] != 'candidate' or entry['status'] not in ('confirmed_by_human', 'rejected_by_human'):
                raise ValueError('Invalid duplicate error_id transition')
            if any(entry[k] != seen[key][k] for k in REQUIRED - {'status', 'gold_correction', 'source_evidence', 'evaluation', 'promoted_version'}):
                raise ValueError('Confirmed error differs from candidate')
        seen[key] = entry
    # Same role, source and error type cannot carry conflicting corrections.
    keys = {}
    for entry in seen.values():
        key = (entry['role'], entry['error_type'].casefold(), entry['source_evidence'].casefold())
        if key in keys and keys[key] != entry['gold_correction']:
            raise ValueError('Conflicting corrections for same evidence')
        keys[key] = entry['gold_correction']
    return list(seen.values())


def _append(path, entry):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + '\n')


def add_candidate(path, entry):
    entry = dict(entry, status='candidate', evaluation=None, promoted_version=None)
    _validate(entry)
    existing = load_ledger(path)
    if any(old['error_id'] == entry['error_id'] for old in existing):
        raise ValueError('Duplicate error_id')
    for old in existing:
        if (old['role'], old['error_type'].casefold(), old['source_evidence'].casefold()) == (entry['role'], entry['error_type'].casefold(), entry['source_evidence'].casefold()):
            if old['gold_correction'] != entry['gold_correction']:
                raise ValueError('Conflicting corrections for same evidence')
            raise ValueError('Duplicate error evidence')
    _append(path, entry)
    return entry


def confirm(path, error_id, reviewer, note, correction=None, source_evidence=None):
    if not reviewer.strip() or not note.strip():
        raise ValueError('Human reviewer and correction note required')
    entry = next((e for e in load_ledger(path) if e['error_id'] == error_id), None)
    if entry is None or entry['status'] != 'candidate':
        raise ValueError('Expected candidate error_id')
    confirmed = dict(entry, status='confirmed_by_human',
                     gold_correction=correction or entry['gold_correction'],
                     source_evidence=source_evidence or entry['source_evidence'])
    if confirmed['gold_correction'].startswith('UNVERIFIED:') or confirmed['source_evidence'].startswith('UNVERIFIED:'):
        raise ValueError('Human correction and original source evidence required')
    _validate(confirmed)
    _append(path, confirmed)
    audit = Path(str(path) + '.reviews.jsonl')
    _append(audit, {'error_id': error_id, 'reviewer': reviewer, 'note': note, 'time': now(), 'entry_hash': digest(confirmed)})
    return confirmed


def reject(path, error_id, reviewer, note):
    if not reviewer.strip() or not note.strip():
        raise ValueError('Human reviewer and rejection reason required')
    entry = next((e for e in load_ledger(path) if e['error_id'] == error_id), None)
    if entry is None or entry['status'] != 'candidate':
        raise ValueError('Expected candidate error_id')
    rejected = dict(entry, status='rejected_by_human')
    _append(path, rejected)
    audit = Path(str(path) + '.reviews.jsonl')
    _append(audit, {'error_id': error_id, 'reviewer': reviewer, 'note': note,
                    'time': now(), 'entry_hash': digest(rejected)})
    return rejected


def run_candidates(run_id, manifest, states, errors, rejections, audit, coverage_audits=None):
    """Record model/program findings as unverified candidates, never as gold."""
    findings = []
    for index, issue in enumerate(errors):
        findings.append(('main', 'runtime_error', issue, f'errors.json#{index}', None))
    for index, issue in enumerate(rejections):
        findings.append(('main', 'rejected_action', issue, f'main_rejections.json#{index}', None))
    for index, issue in enumerate(audit):
        if issue.get('disagrees') or issue.get('error'):
            findings.append(('extractor', 'audit_disagreement', issue, f'audit.json#{index}', issue.get('source_id')))
    for index, report in enumerate(coverage_audits or []):
        if report.get('gaps'):
            findings.append(('retrieval', 'coverage_gap', {'gaps':report['gaps']},
                             f'autonomy.json/coverage_audits#{index}', None))
    for sid, state in states.items():
        check = state.get('check') or {}
        if check.get('verdict') in ('rework', 'human'):
            findings.append(('extractor', 'checker_issue', check, f'state.json#{sid}/check', sid))
    output = []
    for role, kind, issue, location, sid in findings[:100]:
        spec = states.get(sid, {}).get('spec', {}) if sid else {}
        scope = {'regions':[str(r) for r in manifest.get('regions', [])[:12]],
                 'lakes':[], 'source_types':[], 'terms':[]}
        if spec.get('source_type'):
            scope['source_types'] = [str(spec['source_type'])[:100]]
        if sid:
            scope['lakes'] = sorted({str(r.get('lake'))[:100] for r in states[sid].get('records', [])
                                     if isinstance(r, dict) and r.get('lake')})[:12]
        if not any(scope.values()):
            scope['terms'] = ['general']
        payload = json.dumps(issue, ensure_ascii=False, sort_keys=True)
        identity = digest({'run':run_id,'location':location,'issue':issue})[:16]
        output.append({'error_id':'auto_'+identity,'run_id':run_id,'role':role,
                       'error_type':kind,'bad_output':payload[:2000] or 'unspecified',
                       'gold_correction':'UNVERIFIED: human correction required',
                       'source_evidence':'UNVERIFIED: '+run_id+'/'+location,
                       'status':'candidate','candidate_fix':'Human review of '+location,
                       'evaluation':None,'promoted_version':None,'scope':scope})
    return output


def import_run(path, run_dir):
    candidates = read(Path(run_dir) / 'error_candidates.json')
    if not isinstance(candidates, list):
        raise ValueError('Invalid run candidate file')
    added = []
    for entry in candidates:
        if any(old['error_id'] == entry['error_id'] for old in load_ledger(path)):
            continue
        added.append(add_candidate(path, entry)['error_id'])
    return added


def select(entries, manifest, max_entries=5, max_chars=2200):
    text = json.dumps(manifest, ensure_ascii=False).casefold()
    regions = {str(v).casefold() for v in manifest.get('regions', [])}
    ranked = []
    for entry in entries:
        if entry['status'] != 'confirmed_by_human':
            continue
        scope = entry['scope']
        terms = scope['terms'] + scope['lakes'] + scope['source_types']
        hits = sum(1 for term in terms if term.casefold() in text)
        hits += 2 * sum(1 for region in scope['regions'] if region.casefold() in regions)
        if hits:
            ranked.append((-hits, entry['error_id'], entry))
    selected = []
    used = 0
    for _, _, entry in sorted(ranked):
        compact = {k: entry[k] for k in ('error_id', 'role', 'error_type', 'gold_correction', 'source_evidence', 'candidate_fix')}
        size = len(json.dumps(compact, ensure_ascii=False))
        if len(selected) >= max_entries or used + size > max_chars:
            continue
        selected.append(compact)
        used += size
    return selected
