"""Separate research-only correction for selected tickets; no runtime integration."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from probability_audit import contract, read, validate_ticket
from probability_repair import ROOT, write
from probability_repair_data import digest
from shadow_pilot_evaluation import prospective

PROTOCOL = ROOT / 'docs/selected-calibration-v3.json'
CORE = ('PTS', 'REB', 'AST', 'FG3M')


def canonical(legs):
    return tuple(sorted(contract(l) for l in legs))


def logit(p):
    p = np.asarray(p, dtype=float)
    if not np.isfinite(p).all() or np.any((p <= 0) | (p >= 1)):
        raise ValueError('invalid_probability')
    return np.log(p) - np.log1p(-p)


def adjusted(p, shift):
    return 1 / (1 + np.exp(-np.clip(logit(p) + shift, -40, 40)))


def observation_weights(rows):
    """Equal dates, then equal games within dates, then equal rows within games."""
    per_game = Counter((r['date'], r['game']) for r in rows)
    games = defaultdict(set)
    for day, game in per_game:
        games[day].add(game)
    return np.array([1 / (len(games) * len(games[r['date']]) * per_game[r['date'], r['game']]) for r in rows])


def fit_shift(rows, ridge=.1):
    if ridge != .1 or not rows:
        raise ValueError('unregistered_or_empty_fit')
    p = np.array([r['p'] for r in rows]); y = np.array([r['y'] for r in rows])
    if not np.isin(y, (0, 1)).all():
        raise ValueError('invalid_binary_outcome')
    offset = logit(p); w = observation_weights(rows); shift = 0.
    for step in range(100):
        q = 1 / (1 + np.exp(-np.clip(offset + shift, -40, 40)))
        gradient = float(w @ (q-y) + ridge*shift)
        if abs(gradient) < 1e-10:
            break
        curvature = float(w @ (q*(1-q)) + ridge)
        shift -= gradient / curvature
    else:
        raise ValueError('calibration_not_converged')
    return {'shift': shift, 'ridge': ridge, 'iterations': step + 1, 'rows': len(rows),
            'dates': len({r['date'] for r in rows}), 'games': len({r['game'] for r in rows}),
            'firstDate': min(r['date'] for r in rows), 'lastDate': max(r['date'] for r in rows),
            'weighting': 'equal dates / games / within-game observations'}


def predict(model, legs):
    if not 2 <= len(legs) <= 8 or len(canonical(legs)) != len(set(canonical(legs))):
        raise ValueError('unsupported_ticket_size_or_duplicate_contract')
    if len({l['gameId'] for l in legs}) != 1 or any(l['metric'] not in CORE for l in legs):
        raise ValueError('unsupported_game_or_stat')
    raw = [l['recommendation']['estimatedHit'] / 100 for l in legs]
    q = adjusted(raw, model['leg']['shift'])
    product = float(np.prod(q))
    unbounded = float(adjusted([product], model['joint']['shift'])[0])
    lower, upper = max(0., float(q.sum())-len(q)+1), float(q.min())
    return {'probability': min(upper, max(lower, unbounded)), 'legProbabilities': q.tolist(),
            'independenceOfAdjustedLegs': product, 'lowerBound': lower, 'upperBound': upper,
            'boundClipped': not lower <= unbounded <= upper}


def load_model(folder):
    folder = Path(folder)
    freeze = json.loads((folder/'freeze.json').read_text())
    if digest(folder/'artifact.json') != freeze['artifactSha256']:
        raise ValueError('changed_frozen_artifact')
    artifact = json.loads((folder/'artifact.json').read_text())
    if digest(PROTOCOL) != artifact['protocolSha256'] or digest(Path(__file__)) != artifact['sourceSha256']:
        raise ValueError('changed_frozen_protocol_or_source')
    return artifact, freeze


def fit(snapshot, output):
    snapshot, output = Path(snapshot), Path(output).resolve()
    if not output.is_relative_to(ROOT/'reports/probability-repair'):
        raise ValueError('research_output_required')
    policy = json.loads(PROTOCOL.read_text())
    verification = json.loads((snapshot/'OFFHOST-VERIFIED.json').read_text())
    path = snapshot/'shadow_forecasts.sqlite3'; h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(8*1024*1024), b''):
            h.update(block)
    if verification['status'] != 'VERIFIED' or h.hexdigest() != verification['databases'][path.name]['sha256']:
        raise ValueError('unverified_training_backup')
    output.mkdir(parents=True)
    plan = {'at': datetime.now(timezone.utc).isoformat(), 'policy': policy, 'sourceSha256': digest(Path(__file__)),
            'protocolSha256': digest(PROTOCOL), 'snapshotSha256': h.hexdigest()}
    write(output/'plan.json', plan)
    tickets, exclusions = [], Counter()
    now = datetime.now(timezone.utc)
    with read(path) as db:
        boxes = {r['game_id']: json.loads(r['payload']) for r in db.execute('SELECT * FROM final_games')}
        sql = '''SELECT f.*,c.payload AS receipt FROM forecasts f JOIN pilot_commits c ON c.forecast_id=f.id
                 WHERE f.is_primary=1 AND f.slate>=? AND f.slate<=?
                 AND EXISTS (SELECT 1 FROM memberships m WHERE m.forecast_id=f.id AND m.group_name IN ('displayed','objective'))
                 ORDER BY f.predicted_at,f.id'''
        seen = set()
        for row in db.execute(sql, (policy['legFitDates'][0], policy['jointFitDates'][1])):
            p = json.loads(row['payload']); p['commitReceipt'] = json.loads(row['receipt'])
            if not prospective(p):
                exclusions['invalid_source_receipt'] += 1; continue
            key = canonical(p['legs'])
            if key in seen:
                exclusions['duplicate_ticket_across_books_or_jobs'] += 1; continue
            seen.add(key)
            if row['state'] not in ('won','lost'):
                exclusions[row['state']] += 1; continue
            if (not 2 <= len(p['legs']) <= 8 or any(l['metric'] not in CORE for l in p['legs'])
                    or len(set(key)) != len(key)):
                exclusions['outside_game_or_size_scope'] += 1; continue
            saved = json.loads(row['settlement'])
            if saved['status'] != row['state']:
                raise ValueError('stored_state_mismatch')
            actual = validate_ticket(p, saved, boxes, now)
            tickets.append({'date': p['slate'], 'game': tuple(sorted({l['gameId'] for l in p['legs']})), 'legs': p['legs'],
                            'p': p['models']['A']['probability'], 'y': actual['outcome'],
                            'legResults': {r['id']: r for r in actual['legs']}, 'sourceId': row['id']})
    unique = {}
    for ticket in tickets:
        if not policy['legFitDates'][0] <= ticket['date'] <= policy['legFitDates'][1]:
            continue
        for leg in ticket['legs']:
            row = {'date': ticket['date'], 'game': leg['gameId'], 'p': leg['recommendation']['estimatedHit']/100,
                   'y': int(ticket['legResults'][leg['id']]['status']=='won')}
            key = contract(leg)
            if key in unique and unique[key]['y'] != row['y']:
                raise ValueError('conflicting_contract_label')
            unique.setdefault(key, row)
    leg_rows = list(unique.values()); rule = policy['minimumTraining']
    if len(leg_rows)<rule['legContracts'] or len({r['date'] for r in leg_rows})<rule['legDates']:
        raise ValueError('insufficient_leg_calibration_support')
    leg_model = fit_shift(leg_rows)
    joint_rows = []
    for ticket in tickets:
        if policy['jointFitDates'][0] <= ticket['date'] <= policy['jointFitDates'][1]:
            p = math.prod(adjusted([l['recommendation']['estimatedHit']/100 for l in ticket['legs']], leg_model['shift']))
            joint_rows.append({k: ticket[k] for k in ('date','game','y')} | {'p': p})
    if len(joint_rows)<rule['jointTickets'] or len({r['date'] for r in joint_rows})<rule['jointDates']:
        raise ValueError('insufficient_joint_calibration_support')
    joint_model = fit_shift(joint_rows)
    if leg_model['lastDate'] >= joint_model['firstDate'] or joint_model['lastDate'] >= '2026-10-27':
        raise ValueError('calibration_or_holdout_overlap')
    artifact = {'version': policy['version'], 'leg': leg_model, 'joint': joint_model,
                'protocolSha256': plan['protocolSha256'], 'sourceSha256': plan['sourceSha256'],
                'snapshotSha256': plan['snapshotSha256'], 'exclusions': dict(exclusions),
                'trainingClaim': 'Already-exposed pooled single/multi-game selections from an older selector; not validation. Transfer to same-game Lab is unproven.',
                'productionActive': False, 'shadowActive': False}
    write(output/'artifact.json', artifact)
    write(output/'freeze.json', {'at': datetime.now(timezone.utc).isoformat(),
                                'artifactSha256': digest(output/'artifact.json'), 'promotionAllowed': False})
    return artifact
