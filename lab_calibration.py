"""Isolated Lab calibration audit and registration; never writes source databases.

No import of the live server, no provider calls, and no alteration of an older
trial. Protected game dates are excluded before any outcome is requested.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from probability_audit import read, contract
from selected_trial import durable, fingerprint, verified_snapshot
from shadow_settlement import settle
from whole_slate_trial import selector_sources

ROOT = Path(__file__).resolve().parent
POLICY = ROOT / 'docs/lab-calibration-v1.json'
CORE = ('PTS', 'REB', 'AST', 'FG3M')
CAPTURE_SOURCES = ('selected-game-lab-v1', 'lab-calibration-defaults-v1')
REQUIRED_SOURCES = ('recommendations.py', 'selected_game_lab.py',
                    'selected_game_worker.py', 'web/automatic-optimizer.mjs',
                    'web/lab-frontier.mjs', 'exact_shadow.py')
EXACT_SOURCES = ('parlay_service.py', 'sgp_feedback.py', 'sgp_validation.py',
                 'web/sgp-contracts.mjs', 'web/sgp-compatibility.mjs',
                 'web/sgp-pricing.mjs', 'web/exact-optimizer.mjs',
                 'web/exact-candidates.mjs', 'web/interactive-evidence.mjs')


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def utc():
    return datetime.now(timezone.utc)


def timestamp(value):
    t = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if t.tzinfo is None:
        raise ValueError('timezone_required')
    return t


def game_date(leg):
    return timestamp(leg['startsAt']).astimezone(ZoneInfo('America/Toronto')).date().isoformat()


def sources():
    return {p: sha(ROOT / p) for p in sorted(set(selector_sources()) | set(REQUIRED_SOURCES) | set(EXACT_SOURCES))}


def implementation_sources():
    names = ('lab_calibration.py', 'lab_calibration_model.py', 'lab_calibration_trial.py',
             'whole_slate_trial.py', 'tools/whole_slate_snapshot.py', 'selected_trial.py',
             'minutes_stratified_trial.py', 'shadow_settlement.py', 'probability_audit.py',
             'selected_calibration.py', 'minutes_stratified.py', 'minutes_support.py',
             'joint_evaluation.py', 'betlog.py', 'shadow_forecasts.py',
             'probability_repair.py', 'probability_repair_data.py')
    return {name: sha(ROOT / name) for name in names}


def policy():
    p = json.loads(POLICY.read_text())
    if p['promotionAllowed'] is not False:
        raise ValueError('promotion_forbidden')
    dates = p['proposedDates']
    protected = p['protectedEvaluation']
    if not (p['historicalDevelopmentThrough'] < protected['from'] <= protected['through']
            < dates['legTraining'][0] <= dates['legTraining'][1]
            < dates['ticketTraining'][0] <= dates['ticketTraining'][1]
            < dates['holdout'][0] <= dates['holdout'][1]):
        raise ValueError('overlapping_or_invalid_date_partition')
    return p


def safe_output(path):
    p = Path(path).resolve()
    if not p.is_relative_to(ROOT / 'reports/probability-repair/lab-calibration-v1'):
        raise ValueError('separate_lab_research_output_required')
    return p


def eligibility(payload, receipt, rules, expected_sources, *, allow_holdout=False):
    """Metadata-only validation: callers must not load labels until this passes."""
    legs = payload['legs']
    if not legs:
        raise ValueError('empty_ticket')
    days = {game_date(l) for l in legs}
    reserved = rules['protectedEvaluation']
    if any(reserved['from'] <= d <= reserved['through'] for d in days):
        raise ValueError('protected_evaluation_game')
    if payload.get('slate') not in days or len(days) != 1:
        raise ValueError('slate_tipoff_date_mismatch')
    cohort = payload.get('cohort', {})
    if cohort.get('captureSource') not in CAPTURE_SOURCES:
        raise ValueError('different_selector_population')
    day = next(iter(days))
    proposed = rules['proposedDates']
    period = ('historical' if day <= rules['historicalDevelopmentThrough'] else
              'leg' if proposed['legTraining'][0] <= day <= proposed['legTraining'][1] else
              'ticket' if proposed['ticketTraining'][0] <= day <= proposed['ticketTraining'][1] else
              'holdout' if allow_holdout and proposed['holdout'][0] <= day <= proposed['holdout'][1] else None)
    if period is None:
        raise ValueError('outside_development_period')
    if period != 'historical' and not rules['datePlanConfirmed']:
        raise ValueError('development_dates_unconfirmed')
    if period != 'historical' and cohort['captureSource'] != 'lab-calibration-defaults-v1':
        raise ValueError('different_collection_population')
    if period != 'historical' and cohort.get('settingsSha256') != fingerprint(rules['settings']):
        raise ValueError('different_lab_selection_settings')
    captured = timestamp(payload['capturedAt'])
    predicted = timestamp(payload['predictedAt'])
    committed = timestamp(receipt['committedAt']) if receipt else None
    tip = min(timestamp(l['startsAt']) for l in legs)
    if (payload.get('eligible') is not True or not receipt or receipt.get('eligible') is not True
            or not captured <= predicted <= committed < tip
            or timestamp(receipt['earliestTipoff']) != tip):
        raise ValueError('invalid_or_late_receipt')
    hashes = cohort.get('sourceHashes', {})
    if not set(REQUIRED_SOURCES).issubset(hashes):
        raise ValueError('missing_selector_source_identity')
    if period != 'historical' and set(hashes) != set(expected_sources):
        raise ValueError('incomplete_selector_source_identity')
    if any(name not in expected_sources or expected_sources[name] != digest for name, digest in hashes.items()):
        raise ValueError('changed_selector_source')
    if payload.get('selection') not in ('primary', 'alternative'):
        raise ValueError('unknown_selection_role')
    keys = [contract(l) for l in legs]
    if not 2 <= len(legs) <= 8 or len(set(keys)) != len(keys):
        raise ValueError('invalid_size_or_duplicate_contract')
    if len({l['gameId'] for l in legs}) != 1:
        raise ValueError('not_same_game_lab_ticket')
    probabilities = []
    for leg in legs:
        r = leg['recommendation']
        p = r['estimatedHit'] / 100
        if (not re.fullmatch(r'\d{10}', str(leg['gameId']))
                or not re.fullmatch(r'\d+', str(leg['playerId']))
                or leg['metric'] not in CORE or type(leg['threshold']) is not int
                or not 0 < leg['threshold'] <= 200 or leg.get('identityStatus') != 'verified'
                or leg.get('gameStatus') != 1 or leg.get('book') != payload['book']
                or r.get('version') != 'season-blend-v1' or r.get('asOfDate') != day
                or r.get('status') != 'ready' or r.get('eligible') is not True
                or not math.isfinite(p) or not 0 < p < 1
                or leg.get('dataQuality', {}).get('modelBlocked')
                or leg.get('priceStale') or leg.get('offerUnavailable')):
            raise ValueError('invalid_identity_or_baseline')
        if not 0 <= (predicted - timestamp(leg['checkedAt'])).total_seconds() <= 900:
            raise ValueError('stale_or_future_price')
        if leg.get('updatedAt') and timestamp(leg['updatedAt']) > predicted:
            raise ValueError('future_input')
        probabilities.append(p)
    base = payload['baseline']
    if (base.get('modelId') != 'season-blend-v1'
            or len(base.get('probabilities', [])) != len(probabilities)
            or any(not math.isfinite(a) or abs(a-b) > 1e-10 for a, b in zip(base['probabilities'], probabilities))
            or not math.isfinite(base['probability'])
            or abs(base['probability'] - math.prod(probabilities)) > 1e-10):
        raise ValueError('baseline_product_mismatch')
    return period


def audit_records(records, labeler, rules, expected_sources):
    """Deduplicate before labeling. Excluded holdout outcomes are never read."""
    counts = Counter(); inventory = Counter(); seen = set(); admitted = []
    for payload, receipt in sorted(records, key=lambda pair: (pair[0].get('predictedAt', ''), pair[0].get('id', ''))):
        inventory[(payload.get('slate'), payload.get('cohort', {}).get('captureSource', 'older-exact'))] += 1
        try:
            period = eligibility(payload, receipt, rules, expected_sources)
            key = (payload['selection'], tuple(sorted(contract(l) for l in payload['legs'])))
            if key in seen:
                raise ValueError('duplicate_contract_set_across_books_or_snapshots')
            seen.add(key)
            outcome = labeler(payload)
            if outcome['outcome'] not in (0, 1):
                raise ValueError('ungradable_or_unfinished')
            admitted.append({'payload': payload, 'receipt': receipt, 'period': period, 'settlement': outcome})
        except (ValueError, TypeError, KeyError, OverflowError) as error:
            counts[str(error)] += 1
    return admitted, dict(counts), [{'slate': day, 'captureSource': src, 'rawRecords': n}
                                    for (day, src), n in sorted(inventory.items())]


def training_support(admitted, rules):
    unique = {}; joint = defaultdict(list)
    for row in admitted:
        p = row['payload']; actual = {l['id']: l for l in row['settlement']['legs']}
        if row['period'] == 'leg':
            for leg in p['legs']:
                unique.setdefault(contract(leg), {'date': game_date(leg), 'game': leg['gameId'],
                                                  'y': int(actual[leg['id']]['status'] == 'won')})
        elif row['period'] == 'ticket':
            joint[p['selection']].append({'date': game_date(p['legs'][0]), 'game': p['legs'][0]['gameId'],
                                          'y': row['settlement']['outcome']})
    def summarize(rows, name):
        return {name: len(rows), 'games': len({r['game'] for r in rows}),
                'dates': len({r['date'] for r in rows}), 'wins': sum(r['y'] for r in rows),
                'losses': sum(1-r['y'] for r in rows)}
    result = {'leg': summarize(list(unique.values()), 'contracts'),
              **{role: summarize(joint[role], 'tickets') for role in ('primary', 'alternative')}}
    failures = []
    for stage, values in result.items():
        minimum = rules['minimumTraining']['leg' if stage == 'leg' else 'ticketEachRole']
        failures.extend(f'{stage}.{k}: {values[k]} < {n}' for k, n in minimum.items() if values[k] < n)
    if not rules['datePlanConfirmed']:
        failures.insert(0, 'development_dates_unconfirmed')
    return {'counts': result, 'failures': failures, 'trainable': not failures}


def audit(snapshot, rules=None, expected_sources=None):
    rules = rules or policy(); expected_sources = expected_sources or sources()
    path, digest = verified_snapshot(snapshot)
    with read(path) as db:
        rows = db.execute('''SELECT f.id,f.slate,f.eligible,f.payload,c.payload AS receipt
                             FROM forecasts f LEFT JOIN pilot_commits c ON c.forecast_id=f.id
                             ORDER BY f.predicted_at,f.id''')
        records = []
        for row in rows:
            p = json.loads(row['payload'])
            if p['id'] != row['id'] or p['slate'] != row['slate'] or bool(p['eligible']) != bool(row['eligible']):
                raise ValueError('source_table_payload_mismatch')
            records.append((p, json.loads(row['receipt']) if row['receipt'] else None))
        loaded_labels = set()
        def labels(payload):
            boxes = {}
            for gid in {l['gameId'] for l in payload['legs']}:
                row = db.execute('SELECT payload FROM final_games WHERE game_id=?', (gid,)).fetchone()
                loaded_labels.add(gid)
                if row:
                    boxes[gid] = json.loads(row[0])
            return settle(payload['legs'], boxes, utc())
        admitted, exclusions, inventory = audit_records(records, labels, rules, expected_sources)
    support = training_support(admitted, rules)
    return {'at': utc().isoformat(), 'snapshotSha256': digest, 'rulesSha256': fingerprint(rules),
            'sourceHashes': expected_sources, 'rawRecords': len(records), 'inventory': inventory,
            'exclusions': exclusions, 'admittedRecords': len(admitted),
            'permittedHistoricalRecords': sum(r['period'] == 'historical' for r in admitted),
            'labelGameQueries': sorted(loaded_labels), 'trainingSupport': support,
            'status': 'READY_FOR_FIT' if support['trainable'] else 'AWAITING_QUALIFIED_TRAINING_DATA',
            'candidateFitted': False, 'promotionAllowed': False}


def register(snapshot, output, reference_trial):
    from whole_slate_trial import frozen
    output = safe_output(output)
    rules = policy(); source_hashes = sources(); result = audit(snapshot, rules, source_hashes)
    reference, _, _ = frozen(reference_trial)
    output.mkdir(parents=True, exist_ok=False)
    comparators = {}
    for name, key in [('minutes', 'minutes'), ('selected', 'selected')]:
        dest = output / 'comparators' / name; dest.mkdir(parents=True)
        for filename in ('artifact.json', 'freeze.json'):
            raw = (Path(reference[key]) / filename).read_bytes()
            with (dest / filename).open('xb') as stream:
                stream.write(raw)
            comparators[str((dest / filename).relative_to(output))] = sha(dest / filename)
    durable(output / 'training-audit.json', result)
    registration = {'registeredAt': utc().isoformat(), 'version': rules['version'], 'policy': rules,
                    'policySha256': sha(POLICY), 'implementationSources': implementation_sources(),
                    'selectorSources': source_hashes, 'auditSha256': sha(output / 'training-audit.json'),
                    'comparatorFiles': comparators,
                    'originalTrialFreezeSha256': sha(Path(reference_trial) / 'freeze.json'),
                    'snapshotSha256': result['snapshotSha256'], 'status': result['status'],
                    'candidateArtifact': None, 'productionActive': False, 'promotionAllowed': False}
    durable(output / 'registration.json', registration)
    return registration


def validate_registration(folder):
    folder = Path(folder)
    value = json.loads((folder / 'registration.json').read_text())
    if (value['policySha256'] != sha(POLICY) or value['policy'] != policy()
            or value['implementationSources'] != implementation_sources()
            or value['selectorSources'] != sources()
            or value['auditSha256'] != sha(folder / 'training-audit.json')
            or any(sha(folder / p) != h for p, h in value['comparatorFiles'].items())
            or value['productionActive'] is not False or value['promotionAllowed'] is not False):
        raise ValueError('changed_registered_experiment')
    return value


def check_training(folder, snapshot):
    registered = validate_registration(folder)
    result = audit(snapshot, registered['policy'], registered['selectorSources'])
    if not result['trainingSupport']['trainable']:
        raise ValueError('training_blocked: ' + '; '.join(result['trainingSupport']['failures']))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    a = commands.add_parser('audit'); a.add_argument('snapshot'); a.add_argument('output')
    a = commands.add_parser('register'); a.add_argument('snapshot'); a.add_argument('output'); a.add_argument('--reference-trial', required=True)
    a = commands.add_parser('check-training'); a.add_argument('experiment'); a.add_argument('snapshot')
    args = parser.parse_args()
    if args.command == 'audit':
        result = audit(args.snapshot); output = safe_output(args.output)
        output.parent.mkdir(parents=True, exist_ok=True); durable(output, result)
    elif args.command == 'register':
        result = register(args.snapshot, args.output, args.reference_trial)
    else:
        result = check_training(args.experiment, args.snapshot)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
