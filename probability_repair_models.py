"""Learned monotone probability stacks; offline artifacts have no activation path."""
import numpy as np

from probability_repair_data import PROB_NAMES, CONTEXT_NAMES


def logit(p):
    p = np.clip(p, 1e-9, 1 - 1e-9)
    return np.log(p) - np.log1p(-p)


def design(data, family):
    if family == 'calibration':
        return logit(data['probabilities'][:, :1]), list(PROB_NAMES[:1]), 1
    if family == 'history_stack':
        return np.column_stack([logit(data['probabilities']), data['X']]), list(PROB_NAMES + CONTEXT_NAMES), 4
    raise ValueError('unknown_candidate_family')


def fit(data, family, ridge):
    raw, names, monotone = design(data, family)
    y = data['y'].astype(float)
    if len(y) < 100 or len(np.unique(y)) != 2 or not np.isfinite(raw).all() or not np.isin(y, [0, 1]).all():
        raise ValueError('invalid_training_data')
    if ridge not in (.01, .1):
        raise ValueError('unregistered_regularization')
    mean, scale = raw.mean(axis=0), raw.std(axis=0)
    scale[scale < 1e-8] = 1
    x = np.column_stack([np.ones(len(y)), (raw - mean) / scale])
    off = logit(data['probabilities'][:, 0])
    b = np.zeros(x.shape[1])
    penalty = np.full(len(b), ridge)
    penalty[0] = ridge / 10
    lower = np.full(len(b), -np.inf)
    lower[1] = -.95 * scale[0]  # Total baseline-logit slope remains >= .05.
    lower[2:monotone + 1] = 0   # All other CDF weights remain nonnegative.

    def objective(v):
        z = off + x @ v
        return float(np.mean(np.logaddexp(0, z) - y * z) + .5 * np.dot(penalty, v * v))

    converged = False
    for iteration in range(150):
        p = 1 / (1 + np.exp(-np.clip(off + x @ b, -40, 40)))
        gradient = x.T @ (p - y) / len(y) + penalty * b
        free = ~((b <= lower + 1e-10) & (gradient >= 0))
        if np.max(np.abs(gradient[free]), initial=0) < 1e-7:
            converged = True
            break
        h = x.T @ ((p * (1 - p))[:, None] * x) / len(y) + np.diag(penalty + 1e-10)
        step = np.zeros(len(b))
        step[free] = np.linalg.solve(h[np.ix_(free, free)], gradient[free])
        rate, before = 1., objective(b)
        while rate > 1e-10:
            candidate = np.maximum(lower, b - rate * step)
            if objective(candidate) <= before + 1e-14:
                break
            rate /= 2
        if rate <= 1e-10:
            raise ValueError('candidate_line_search_failed')
        b = candidate
    if not converged:
        raise ValueError('candidate_did_not_converge')
    return {'family': family, 'ridge': ridge, 'names': names, 'mean': mean.tolist(), 'scale': scale.tolist(),
            'coefficients': b.tolist(), 'trainingRows': len(y), 'trainedThrough': str(max(data['date'])),
            'iterations': iteration + 1, 'researchOnly': True, 'monotoneLogitColumns': monotone,
            'converged': True}


def predict(model, data):
    if model['family'] == 'baseline':
        return data['probabilities'][:, 0].copy()
    raw, names, monotone = design(data, model['family'])
    if model['names'] != names:
        raise ValueError('feature_schema_mismatch')
    mean, scale, b = (np.asarray(model[k]) for k in ('mean', 'scale', 'coefficients'))
    if (mean.shape != (len(names),) or scale.shape != mean.shape or b.shape != (len(names) + 1,)
            or not np.isfinite(np.r_[mean, scale, b]).all() or np.any(scale <= 0)
            or b[1] < -.95 * scale[0] - 1e-9 or np.any(b[2:monotone + 1] < -1e-9)
            or not np.isfinite(raw).all()):
        raise ValueError('invalid_model_or_features')
    z = logit(data['probabilities'][:, 0]) + np.column_stack([np.ones(len(raw)), (raw - mean) / scale]) @ b
    return 1 / (1 + np.exp(-np.clip(z, -40, 40)))
