"""Evaluate proposed prompt changes against independent event labels before promotion.

Gold labels are never passed to the model. A fixture replay can exercise the
pipeline, but cannot authorize a production promotion.
"""
from collections import Counter
from pathlib import Path
import shutil

from .core import digest, now, read, run, write
from .error_ledger import ledger_path, load_ledger

ALLOWED_ROLES = {'literature_scout', 'main', 'retrieval', 'extractor',
                 'linker', 'checker', 'auditor'}
IDENTITY_FIELDS = ('source_id', 'lake', 'country', 'date')


def candidate_config(proposal, baseline):
    if proposal.get('status') != 'proposed_not_evaluated' or proposal.get('active_version_changed') is not False:
        raise ValueError('Expected an unevaluated, inactive proposal')
    changes = proposal.get('changes')
    if not isinstance(changes, list) or not 1 <= len(changes) <= 2:
        raise ValueError('Proposal needs one or two changes')
    if not isinstance(baseline.get('role_prompt_additions', {}), dict):
        raise ValueError('Invalid baseline prompt additions')
    additions = dict(baseline.get('role_prompt_additions') or {})
    for change in changes:
        if not isinstance(change, dict) or change.get('role') not in ALLOWED_ROLES:
            raise ValueError('Invalid proposed role')
        role, instruction = change['role'], change.get('instruction_addition')
        if not isinstance(instruction, str) or not instruction.strip() or len(instruction) > 2000:
            raise ValueError('Invalid proposed instruction')
        if any(not isinstance(change.get(field), str) or not change[field].strip()
               for field in ('expected_benefit', 'risk')):
            raise ValueError('Incomplete proposal')
        additions[role] = (additions.get(role, '') + '\n' + instruction.strip()).strip()
        if len(additions[role]) > 2000:
            raise ValueError('Combined prompt addition exceeds limit')
    result = dict(baseline)
    result['role_prompt_additions'] = additions
    return result


def _date(record):
    dates = record.get('dates') or []
    if not isinstance(dates, list):
        return ''
    values = [d.get('value', '') for d in dates if isinstance(d, dict)
              and d.get('role') == 'occurrence' and isinstance(d.get('value'), str)]
    return min(values) if values else ''


def _norm(value):
    return ' '.join(str(value or '').casefold().split())


def _key(item):
    return (_norm(item.get('source_id')), _norm(item.get('lake')),
            _norm(item.get('country')), _norm(item.get('date')))


def _f1(tp, fp, fn):
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {'precision': round(precision, 6), 'recall': round(recall, 6),
            'f1': round(2 * precision * recall / (precision + recall), 6)
            if precision + recall else 0.0, 'tp': tp, 'fp': fp, 'fn': fn}


def score(run_dir, gold):
    """Exact source/lake/country/occurrence-date matching; pairwise merge F1."""
    annotations = gold.get('annotations')
    if not isinstance(annotations, list) or not annotations:
        raise ValueError('Gold needs nonempty independent annotations')
    assessed_sources = gold.get('source_ids')
    if not isinstance(assessed_sources, list) or not assessed_sources or len(set(assessed_sources)) != len(assessed_sources):
        raise ValueError('Gold needs distinct source_ids covering all assessed sources')
    gold_by_key = {}
    for entry in annotations:
        if not isinstance(entry, dict) or any(not isinstance(entry.get(k), str) for k in IDENTITY_FIELDS):
            raise ValueError('Gold annotation needs source_id, lake, country and date strings')
        if not isinstance(entry.get('event_id'), str) or not entry['event_id'].strip():
            raise ValueError('Gold annotation needs a human event_id')
        key = _key(entry)
        if entry['source_id'] not in assessed_sources:
            raise ValueError('Gold annotation source is not assessed')
        if key in gold_by_key:
            raise ValueError('Duplicate gold annotation identity')
        gold_by_key[key] = entry['event_id']
    candidates = read(Path(run_dir) / 'candidates.json')
    groups_path = Path(run_dir) / 'groups.json'
    groups = read(groups_path) if groups_path.exists() else []
    predicted = []
    id_to_key = {}
    for candidate in candidates:
        record = candidate.get('record') or {}
        if record.get('kind') != 'bloom_event':
            continue
        item = {'source_id': candidate.get('source_id', ''), 'lake': record.get('lake', ''),
                'country': record.get('country') or '', 'date': _date(record)}
        key = _key(item)
        predicted.append(key)
        id_to_key[candidate.get('id')] = key
    predicted_count = Counter(predicted)
    gold_count = Counter(gold_by_key.keys())
    tp = sum((predicted_count & gold_count).values())
    extraction = _f1(tp, sum(predicted_count.values()) - tp, len(gold_by_key) - tp)
    extraction['match_definition'] = 'exact source_id + lake + country + earliest occurrence date'

    gold_pairs = set()
    keys = list(gold_by_key)
    for i, left in enumerate(keys):
        for right in keys[i + 1:]:
            if gold_by_key[left] == gold_by_key[right]:
                gold_pairs.add(frozenset((left, right)))
    predicted_pairs = set()
    for group in groups:
        if not group.get('checker_approved'):
            continue
        member_keys = [id_to_key[member] for member in group.get('record_ids', []) if member in id_to_key]
        for i, left in enumerate(member_keys):
            for right in member_keys[i + 1:]:
                if left != right:
                    predicted_pairs.add(frozenset((left, right)))
    link_tp = len(predicted_pairs & gold_pairs)
    linking = _f1(link_tp, len(predicted_pairs) - link_tp, len(gold_pairs) - link_tp)
    linking['match_definition'] = 'checker-approved same-event pairs among source records'
    return {'extraction': extraction, 'linking': linking,
            'gold_annotations': len(annotations), 'gold_same_event_pairs': len(gold_pairs)}


