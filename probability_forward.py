"""One-shot offline forecast receipts from verified backups; no scheduler or activation."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import numpy as np

from betlog import instant
from joint_evaluation import score
from probability_audit import read, contract
from probability_repair import ROOT, write
from probability_repair_data import archives, features, digest, METRICS, TARGETS
from probability_repair_models import predict
from shadow_settlement import settle


def verified_snapshot(folder):
    folder = Path(folder).resolve(strict=True)
    receipt = json.loads((folder / 'OFFHOST-VERIFIED.json').read_text())
    if receipt.get('status') != 'VERIFIED':
        raise ValueError('backup_not_verified')
    path = folder / 'shadow_forecasts.sqlite3'
    hasher = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            hasher.update(block)
    if hasher.hexdigest() != receipt['databases'][path.name]['sha256']:
        raise ValueError('backup_hash_mismatch')
    return path, hasher.hexdigest()


def reconstruct(leg, reference, prior, now):
    if instant(leg['startsAt']) <= now:
        raise ValueError('game_already_started')
    rec = leg['recommendation']
    if rec.get('currentSeason') != '2026-27' or rec.get('priorSeason') != '2025-26':
        raise ValueError('unsupported_season')
    if not reference.get('available') or reference.get('asOfDate') != rec['asOfDate']:
        raise ValueError('missing_pregame_reference')
    current = [g for g in reference.get('earlier', []) if g['date'] >= '2026-07-01']
    if len(current) != rec['current']['n'] or len(prior) != rec['prior']['n']:
        raise ValueError('incomplete_history_reconstruction')
    for label, history in (('current', current), ('prior', prior)):
        if sum(g[leg['metric']] >= leg['threshold'] for g in history) != rec[label]['hits']:
            raise ValueError('historical_hit_count_mismatch')
    probabilities, context, meta = features(current, prior, rec['asOfDate'], leg['team'], leg['metric'], [leg['threshold']])
    if abs(probabilities[0, 0] - rec['estimatedHit'] / 100) > 1e-10:
        raise ValueError('baseline_reconstruction_mismatch')
    return {'probabilities': probabilities, 'X': context[None, :]}, meta


def capture(snapshot, experiment, output, slate):
    output, experiment = Path(output).resolve(), Path(experiment).resolve(strict=True)
    if not output.is_relative_to(ROOT / 'reports/probability-repair'):
        raise ValueError('research_output_required')
    path, source_hash = verified_snapshot(snapshot)
    plan = json.loads((experiment / 'plan.json').read_text())
    freeze = json.loads((experiment / 'freeze.json').read_text())
    for name, expected in plan['sourceHashes'].items():
        if digest(ROOT / name) != expected:
            raise ValueError('experiment_source_changed')
    models = {}
    for metric, expected in freeze['artifacts'].items():
        artifact = experiment / f'artifact-{metric}.json'
        if digest(artifact) != expected:
            raise ValueError('candidate_changed_after_freeze')
        models[metric] = json.loads(artifact.read_text())['model']
    logs, _ = archives(ROOT)
    prior = logs['2025-26']
    now, rows, excluded, seen = datetime.now(timezone.utc), [], Counter(), set()
    if instant(freeze['at']) >= now:
        raise ValueError('invalid_artifact_freeze_time')
    output.mkdir(parents=True)  # A new directory for each receipt, never overwrite.
    with read(path) as db:
        cursor = db.execute('''SELECT payload,predicted_at,id FROM forecasts
            WHERE is_primary=1 AND eligible=1 AND slate=? ORDER BY predicted_at,id''', (slate,))
        for record in cursor:
            payload = json.loads(record['payload'])
            if instant(payload['predictedAt']) > now:
                raise ValueError('future_source_timestamp')
            for leg in payload['legs']:
                key = contract(leg)
                if key in seen:
                    continue
                seen.add(key)
                if leg['metric'] not in METRICS:
                    excluded['unsupported_stat'] += 1
                    continue
                if leg['threshold'] not in TARGETS[leg['metric']]:
                    excluded['unsupported_threshold'] += 1
                    continue
                try:
                    data, meta = reconstruct(leg, payload.get('featureReferences', {}).get(leg['key'], {}),
                                             prior.get(str(leg['playerId']), []), now)
                except ValueError as error:
                    excluded[str(error)] += 1
                    continue
                if instant(payload['predictedAt']) >= instant(leg['startsAt']):
                    raise ValueError('source_prediction_after_tipoff')
                rows.append({'leg': {k: leg[k] for k in ('id','gameId','playerId','metric','threshold','startsAt')},
                             'baseline': float(data['probabilities'][0, 0]),
                             'candidate': float(predict(models[leg['metric']], data)[0]),
                             'features': {k: v.tolist() for k, v in data.items()}, 'featureThrough': meta['through'],
                             'sourceForecastId': record['id'], 'sourcePredictedAt': payload['predictedAt'],
                             'artifactSha256': freeze['artifacts'][leg['metric']]})
    if not rows:
        raise ValueError('no_future_supported_contracts')
    # Define scoring now, without loading settlement/outcome columns.
    content = {'schema': 'probability-forward-one-shot-v1', 'createdAt': now.isoformat(), 'slate': slate,
               'sourceSnapshotSha256': source_hash, 'experiment': str(experiment), 'freeze': freeze,
               'codeSha256': digest(Path(__file__)), 'rows': rows, 'excluded': dict(excluded),
               'evaluationPolicy': 'All captured unique NBA contracts equally weighted; paired Brier/log loss and calibration. DNP ungradable, not a miss. Separate stat breakdowns. This small selection-biased batch cannot authorize promotion.',
               'scope': 'One-shot offline research forecasts only. No production model, shadow cohort, ticket or scheduler changed.',
               'productionActive': False, 'shadowActive': False}
    write(output / 'forecasts.json', content)
    committed = datetime.now(timezone.utc)
    earliest = min(instant(r['leg']['startsAt']) for r in rows)
    write(output / 'receipt.json', {'committedAt': committed.isoformat(), 'forecastSha256': digest(output / 'forecasts.json'),
                                  'earliestTipoff': earliest.isoformat(), 'committedBeforeEveryTipoff': committed < earliest})
    if committed >= earliest:
        raise ValueError('late_receipt_not_prospective')
    return {'rows': len(rows), 'games': len({r['leg']['gameId'] for r in rows}), 'excluded': dict(excluded),
            'receipt': str(output / 'receipt.json'), 'earliestTipoff': earliest.isoformat(), 'committedAt': committed.isoformat()}


def evaluate(snapshot, batch, output):
    path, source_hash = verified_snapshot(snapshot)
    batch = Path(batch)
    receipt = json.loads((batch / 'receipt.json').read_text())
    forecasts = json.loads((batch / 'forecasts.json').read_text())
    if digest(batch / 'forecasts.json') != receipt['forecastSha256'] or not receipt['committedBeforeEveryTipoff']:
        raise ValueError('invalid_forecast_receipt')
    if any(instant(receipt['committedAt']) >= instant(r['leg']['startsAt']) for r in forecasts['rows']):
        raise ValueError('late_receipt')
    with read(path) as db:
        boxes = {r['game_id']: json.loads(r['payload']) for r in db.execute('SELECT game_id,payload FROM final_games')}
    scored, states = [], Counter()
    for row in forecasts['rows']:
        graded = settle([row['leg']], boxes)
        states[graded['status']] += 1
        if graded['outcome'] in (0, 1):
            scored.append({**row, 'outcome': graded['outcome']})
    def comparison(rows):
        return {k: score([r[k] for r in rows], [r['outcome'] for r in rows]) for k in ('baseline', 'candidate')}
    result = {'sourceSnapshotSha256': source_hash, 'forecastSha256': receipt['forecastSha256'],
              'states': dict(states), 'scored': len(scored), 'captured': len(forecasts['rows']),
              'overall': comparison(scored),
              'byStat': {m: comparison([r for r in scored if r['leg']['metric'] == m]) for m in METRICS},
              'promotionAllowed': False, 'reason': 'One small selected batch; no independent multi-date evidence.'}
    write(output, result)
    return {'scored': result['scored'], 'states': result['states'], 'promotionAllowed': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    cap = commands.add_parser('capture')
    cap.add_argument('--snapshot', required=True); cap.add_argument('--experiment', required=True)
    cap.add_argument('--output', required=True); cap.add_argument('--slate', required=True)
    eva = commands.add_parser('evaluate')
    eva.add_argument('--snapshot', required=True); eva.add_argument('--batch', required=True); eva.add_argument('--output', required=True)
    args = vars(parser.parse_args()); command = args.pop('command')
    print(json.dumps(capture(**args) if command == 'capture' else evaluate(**args), indent=2))
