"""Fixed-budget two-stage calibration. Research only; no production callers."""
from collections import Counter, defaultdict
import math

import numpy as np

from probability_audit import contract
from lab_calibration import game_date, training_support

LEG_FEATURES = ('intercept', 'log_odds_adjustment', 'REB', 'AST', 'FG3M')
TICKET_FEATURES = ('intercept', 'leg_count_centered', 'repeated_player_pairs', 'alternative')


def logit(p):
    p = np.asarray(p, dtype=float)
    if not np.isfinite(p).all() or np.any((p <= 0) | (p >= 1)):
        raise ValueError('invalid_probability')
    return np.log(p) - np.log1p(-p)


def sigmoid(x):
    return 1 / (1 + np.exp(-np.clip(x, -35, 35)))


def leg_features(legs):
    raw = np.array([l['recommendation']['estimatedHit'] / 100 for l in legs])
    z = logit(raw)
    return z, np.array([[1., v, *[float(l['metric'] == m) for m in ('REB', 'AST', 'FG3M')]]
                        for l, v in zip(legs, z)])


def ticket_features(legs, selection):
    if selection not in ('primary', 'alternative') or not 2 <= len(legs) <= 8:
        raise ValueError('unsupported_ticket')
    pairs = len(legs) * (len(legs)-1) / 2
    repeated = sum(a['playerId'] == b['playerId'] for i, a in enumerate(legs) for b in legs[i+1:])
    return [1., (len(legs)-5)/3, repeated/pairs, float(selection == 'alternative')]


def weights(rows, balanced_roles=False):
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        groups[row['role'] if balanced_roles else 'all'].append(i)
    output = np.zeros(len(rows))
    for indices in groups.values():
        dates = defaultdict(set); counts = Counter()
        for i in indices:
            row = rows[i]; dates[row['date']].add(row['game']); counts[row['date'], row['game']] += 1
        for i in indices:
            row = rows[i]
            output[i] = 1 / (len(groups) * len(dates) * len(dates[row['date']]) * counts[row['date'], row['game']])
    return output


def fit_offset(offset, X, y, w, penalty):
    if penalty != 1.0:
        raise ValueError('unregistered_penalty')
    offset, X, y, w = map(np.asarray, (offset, X, y, w))
    if not len(y) or not all(np.isfinite(a).all() for a in (offset, X, y, w)) or not np.isin(y, (0, 1)).all():
        raise ValueError('invalid_training_rows')
    beta = np.zeros(X.shape[1])
    def objective(b):
        z = offset + X @ b
        return float(w @ (np.logaddexp(0., z) - y*z) + .5*penalty*(b@b))
    for iteration in range(100):
        p = sigmoid(offset + X @ beta)
        gradient = X.T @ (w*(p-y)) + penalty*beta
        if np.linalg.norm(gradient, ord=np.inf) < 1e-9:
            return {'coefficients': beta.tolist(), 'iterations': iteration, 'penalty': penalty}
        hessian = X.T @ ((w*p*(1-p))[:, None]*X) + penalty*np.eye(X.shape[1])
        direction = np.linalg.solve(hessian, gradient); step = 1.
        old = objective(beta)
        for _ in range(30):
            candidate = beta-step*direction
            if objective(candidate) <= old:
                beta = candidate; break
            step *= .5
        else:
            raise ValueError('calibration_step_failed')
    raise ValueError('calibration_did_not_converge')


def leg_probabilities(model, legs):
    if tuple(model['features']) != LEG_FEATURES or any(l['metric'] not in ('PTS', 'REB', 'AST', 'FG3M') for l in legs):
        raise ValueError('unsupported_leg_features')
    if len(model['coefficients']) != len(LEG_FEATURES) or 1+model['coefficients'][1] <= 0:
        raise ValueError('non_monotone_leg_calibration')
    offset, X = leg_features(legs)
    return sigmoid(offset + X @ np.asarray(model['coefficients']))


def predict(model, legs, selection):
    if len({contract(l) for l in legs}) != len(legs) or len({l['gameId'] for l in legs}) != 1:
        raise ValueError('duplicate_or_cross_game_ticket')
    if tuple(model['ticket']['features']) != TICKET_FEATURES:
        raise ValueError('unsupported_ticket_features')
    q = leg_probabilities(model['leg'], legs)
    x = np.array(ticket_features(legs, selection))
    independent = float(np.prod(q))
    estimate = float(sigmoid(logit(independent) + x @ np.array(model['ticket']['coefficients'])))
    low, high = max(0., float(q.sum())-len(q)+1), float(q.min())
    return {'probability': min(high, max(low, estimate)), 'legProbabilities': q.tolist(),
            'independenceOfAdjustedLegs': independent, 'lowerBound': low, 'upperBound': high,
            'boundClipped': estimate < low or estimate > high}


def fit(admitted, rules):
    support = training_support(admitted, rules)
    if not support['trainable']:
        raise ValueError('insufficient_training_support: ' + '; '.join(support['failures']))
    unique = {}; ticket_rows = []
    for row in admitted:
        payload = row['payload']; actual = {l['id']: l for l in row['settlement']['legs']}
        if row['period'] == 'leg':
            for leg in payload['legs']:
                unique.setdefault(contract(leg), {'leg': leg, 'date': game_date(leg), 'game': leg['gameId'],
                                                  'y': int(actual[leg['id']]['status'] == 'won')})
        elif row['period'] == 'ticket':
            ticket_rows.append({'legs': payload['legs'], 'date': game_date(payload['legs'][0]),
                                'game': payload['legs'][0]['gameId'], 'role': payload['selection'],
                                'y': row['settlement']['outcome']})
    rows = list(unique.values())
    if max(r['date'] for r in rows) >= min(r['date'] for r in ticket_rows):
        raise ValueError('calibration_stages_overlap')
    offset, X = leg_features([r['leg'] for r in rows])
    leg = fit_offset(offset, X, [r['y'] for r in rows], weights(rows), rules['method']['penalty'])
    leg['features'] = list(LEG_FEATURES)
    leg_probabilities(leg, [rows[0]['leg']])  # Reject a fitted slope that reverses probabilities.
    joint_offset = [float(logit(math.prod(leg_probabilities(leg, r['legs'])))) for r in ticket_rows]
    joint_X = [ticket_features(r['legs'], r['role']) for r in ticket_rows]
    joint = fit_offset(joint_offset, joint_X, [r['y'] for r in ticket_rows],
                       weights(ticket_rows, balanced_roles=True), rules['method']['penalty'])
    joint['features'] = list(TICKET_FEATURES)
    return {'version': rules['version'], 'leg': leg, 'ticket': joint, 'support': support,
            'firstLegDate': min(r['date'] for r in rows), 'lastLegDate': max(r['date'] for r in rows),
            'firstTicketDate': min(r['date'] for r in ticket_rows), 'lastTicketDate': max(r['date'] for r in ticket_rows),
            'productionActive': False, 'promotionAllowed': False}