def evaluate(proposal_path, baseline_config_path, dev_manifest, dev_gold,
             holdout_manifest, holdout_gold, out, mode='multi_agent'):
    """Run paired comparisons with the same model, budget and input for each split."""
    target = Path(out)
    if target.exists() and any(target.iterdir()):
        raise ValueError('Use a fresh evaluation directory')
    proposal = read(proposal_path)
    baseline = read(baseline_config_path)
    active_ledger = ledger_path(baseline, baseline_config_path)
    ledger_entries = load_ledger(active_ledger) if active_ledger else None
    if active_ledger:
        baseline['error_ledger'] = str(active_ledger)
    candidate = candidate_config(proposal, baseline)
    for path in (dev_gold, holdout_gold):
        labels = read(path)
        if labels.get('created_by') != 'human' or labels.get('independent') is not True:
            raise ValueError('Gold must declare independent human annotation')
    for manifest_path, gold_path in ((dev_manifest, dev_gold), (holdout_manifest, holdout_gold)):
        manifest_sources = {item['id'] for item in read(manifest_path).get('sources', [])}
        if not manifest_sources or manifest_sources != set(read(gold_path).get('source_ids', [])):
            raise ValueError('Gold source_ids must cover every fixed manifest source')
    if digest(read(dev_manifest)) == digest(read(holdout_manifest)):
        raise ValueError('Development and held-out manifests must be different')
    if {a['source_id'] for a in read(dev_gold)['annotations']} & {a['source_id'] for a in read(holdout_gold)['annotations']}:
        raise ValueError('Development and held-out source IDs must be disjoint')
    target.mkdir(parents=True, exist_ok=True)
    write(target / 'dev.gold.json', read(dev_gold))
    write(target / 'holdout.gold.json', read(holdout_gold))
    write(target / 'baseline.config.json', baseline)
    write(target / 'candidate.config.json', candidate)
    if active_ledger:
        write(target / 'error_ledger.snapshot.json', ledger_entries)
    # Replay fixtures resolve relative to config location, so copy them nearby.
    if baseline.get('provider') == 'replay':
        fixture = (Path(baseline_config_path).resolve().parent / baseline['fixture']).resolve()
        shutil.copy2(fixture, target / 'evaluation.fixture.json')
        for config_name in ('baseline.config.json', 'candidate.config.json'):
            config = read(target / config_name)
            config['fixture'] = 'evaluation.fixture.json'
            write(target / config_name, config)
    scores = {}
    runs = {}
    for split, manifest_path, gold_path in (
        ('dev', dev_manifest, dev_gold), ('holdout', holdout_manifest, holdout_gold)):
        scores[split] = {}
        runs[split] = {}
        for variant in ('baseline', 'candidate'):
            run_dir = target / f'{split}-{variant}'
            config_path = target / f'{variant}.config.json'
            result = run(manifest_path, config_path, run_dir, mode)
            if active_ledger and digest(load_ledger(active_ledger)) != digest(ledger_entries):
                raise ValueError('Error ledger changed during paired evaluation')
            scores[split][variant] = score(run_dir, read(gold_path))
            runs[split][variant] = {'complete': result.get('complete') is True,
                                    'calls': result.get('calls'),
                                    'actual_reported_tokens': result.get('actual_reported_tokens'),
                                    'execution': result.get('execution')}
    d0, d1 = scores['dev']['baseline'], scores['dev']['candidate']
    h0, h1 = scores['holdout']['baseline'], scores['holdout']['candidate']
    complete = all(item['complete'] for split in runs.values() for item in split.values())
    live = all(item['execution'] != 'fixture_replay' for split in runs.values() for item in split.values())
    improved_dev = d1['extraction']['f1'] > d0['extraction']['f1']
    safe_holdout = h1['extraction']['f1'] >= h0['extraction']['f1'] and h1['linking']['f1'] >= h0['linking']['f1']
    role_covered = all(change['role'] in {'extractor', 'checker', 'auditor', 'linker'}
                       for change in proposal['changes'])
    linker_covered = (not any(change['role'] == 'linker' for change in proposal['changes'])
                      or (d0['gold_same_event_pairs'] > 0 and h0['gold_same_event_pairs'] > 0))
    gate_passed = complete and live and improved_dev and safe_holdout and role_covered and linker_covered
    report = {'status': 'eligible_for_human_review' if gate_passed else 'rejected_by_gate',
              'gate_passed': gate_passed, 'complete': complete, 'live_model': live,
              'criteria': {'dev_extraction_f1_strict_improvement': improved_dev,
                           'holdout_extraction_and_linking_no_regression': safe_holdout,
                           'changed_roles_covered_by_fixed_source_gold': role_covered,
                           'linker_has_positive_pairs_in_both_splits': linker_covered},
              'scores': scores, 'runs': runs,
              'proposal_hash': digest(proposal),
              'baseline_config_hash': digest(read(target / 'baseline.config.json')),
              'candidate_config_hash': digest(read(target / 'candidate.config.json')),
              'dev_manifest_hash': digest(read(dev_manifest)),
              'holdout_manifest_hash': digest(read(holdout_manifest)),
              'dev_gold_hash': digest(read(dev_gold)), 'holdout_gold_hash': digest(read(holdout_gold)),
              'error_ledger_hash': digest(ledger_entries) if active_ledger else None,
              'time': now(), 'metric_limitations': 'Exact event-identity fields and pairwise merges only; manually inspect evidence support, source coverage and costs before promotion.'}
    write(target / 'evaluation.json', report)
    return report


