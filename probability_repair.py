"""Reproducible offline experiment. No provider calls, runtime writes or promotion."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import time

import numpy as np

from joint_evaluation import score, paired_interval
from probability_repair_data import archives, build, digest, take, METRICS, PROB_NAMES, CONTEXT_NAMES
from probability_repair_models import fit, predict

ROOT = Path(__file__).resolve().parent
PROTOCOL = ROOT / 'docs/probability-repair-v1.json'
SOURCE = ('probability_repair.py', 'probability_repair_data.py', 'probability_repair_models.py',
          'recommendations.py', 'backtest.py', 'analytics.py', 'joint_evaluation.py')


def write(path, value):
    with Path(path).open('x') as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write('\n')


def stamp():
    return datetime.now(timezone.utc).isoformat()


def masks(d):
    rep, base = d['representative'], d['probabilities'][:, 0]
    return {'primary': rep, 'opening_0_4': rep & (d['currentN'] < 5),
            'role_changed': rep & d['roleChanged'], 'under20_minutes': rep & (d['recentMinutes'] < 20),
            'baseline70_90': (base >= .7) & (base < .9), 'all_thresholds': np.ones(len(rep), dtype=bool)}


def evaluate(data, predictions):
    result = {}
    for name, mask in masks(data).items():
        b, p, y = data['probabilities'][mask, 0], predictions[mask], data['y'][mask]
        dates = data['date'][mask].tolist()
        differences = (p - y) ** 2 - (b - y) ** 2
        loss = lambda q: -(y * np.log(np.clip(q, 1e-12, 1)) + (1 - y) * np.log(np.clip(1 - q, 1e-12, 1)))
        result[name] = {'baseline': score(b, y), 'candidate': score(p, y),
                        'dates': len(set(dates)), 'games': len(set(data['game'][mask])),
                        'temporalSensitivityBrier2Weeks': paired_interval(dates, differences, seed=20261027),
                        'temporalSensitivityBrier4Weeks': paired_interval(dates, differences, block_weeks=4, seed=20261027),
                        'temporalSensitivityLogLoss2Weeks': paired_interval(dates, loss(p) - loss(b), seed=20261027)}
    return result


def selection_proxy(representatives):
    """Same-game six-leg stress test, fixed from baseline information alone."""
    games = defaultdict(list)
    for metric, d, predicted in representatives:
        for i in range(len(d['y'])):
            p = float(d['probabilities'][i, 0])
            if .7 <= p <= .95:
                games[str(d['game'][i])].append({'player': str(d['player'][i]), 'metric': metric,
                    'target': int(d['target'][i]), 'p': p, 'q': float(predicted[i]), 'y': int(d['y'][i]),
                    'date': str(d['date'][i])})
    rows = []
    for game, legs in sorted(games.items()):
        chosen, counts = [], Counter()
        for leg in sorted(legs, key=lambda r: (-r['p'], r['player'], r['metric'], r['target'])):
            if counts[leg['player']] >= 2:
                continue
            counts[leg['player']] += 1
            chosen.append(leg)
            if len(chosen) == 6:
                break
        if len(chosen) == 6:
            rows.append({'game': game, 'date': chosen[0]['date'], 'p': math.prod(l['p'] for l in chosen),
                         'q': math.prod(l['q'] for l in chosen), 'y': int(all(l['y'] for l in chosen))})
    return rows


def proxy_report(rows):
    b = np.array([r['p'] for r in rows]); p = np.array([r['q'] for r in rows]); y = np.array([r['y'] for r in rows])
    days = [r['date'] for r in rows]
    return {'baseline': score(b, y), 'candidateMarginalProduct': score(p, y),
            'temporalSensitivityBrier2Weeks': paired_interval(days, (p-y)**2-(b-y)**2, seed=20261027),
            'temporalSensitivityBrier4Weeks': paired_interval(days, (p-y)**2-(b-y)**2, block_weeks=4, seed=20261027),
            'note': 'Synthetic six-leg selection proxy, no odds. Products assume independence and are not a repaired joint model.'}


def run(output):
    output = Path(output).resolve()
    if not output.is_relative_to(ROOT / 'reports/probability-repair'):
        raise ValueError('output_must_be_isolated_research_directory')
    if any(os.environ.get(k) != '1' for k in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS')):
        raise ValueError('set_numerical_threads_to_one')
    policy = json.loads(PROTOCOL.read_text())
    output.mkdir(parents=True)  # Exclusive: never overwrite a previous experiment.
    start = time.monotonic()
    hashes = {p: digest(ROOT / p) for p in SOURCE}
    # Verify archived provenance before any fitting. No current-season database API exists here.
    logs, inventory = archives(ROOT)
    plan = {'createdAt': stamp(), 'policy': policy, 'protocolSha256': digest(PROTOCOL), 'sourceHashes': hashes,
            'inputs': inventory, 'environment': {'python': platform.python_version(), 'numpy': np.__version__,
                                               'platform': platform.platform()},
            'trainingWeight': 'Equal fixed-grid threshold weight within each stat; constant targets per player-game.',
            'featureNames': [*PROB_NAMES, *CONTEXT_NAMES]}
    write(output / 'plan.json', plan)
    models, trials, coverage = {}, {}, {}
    for metric in METRICS:
        d, coverage[metric] = build(logs['2024-25'], logs['2023-24'], metric)
        train = take(d, (d['date'] >= policy['train'][0]) & (d['date'] <= policy['train'][1]))
        valid = take(d, (d['date'] >= policy['selection'][0]) & (d['date'] <= policy['selection'][1]))
        primary = valid['representative']
        baseline = score(valid['probabilities'][primary, 0], valid['y'][primary])
        trials[metric] = []
        for family in ('calibration', 'history_stack'):
            for ridge in policy['ridgeGrid']:
                model = fit(train, family, ridge)
                values = predict(model, valid)
                scored = score(values[primary], valid['y'][primary])
                trials[metric].append({'family': family, 'ridge': ridge, 'selection': scored})
                print(metric, family, ridge, 'selection Brier', round(scored['brier'], 6), flush=True)
        # No model gets chosen because of a later evaluation or current-season outcome.
        eligible = [t for t in trials[metric] if t['selection']['brier'] < baseline['brier']
                    and t['selection']['logLoss'] <= baseline['logLoss']]
        if eligible:
            chosen = min(eligible, key=lambda t: (t['selection']['brier'], t['selection']['logLoss'],
                         t['family'] != 'calibration', -t['ridge']))
            final = take(d, d['date'] <= policy['selection'][1])
            model = fit(final, chosen['family'], chosen['ridge'])
        else:
            chosen, model = None, {'family': 'baseline', 'researchOnly': True}
        models[metric] = model
        write(output / f'artifact-{metric}.json', {'model': model, 'chosen': chosen, 'trials': trials[metric],
              'baselineSelection': baseline, 'protocolSha256': plan['protocolSha256'],
              'productionActive': False, 'shadowActive': False})
        del d, train, valid
    frozen = {m: digest(output / f'artifact-{m}.json') for m in models}
    write(output / 'freeze.json', {'at': stamp(), 'artifacts': frozen, 'beforeEvaluation': True})
    results, proxies = {}, {}
    for label, season, previous, bounds in (
            ('chronologicalReused', '2024-25', '2023-24', policy['evaluation']),
            ('seasonTransferReused', '2025-26', '2024-25', policy['transferEvaluation'])):
        results[label], representatives = {}, []
        for metric in METRICS:
            d, inventory_slice = build(logs[season], logs[previous], metric)
            d = take(d, (d['date'] >= bounds[0]) & (d['date'] <= bounds[1]))
            p = predict(models[metric], d)
            results[label][metric] = evaluate(d, p)
            representatives.append((metric, take(d, d['representative']), p[d['representative']]))
            np.savez_compressed(output / f'{label}-{metric}.npz', player=d['player'], game=d['game'], date=d['date'],
                                target=d['target'], baseline=d['probabilities'][:, 0], candidate=p, y=d['y'],
                                representative=d['representative'])
            primary = results[label][metric]['primary']
            print(label, metric, 'baseline', round(primary['baseline']['brier'], 6),
                  'candidate', round(primary['candidate']['brier'], 6), flush=True)
            del d, p
        proxies[label] = proxy_report(selection_proxy(representatives))
    if hashes != {p: digest(ROOT / p) for p in SOURCE} or digest(PROTOCOL) != plan['protocolSha256']:
        raise ValueError('source_or_protocol_changed_during_experiment')
    if frozen != {m: digest(output / f'artifact-{m}.json') for m in models}:
        raise ValueError('artifact_changed_after_freeze')
    report = {'completedAt': stamp(), 'elapsedSeconds': round(time.monotonic() - start, 3),
              'historicalEvidenceStatus': policy['historicalEvidenceStatus'], 'coverage': coverage,
              'results': results, 'selectionProxy': proxies,
              'promotion': {'allowed': False, 'reasons': ['reused historical evaluation',
                  'historical publication timestamps unavailable', 'no new prospective validation',
                  'no historical sportsbook selection or prices', 'joint model not replaced']}}
    write(output / 'results.json', report)
    write(output / 'manifest.json', {p.name: digest(p) for p in output.iterdir() if p.is_file()})
    print(json.dumps({'output': str(output), 'elapsedSeconds': report['elapsedSeconds'], 'promotion': report['promotion']}))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    run(args.output)
