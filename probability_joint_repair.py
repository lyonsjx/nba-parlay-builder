"""Disjoint second-stage six-leg calibration; isolated retrospective research only."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path

import numpy as np

from joint_evaluation import score, paired_interval
from probability_repair import ROOT, write, stamp, selection_proxy
from probability_repair_data import digest, METRICS, CONTEXT_NAMES
from probability_repair_models import fit, predict

PROTOCOL = ROOT / 'docs/probability-joint-repair-v1.json'


def dataset(folder, label, bounds, marginal_cutoff):
    folder = Path(folder)
    manifest = json.loads((folder / 'manifest.json').read_text())
    by_game, representatives = defaultdict(list), []
    for metric in METRICS:
        name = f'{label}-{metric}.npz'
        if digest(folder / name) != manifest[name]:
            raise ValueError('changed_prediction_archive')
        with np.load(folder / name, allow_pickle=False) as archive:
            d = {k: archive[k][archive['representative']] for k in archive.files}
        if np.any((d['date'] < bounds[0]) | (d['date'] > bounds[1])) or np.any(d['date'] <= marginal_cutoff):
            raise ValueError('overlapping_fit_or_evaluation_dates')
        # Reconcile the original proxy independently, so the follow-up cannot
        # quietly change the contracts after seeing earlier evaluation results.
        representatives.append((metric, {**d, 'probabilities': np.column_stack([d['baseline']] * 4)}, d['candidate']))
        for i, base in enumerate(d['baseline']):
            if .7 <= base <= .95:
                by_game[str(d['game'][i])].append({'player': str(d['player'][i]), 'metric': metric,
                    'target': int(d['target'][i]), 'p': float(base), 'q': float(d['candidate'][i]),
                    'y': int(d['y'][i]), 'date': str(d['date'][i])})
    rows = []
    for game, legs in sorted(by_game.items()):
        chosen, counts = [], Counter()
        for leg in sorted(legs, key=lambda r: (-r['p'], r['player'], r['metric'], r['target'])):
            if counts[leg['player']] >= 2:
                continue
            counts[leg['player']] += 1
            chosen.append(leg)
            if len(chosen) == 6:
                break
        if len(chosen) == 6:
            q = [l['q'] for l in chosen]
            rows.append({'game': game, 'date': chosen[0]['date'], 'p': math.prod(l['p'] for l in chosen),
                         'q': math.prod(q), 'y': int(all(l['y'] for l in chosen)),
                         'lower': max(0., sum(q) - 5), 'upper': min(q)})
    original = selection_proxy(representatives)
    if [{k: r[k] for k in ('game','date','p','q','y')} for r in rows] != original:
        raise ValueError('selection_proxy_changed')
    return rows


def model_data(rows):
    return {'probabilities': np.column_stack([[r['q'] for r in rows]] * 4),
            'X': np.zeros((len(rows), len(CONTEXT_NAMES))), 'y': np.array([r['y'] for r in rows]),
            'date': np.array([r['date'] for r in rows])}


def bounded(model, rows):
    raw = predict(model, model_data(rows))
    values = np.clip(raw, [r['lower'] for r in rows], [r['upper'] for r in rows])
    return values, int(np.count_nonzero(abs(values - raw) > 1e-12))


def run(experiment, output):
    experiment, output = Path(experiment).resolve(), Path(output).resolve()
    if not output.is_relative_to(ROOT / 'reports/probability-repair'):
        raise ValueError('isolated_output_required')
    policy = json.loads(PROTOCOL.read_text())
    original_plan = json.loads((experiment / 'plan.json').read_text())
    freeze = json.loads((experiment / 'freeze.json').read_text())
    if original_plan['policy']['selection'][1] != policy['marginalFitThrough']:
        raise ValueError('wrong_marginal_cutoff')
    for metric, expected in freeze['artifacts'].items():
        path = experiment / f'artifact-{metric}.json'
        if digest(path) != expected or json.loads(path.read_text())['model']['trainedThrough'] > policy['marginalFitThrough']:
            raise ValueError('changed_or_late_marginal_model')
    output.mkdir(parents=True)
    sources = {str(p.relative_to(ROOT)): digest(p) for p in (Path(__file__), PROTOCOL, ROOT/'probability_repair_models.py')}
    write(output / 'plan.json', {'at': stamp(), 'policy': policy, 'sources': sources,
          'marginalArtifacts': freeze, 'inputManifestSha256': digest(experiment / 'manifest.json')})
    training = dataset(experiment, 'chronologicalReused', policy['jointCalibrationDates'], policy['marginalFitThrough'])
    model = fit(model_data(training), 'calibration', .01)
    write(output / 'artifact.json', {'model': model, 'trainedTickets': len(training),
          'trainedGames': len({r['game'] for r in training}), 'productionActive': False, 'shadowActive': False})
    write(output / 'freeze.json', {'at': stamp(), 'artifactSha256': digest(output / 'artifact.json'),
                                 'beforeEvaluation': True})
    evaluation = dataset(experiment, 'seasonTransferReused', policy['evaluationDates'], model['trainedThrough'])
    q, clipped = bounded(model, evaluation)
    y = np.array([r['y'] for r in evaluation]); p = np.array([r['p'] for r in evaluation])
    dates = [r['date'] for r in evaluation]
    result = {'completedAt': stamp(), 'historicalStatus': policy['historicalStatus'], 'baseline': score(p, y),
              'uncalibratedMarginalProduct': score([r['q'] for r in evaluation], y), 'candidate': score(q, y),
              'boundClipped': clipped,
              'brier2Weeks': paired_interval(dates, (q-y)**2-(p-y)**2, seed=policy['seed']),
              'brier4Weeks': paired_interval(dates, (q-y)**2-(p-y)**2, block_weeks=4, seed=policy['seed']),
              'promotionAllowed': False, 'reason': policy['promotion'], 'scope': policy['scope']}
    if any(digest(ROOT / name) != expected for name, expected in sources.items()):
        raise ValueError('experiment_source_changed')
    write(output / 'results.json', result)
    np.savez_compressed(output/'predictions.npz', game=np.array([r['game'] for r in evaluation]), date=np.array(dates),
                        baseline=p, candidate=q, y=y)
    write(output / 'manifest.json', {p.name: digest(p) for p in output.iterdir() if p.is_file()})
    print(json.dumps({k: v for k, v in result.items() if k not in ('baseline','candidate','uncalibratedMarginalProduct')}, indent=2))
    print(json.dumps({k: {m: v[m] for m in ('n','brier','logLoss','ece','predicted','observed')}
                      for k, v in result.items() if k in ('baseline','candidate','uncalibratedMarginalProduct')}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', required=True); parser.add_argument('--output', required=True)
    run(**vars(parser.parse_args()))
