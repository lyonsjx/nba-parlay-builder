"""Offline, immutable selected-ticket trial. Never imports a server or writes a source DB."""
import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path

import numpy as np
from betlog import instant
from joint_evaluation import score
from probability_audit import read
from probability_repair import ROOT, write
from probability_repair_data import digest
from selected_calibration import PROTOCOL, canonical, load_model, predict
from shadow_settlement import settle


def verified_snapshot(folder):
    folder = Path(folder).resolve(strict=True)
    receipt = json.loads((folder/'OFFHOST-VERIFIED.json').read_text())
    path = folder/'exact_shadow.sqlite3'
    expected = receipt['databases'][path.name]
    if receipt['status'] != 'VERIFIED' or expected['integrity'] != 'ok' or digest(path) != expected['sha256']:
        raise ValueError('unverified_snapshot')
    with read(path) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('corrupt_snapshot')
    return path, expected['sha256']


def durable(path, content):
    with path.open('x') as stream:
        json.dump(content, stream, indent=2, allow_nan=False)
        stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def fingerprint(cohort):
    return hashlib.sha256(json.dumps(cohort, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def source_row(payload, receipt, model, now):
    legs = payload['legs']; tip = min(instant(l['startsAt']) for l in legs)
    if (not payload['eligible'] or not receipt or not receipt['eligible']
            or not instant(payload['capturedAt']) <= instant(payload['predictedAt']) <= instant(receipt['committedAt']) < tip
            or instant(receipt['committedAt']) > now or now >= tip):
        raise ValueError('invalid_or_late_original_receipt')
    if instant(receipt['earliestTipoff']) != tip:
        raise ValueError('original_tipoff_mismatch')
    cohort = payload['cohort']
    if cohort.get('captureSource') != 'selected-game-lab-v1':
        raise ValueError('not_current_lab_selector')
    if payload['selection'] not in ('primary', 'alternative'):
        raise ValueError('unknown_selection')
    required = {'recommendations.py', 'selected_game_lab.py', 'selected_game_worker.py',
                'web/automatic-optimizer.mjs', 'web/lab-frontier.mjs', 'exact_shadow.py'}
    if (not required.issubset(cohort.get('sourceHashes', {}))
            or any(not (ROOT/name).resolve().is_relative_to(ROOT) or digest(ROOT/name) != h
                   for name, h in cohort['sourceHashes'].items())):
        raise ValueError('different_or_unknown_selector_sources')
    candidate = predict(model, legs)
    base = payload['baseline']
    raw = [l['recommendation']['estimatedHit']/100 for l in legs]
    if (base['modelId'] != 'season-blend-v1' or not math.isfinite(base['probability'])
            or len(raw) != len(base['probabilities']) or not all(math.isfinite(v) for v in base['probabilities'])
            or any(abs(a-b)>1e-10 for a,b in zip(raw, base['probabilities']))
            or abs(math.prod(raw)-base['probability'])>1e-10):
        raise ValueError('baseline_contract_product_mismatch')
    comparisons = {'production': base['probability']}
    challenger = payload['challenger']; missing = None
    if challenger.get('status') == 'available':
        rows = challenger['legs']
        if {r['legId'] for r in rows} != {l['id'] for l in legs} or len(rows) != len(legs):
            raise ValueError('challenger_contract_mismatch')
        if any(r.get('status') != 'available' or not 0 < r['probability'] < 1 for r in rows):
            raise ValueError('invalid_challenger_leg')
        if (not math.isfinite(challenger['probability'])
                or any(not r.get('provenance') or r.get('artifactSha256') != cohort['artifactSha256'] for r in rows)):
            raise ValueError('invalid_challenger_provenance')
        if any(instant(p['fetchedAt']) > instant(payload['predictedAt']) for r in rows for p in r.get('provenance', [])):
            raise ValueError('late_challenger_inputs')
        if abs(math.prod(r['probability'] for r in rows)-challenger['probability']) > 1e-10:
            raise ValueError('challenger_product_mismatch')
        comparisons['minutes'] = challenger['probability']
    else:
        missing = challenger.get('reason', 'outside_supported_history')
    fields = ('id','gameId','playerId','metric','threshold','startsAt')
    contracts = [{**{k: l[k] for k in fields}, 'recommendation': {'estimatedHit': l['recommendation']['estimatedHit']}}
                 for l in legs]
    return {'sourceId': payload['id'], 'date': payload['slate'], 'sourcePredictedAt': payload['predictedAt'],
            'originalReceipt': receipt, 'sourcePayloadSha256': fingerprint(payload),
            'selection': payload['selection'], 'cohort': cohort, 'cohortSha256': fingerprint(cohort),
            'book': payload['book'], 'legs': contracts, 'candidate': candidate, 'comparators': comparisons,
            'missingMinutes': missing,
            'roleChanged': any(l.get('recommendation', {}).get('roleChanged', False) for l in legs),
            'samePlayer': len({l['playerId'] for l in legs}) < len(legs)}


def capture(snapshot, experiment, output, slate):
    output = Path(output).resolve()
    if not output.is_relative_to(ROOT/'reports/probability-repair'):
        raise ValueError('research_output_required')
    model, freeze = load_model(experiment); policy = json.loads(PROTOCOL.read_text())
    path, source_hash = verified_snapshot(snapshot)
    now = datetime.now(timezone.utc)
    if not instant(freeze['at']) < now or not '2026-10-27' <= slate <= policy['holdoutThroughSlate']:
        raise ValueError('outside_frozen_holdout')
    rows, seen, excluded, population = [], set(), Counter(), set()
    with read(path) as db:
        # No settlement, final-box or outcome columns are read during capture.
        for record in db.execute('''SELECT f.payload,c.payload receipt FROM forecasts f
                LEFT JOIN pilot_commits c ON c.forecast_id=f.id WHERE f.slate=? ORDER BY f.predicted_at,f.id''', (slate,)):
            p = json.loads(record['payload'])
            if p.get('cohort', {}).get('captureSource') != 'selected-game-lab-v1':
                excluded['legacy_selector'] += 1; continue
            key = (p['selection'], canonical(p['legs']))
            population.add(key)
            if key in seen:
                excluded['duplicate_contract_set'] += 1; continue
            try:
                row = source_row(p, json.loads(record['receipt']) if record['receipt'] else None, model, now)
            except (ValueError, KeyError, TypeError, FileNotFoundError) as error:
                excluded[p['selection'] + ':' + str(error)] += 1; continue
            seen.add(key); rows.append(row)
    if not rows:
        raise ValueError('no_eligible_future_lab_tickets:' + json.dumps(dict(excluded)))
    output.mkdir(parents=True)
    universe = Counter(k[0] for k in population)
    content = {'version': model['version'], 'createdAt': now.isoformat(), 'model': model, 'freeze': freeze,
               'protocol': policy, 'captureCodeSha256': digest(Path(__file__)), 'snapshotSha256': source_hash,
               'slate': slate, 'rows': rows, 'universe': dict(universe), 'population': sorted(population), 'excluded': dict(excluded),
               'scope': 'One-shot local predictions on original selected contracts; no selection, runtime or wager changed.'}
    durable(output/'forecasts.json', content)
    committed = datetime.now(timezone.utc); tip = min(instant(l['startsAt']) for r in rows for l in r['legs'])
    durable(output/'receipt.json', {'committedAt': committed.isoformat(), 'forecastSha256': digest(output/'forecasts.json'),
                                   'earliestTipoff': tip.isoformat(), 'eligible': committed < tip})
    if datetime.now(timezone.utc) >= tip:
        durable(output/'LATE.json', {'reason': 'Receipt was not complete before every tipoff'})
        raise ValueError('late_capture_not_prospective')
    return {'captured': len(rows), 'bySelection': dict(Counter(r['selection'] for r in rows)),
            'uniqueGames': len({l['gameId'] for r in rows for l in r['legs']}),
            'missingMinutes': sum('minutes' not in r['comparators'] for r in rows),
            'universe': dict(universe), 'excluded': dict(excluded), 'committedAt': committed.isoformat(),
            'earliestTipoff': tip.isoformat(), 'promotionAllowed': False}


def validate_batch(batch):
    batch = Path(batch); c = json.loads((batch/'forecasts.json').read_text()); r = json.loads((batch/'receipt.json').read_text())
    if (batch/'LATE.json').exists() or not r['eligible'] or digest(batch/'forecasts.json') != r['forecastSha256']:
        raise ValueError('invalid_local_receipt')
    # Do not silently evaluate changed calibration/capture code or a rewritten protocol.
    if c['captureCodeSha256'] != digest(Path(__file__)) or c['model']['protocolSha256'] != digest(PROTOCOL):
        raise ValueError('changed_trial_source_or_protocol')
    from selected_calibration import __file__ as calibration_source
    if c['model']['sourceSha256'] != digest(Path(calibration_source)):
        raise ValueError('changed_calibration_source')
    artifact_bytes = (json.dumps(c['model'], indent=2, allow_nan=False)+'\n').encode()
    if hashlib.sha256(artifact_bytes).hexdigest() != c['freeze']['artifactSha256']:
        raise ValueError('changed_frozen_model')
    if c['protocol'] != json.loads(PROTOCOL.read_text()):
        raise ValueError('changed_embedded_protocol')
    created, committed = instant(c['createdAt']), instant(r['committedAt'])
    if not instant(c['freeze']['at']) < created <= committed:
        raise ValueError('invalid_local_chronology')
    for row in c['rows']:
        tip = min(instant(l['startsAt']) for l in row['legs'])
        if committed >= tip or instant(row['originalReceipt']['committedAt']) > created:
            raise ValueError('late_forecast')
        if predict(c['model'], row['legs']) != row['candidate']:
            raise ValueError('candidate_prediction_changed')
        if abs(math.prod(l['recommendation']['estimatedHit']/100 for l in row['legs'])-row['comparators']['production'])>1e-10:
            raise ValueError('comparator_prediction_changed')
    return c, r


def day_interval(rows, comparator, length, repetitions=2000):
    """Circular calendar-day blocks keep every ticket on a date together."""
    first = min(date.fromisoformat(r['date']) for r in rows)
    index = np.array([(date.fromisoformat(r['date'])-first).days for r in rows]); n = int(index.max())+1
    if len(set(index)) < 30 or n < 2*length:
        return None
    delta = np.array([(r['candidate']['probability']-r['y'])**2-(r['comparators'][comparator]-r['y'])**2 for r in rows])
    sums = np.bincount(index, weights=delta, minlength=n); counts = np.bincount(index, minlength=n)
    rng = np.random.default_rng(20261027); means = []
    for _ in range(repetitions):
        starts = rng.integers(n, size=math.ceil(n/length))
        chosen = ((starts[:, None]+np.arange(length))%n).ravel()[:n]
        weight = np.bincount(chosen, minlength=n); denominator = weight@counts
        if denominator:
            means.append(float(weight@sums/denominator))
    return np.quantile(means, [.025,.975]).tolist() if len(means) >= .99*repetitions else None


def comparison(rows, comparator):
    paired = [r for r in rows if comparator in r['comparators']]
    y = [r['y'] for r in paired]
    a = score([r['candidate']['probability'] for r in paired], y)
    b = score([r['comparators'][comparator] for r in paired], y)
    intervals = {str(n): day_interval(paired, comparator, n) if paired else None for n in (2,7)}
    return {'candidate': a, 'current': b, 'paired': len(paired),
            'brierDifference': a['brier']-b['brier'] if paired else None, 'calendarDayIntervals': intervals}


def gate(rows, coverage, now, protocol, pending=0):
    comparisons = {k: comparison(rows, k) for k in ('production','minutes')}
    minimum = protocol['minimumEvaluation']; reasons = []
    if now.date().isoformat() <= protocol['holdoutThroughSlate']:
        reasons.append('fixed_evaluation_period_not_complete')
    counts = {'uniqueTickets': len(rows), 'dates': len({r['date'] for r in rows}),
              'games': len({l['gameId'] for r in rows for l in r['legs']}),
              'wins': sum(r['y'] for r in rows), 'losses': sum(1-r['y'] for r in rows)}
    for key,value in counts.items():
        if value < minimum[key]: reasons.append('insufficient_'+key)
    if coverage < .8: reasons.append('modeled_coverage_below_80_percent')
    if pending: reasons.append('unresolved_outcomes')
    if len({r['cohortSha256'] for r in rows}) != 1: reasons.append('mixed_or_missing_selector_cohort')
    for name,c in comparisons.items():
        a,b = c['candidate'],c['current']
        if c['paired'] < minimum['pairedPerComparator']:
            reasons.append(name+':insufficient_paired_support'); continue
        if c['brierDifference'] > -.001 or any(v is None or v[1] >= 0 for v in c['calendarDayIntervals'].values()):
            reasons.append(name+':no_convincing_brier_gain')
        if a['logLoss'] > b['logLoss'] or a['ece'] > b['ece'] or abs(a['predicted']-a['observed']) > abs(b['predicted']-b['observed']):
            reasons.append(name+':calibration_or_log_loss_regression')
    # Automated scores alone can never certify unexamined subgroup effects.
    reasons.append('independent_subgroup_review_required')
    return {'status': 'UNVERIFIED', 'reasons': reasons, 'counts': counts,
            'comparisons': comparisons, 'promotionAllowed': False}


def evaluate(snapshot, batches, output):
    path, source_hash = verified_snapshot(snapshot)
    batches = [validate_batch(b) for b in batches]
    if len({c['freeze']['artifactSha256'] for c,r in batches}) != 1:
        raise ValueError('mixed_candidate_versions')
    with read(path) as db:
        boxes = {r['game_id']: json.loads(r['payload']) for r in db.execute('SELECT game_id,payload FROM final_games')}
    now = datetime.now(timezone.utc); rows = []; seen = set(); states = Counter(); population = set()
    # Earliest eligible local receipt wins; additional jobs/books never increase sample size.
    for c,receipt in sorted(batches, key=lambda v:v[1]['committedAt']):
        population.update((selection, tuple(tuple(leg) for leg in contracts)) for selection, contracts in c['population'])
        for row in c['rows']:
            key = (row['selection'], canonical(row['legs']))
            if key in seen: continue
            seen.add(key)
            result = settle(row['legs'], boxes, now); states[row['selection']+':'+result['status']] += 1
            if result['outcome'] in (0,1): rows.append({**row,'y': result['outcome']})
    primary = [r for r in rows if r['selection']=='primary']
    modeled = sum(k[0]=='primary' for k in seen)
    universe = sum(k[0]=='primary' for k in population)
    coverage = modeled/universe if universe else 0
    policy = batches[0][0]['protocol']
    result = {'snapshotSha256': source_hash, 'states': dict(states), 'modeledPrimaryCoverage': coverage,
              'gate': gate(primary, coverage, now, policy,
                           sum(states['primary:'+s] for s in ('pending','awaiting_data','review_required'))),
              'primary': {k:comparison(primary,k) for k in ('production','minutes')},
              'alternatives': {k:comparison([r for r in rows if r['selection']=='alternative'],k) for k in ('production','minutes')},
              'slices': {field:{str(v):comparison([r for r in primary if r[field]==v],'production')
                                for v in sorted({r[field] for r in primary})} for field in ('book','roleChanged','samePlayer')},
              'limitations': ['Conditional-on-appearance target; DNP is ungradable, not a loss.',
                'Final box scores are a single provider; no independent outcome-source check.',
                'Training pooled single/multi-game older selections; transfer to this selector is unproven.',
                'One-shot batches; this tool does not install or run a continuous collector.',
                'No bookmaker quote, profitability or wager claim.'], 'promotionAllowed': False}
    write(Path(output), result)
    return {'states': dict(states), 'gate': result['gate']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); commands=parser.add_subparsers(dest='command', required=True)
    c=commands.add_parser('capture'); c.add_argument('snapshot'); c.add_argument('experiment'); c.add_argument('output'); c.add_argument('--slate',required=True)
    e=commands.add_parser('evaluate'); e.add_argument('snapshot'); e.add_argument('output'); e.add_argument('batches',nargs='+')
    args=parser.parse_args()
    if args.command=='capture': result=capture(args.snapshot,args.experiment,args.output,args.slate)
    else: result=evaluate(args.snapshot,args.batches,args.output)
    print(json.dumps(result,indent=2,allow_nan=False))