def promote(evaluation_dir, registry_dir, reviewer, note):
    """Manually approve a successful live gate, with immutable snapshot and rollback pointer."""
    if not reviewer or not reviewer.strip() or not note or not note.strip():
        raise ValueError('Reviewer and decision note are required')
    evaluation_dir, registry_dir = Path(evaluation_dir), Path(registry_dir)
    report = read(evaluation_dir / 'evaluation.json')
    if not report.get('gate_passed') or not report.get('live_model'):
        raise ValueError('Evaluation did not pass a live held-out gate')
    candidate = read(evaluation_dir / 'candidate.config.json')
    baseline = read(evaluation_dir / 'baseline.config.json')
    if digest(candidate) != report['candidate_config_hash'] or digest(baseline) != report['baseline_config_hash']:
        raise ValueError('Evaluated configuration changed')
    if report.get('error_ledger_hash') is not None:
        ledger = ledger_path(candidate, evaluation_dir / 'candidate.config.json')
        if (not ledger or digest(load_ledger(ledger)) != report['error_ledger_hash']
                or digest(read(evaluation_dir / 'error_ledger.snapshot.json')) != report['error_ledger_hash']):
            raise ValueError('Evaluated error ledger changed')
    for split in ('dev', 'holdout'):
        gold = read(evaluation_dir / f'{split}.gold.json')
        if digest(gold) != report[f'{split}_gold_hash']:
            raise ValueError('Gold snapshot changed')
        for variant in ('baseline', 'candidate'):
            if score(evaluation_dir / f'{split}-{variant}', gold) != report['scores'][split][variant]:
                raise ValueError('Evaluated run output changed')
    registry_dir.mkdir(parents=True, exist_ok=True)
    active_path = registry_dir / 'active.json'
    previous = read(active_path) if active_path.exists() else None
    if previous and previous.get('config_hash') != digest(baseline):
        raise ValueError('Active version differs from evaluated baseline; reevaluate')
    if previous is None:
        baseline_id = digest(baseline)[:16]
        baseline_path = registry_dir / 'versions' / f'{baseline_id}.json'
        if not baseline_path.exists():
            write(baseline_path, baseline)
        previous = {'version_id': baseline_id, 'config_hash': digest(baseline),
                    'config_path': str(baseline_path.resolve()), 'previous': None,
                    'time': now(), 'origin': 'evaluated_baseline'}
    version_id = digest({'candidate': candidate, 'evaluation': report})[:16]
    version_path = registry_dir / 'versions' / f'{version_id}.json'
    if version_path.exists():
        raise ValueError('Version already exists')
    write(version_path, candidate)
    active = {'version_id': version_id, 'config_hash': digest(candidate),
              'config_path': str(version_path.resolve()), 'previous': previous,
              'evaluation_path': str((evaluation_dir / 'evaluation.json').resolve()),
              'reviewer': reviewer, 'note': note, 'time': now()}
    write(active_path, active)
    return active


def rollback(registry_dir, reviewer, note):
    if not reviewer or not reviewer.strip() or not note or not note.strip():
        raise ValueError('Reviewer and decision note are required')
    active_path = Path(registry_dir) / 'active.json'
    active = read(active_path)
    previous = active.get('previous')
    if not previous:
        raise ValueError('No previous version')
    if digest(read(previous['config_path'])) != previous['config_hash']:
        raise ValueError('Previous version snapshot changed')
    restored = dict(previous)
    restored['rollback_from'] = active['version_id']
    restored['rollback_reviewer'] = reviewer
    restored['rollback_note'] = note
    restored['rollback_time'] = now()
    write(active_path, restored)
    return restored
