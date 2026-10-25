"""Offline disagreement diagnostics. No serving, fitting, selection or write hooks.

All losses are paired on the same event. Agreement and a minimum probability
are diagnostics, never consensus probabilities or recommendation policies.
"""
from collections import Counter
from datetime import date
from itertools import combinations
import hashlib
import json
import math
import numpy as np
from joint_evaluation import score, paired_interval, block_weights
from challenger_evaluation import components, grouped_interval

VERSION = 'model-disagreement-v1'
SEED = 20261025
BINS = ((0, .02), (.02, .05), (.05, .10), (.10, .20), (.20, 1.000001))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def probability(p):
    return isinstance(p, (int, float, np.number)) and not isinstance(p, (bool, np.bool_)) and math.isfinite(p) and 0 <= p <= 1


def align_predictions(rows, required):
    """Strict interface for future saved forecasts; never nearest-time joins.

    Model identity alone cannot establish comparable information. Caller must
    supply a shared information snapshot hash and cutoff for the same event.
    Missing/unequal cutoffs are coverage gaps, never imputed predictions.
    """
    groups = {}
    for r in rows:
        if r['unit'] not in ('individual', 'joint') or not r.get('event') or not r.get('cutoff') or not r.get('informationHash'):
            raise ValueError('Missing comparable event/cutoff/information identity')
        if not probability(r['probability']):
            raise ValueError('Invalid probability')
        key = (r['unit'], r['event'], r['cutoff'], r['informationHash'])
        bucket = groups.setdefault(key, {})
        if r['model'] in bucket:
            raise ValueError('Duplicate model/event forecast; select a snapshot explicitly')
        bucket[r['model']] = float(r['probability'])
    comparable = {k: v for k, v in groups.items() if all(m in v for m in required)}
    return comparable, {'inputRows': len(rows), 'snapshotGroups': len(groups), 'completeGroups': len(comparable),
                        'incompleteGroups': len(groups) - len(comparable)}


def spread(models, baseline, required=None):
    if baseline not in models or not all(probability(v) for v in models.values()):
        raise ValueError('Invalid or missing baseline')
    ps = list(models.values()); base = models[baseline]
    pairs = {a + ' / ' + b: abs(models[a] - models[b]) for a, b in combinations(models, 2)}
    return {'minimum': min(ps), 'maximum': max(ps), 'range': max(ps) - min(ps),
            'absoluteFromBaseline': max(abs(p - base) for p in ps),
            'relativeFromBaseline': max(abs(p - base) for p in ps) / base if .05 <= base <= .95 else None,
            'minimumModels': [m for m, p in models.items() if p == min(ps)], 'pairs': pairs,
            'availableModels': len(ps), 'requiredModels': len(required or models),
            'complete': all(m in models for m in (required or models))}


def losses(p, y):
    p = np.asarray(p); y = np.asarray(y); clipped = np.clip(p, 1e-12, 1 - 1e-12)
    return {'brier': (p-y)**2, 'logLoss': -(y*np.log(clipped)+(1-y)*np.log1p(-clipped)),
            'overprediction': p-y}


def uncertainty(rows, values, labels):
    """Strict overlap CI plus explicitly approximate temporal sensitivities."""
    return {'strict': grouped_interval(np.asarray(values), np.asarray(labels)),
            **{str(w) + 'WeekSensitivity': paired_interval([r['date'] for r in rows], values,
                    repetitions=1000, block_weeks=w, seed=SEED) for w in (2, 4)}}


def contrast(rows, values, high, low, labels, temporal=False):
    """High-minus-low error, with all tickets in each sampled cluster retained."""
    values = np.asarray(values); high = np.asarray(high); low = np.asarray(low)
    result = {'highN': int(high.sum()), 'lowN': int(low.sum()), 'difference': None, 'lower': None, 'upper': None}
    if not high.any() or not low.any():
        return {**result, 'status': 'empty contrast group'}
    result['difference'] = float(values[high].mean()-values[low].mean())
    if temporal:
        W, ix, n = block_weights([r['date'] for r in rows], 1000, 2, SEED)
        method = 'two-week moving calendar blocks; approximate shared-player sensitivity'
        groups = len(set(ix))
    else:
        keys, ix = np.unique(labels, return_inverse=True); n = len(keys); groups = n
        rng = np.random.default_rng(SEED)
        W = np.asarray([np.bincount(d, minlength=n) for d in rng.integers(0, n, (1000, n))]) if n else np.empty((0, 0))
        method = 'two-week buckets unioned by shared players/games/dates'
    result.update(groups=groups, method=method)
    if groups < 6 or min(high.sum(), low.sum()) < 30:
        return {**result, 'status': 'insufficient groups or observations; interval withheld'}
    nh=W@np.bincount(ix, weights=high, minlength=n); nl=W@np.bincount(ix, weights=low, minlength=n)
    sh=W@np.bincount(ix, weights=values*high, minlength=n); sl=W@np.bincount(ix, weights=values*low, minlength=n)
    ok=(nh>0)&(nl>0)
    if ok.sum() < 950:
        return {**result, 'status': 'contrast absent from too many bootstrap draws'}
    draws=sh[ok]/nh[ok]-sl[ok]/nl[ok]
    return {**result, 'lower': float(np.quantile(draws, .025)), 'upper': float(np.quantile(draws, .975)),
            'status': 'descriptive 95% interval', 'repetitions': 1000, 'seed': SEED}


def cohort(rows, baseline, models):
    """A cohort has one explicit model set and identical supported events."""
    if any(not all(m in r['models'] for m in models) for r in rows):
        raise ValueError('Unequal model support; form a separate cohort')
    if any(r.get('outcome') not in (0, 1) for r in rows):
        raise ValueError('Ungradable/pending events cannot enter scores')
    if len({r['unit'] for r in rows}) > 1:
        raise ValueError('Individual and joint events cannot be pooled')
    # Components computed on the full population before slicing disagreement bins.
    labels=components(rows); y=np.asarray([r['outcome'] for r in rows]); n=len(rows)
    preds={m:np.asarray([r['models'][m] for r in rows]) for m in models}
    all_spread=[spread({m:r['models'][m] for m in models}, baseline) for r in rows]
    ranges=np.asarray([s['range'] for s in all_spread]); base=preds[baseline]
    out={'n': n, 'models': models, 'baseline': baseline, 'dates': len({r['date'] for r in rows}),
         'games': len({g for r in rows for g in r['games']}), 'players': len({p for r in rows for p in r['players']}),
         'overlapComponents': len(set(labels)), 'cohortSha256': digest(sorted(r['id'] for r in rows)),
         'meanRange': float(ranges.mean()) if n else None,
         'rangeQuantiles': dict(zip(('p50', 'p90', 'p95', 'maximum'), map(float, np.quantile(ranges, [.5,.9,.95,1])))) if n else {},
         'scores': {m: score(p,y) for m,p in preds.items()}, 'paired': {}, 'bins': [], 'associations': {}, 'byBaselineRange': []}
    out['pairwiseDifferences']={a+' / '+b:{'meanAbsolute':float(np.mean(abs(preds[a]-preds[b]))) if n else None,
          'maximumAbsolute':float(np.max(abs(preds[a]-preds[b]))) if n else None,
          'meanSignedRightMinusLeft':float(np.mean(preds[b]-preds[a])) if n else None,
          'meanRelativeToLeft':float(np.mean(abs(preds[a][valid]-preds[b][valid])/preds[a][valid])) if (valid:=(preds[a]>=.05)&(preds[a]<=.95)).any() else None,
          'relativeSupportedN':int(valid.sum())} for a,b in combinations(models,2)}
    for m in models:
        if m == baseline: continue
        out['paired'][m]={k:uncertainty(rows, values-losses(base,y)[k], labels)
                          for k,values in losses(preds[m],y).items() if k!='overprediction'}
        delta=preds[m]-base
        out['paired'][m]['meanAbsoluteDifference']=float(abs(delta).mean()) if n else None
        out['paired'][m]['meanSignedDifference']=float(delta.mean()) if n else None
    for lo,hi in BINS:
        mask=(ranges>=lo)&(ranges<hi); selected=[r for r,k in zip(rows,mask) if k]
        out['bins'].append({'from':lo, 'to':min(hi,1), 'n':len(selected),
             'scores':{m:score(p[mask],y[mask]) for m,p in preds.items()},
             'baselineOverprediction': uncertainty(selected, base[mask]-y[mask], labels[mask])})
    high=ranges>=.10; low=ranges<.05
    out['highVsLow']={k:{'strict':contrast(rows,v,high,low,labels),
                               'temporalSensitivity':contrast(rows,v,high,low,labels,True)} for k,v in losses(base,y).items()}
    # Descriptive control for category and baseline probability composition.
    # Weights depend only on pre-outcome counts; this is not causal adjustment.
    strata={}
    for i,r in enumerate(rows):
        key=(r.get('category','joint'), min(19,int(base[i]*20)))
        strata.setdefault(key, []).append(i)
    standard=[]
    for key,idx in sorted(strata.items()):
        ix=np.asarray(idx); h=high[ix]; l=low[ix]
        if min(h.sum(),l.sum())<10: continue
        vals=losses(base[ix],y[ix]); w=min(int(h.sum()),int(l.sum()))
        standard.append({'category':key[0],'baselineBin':key[1]/20,'weight':w,
                         **{k:float(v[h].mean()-v[l].mean()) for k,v in vals.items()}})
    out['compositionAdjustedContrast']={'strata':standard,'minimumEachGroupPerStratum':10,
        'differences':{k:sum(s[k]*s['weight'] for s in standard)/sum(s['weight'] for s in standard) if standard else None
                       for k in ('brier','logLoss','overprediction')},
        'note':'Outcome-blind 5 pp baseline/category strata; minimum-cell-count weighting. Descriptive, no causal claim or CI.'}
    for lo,hi in ((0,.5),(.5,.7),(.7,.75),(.75,.8),(.8,.85),(.85,.9),(.9,1.00001)):
        mask=(base>=lo)&(base<hi)
        out['byBaselineRange'].append({'from':lo,'to':min(hi,1),'n':int(mask.sum()),
          'meanRange':float(ranges[mask].mean()) if mask.any() else None,
          'scores':{m:score(p[mask],y[mask]) for m,p in preds.items()}})
    # A pessimistic model is selected without reading outcomes, then scored on
    # exactly the same rows. This is a diagnostic, never an ensemble forecast.
    minimum=np.min(np.array(list(preds.values())),axis=0) if n else np.array([])
    out['minimumDiagnostic']={'scores':score(minimum,y),
          'pairedBrier':uncertainty(rows,(minimum-y)**2-(base-y)**2,labels),
          'note':'Not a deployed model. Lower probability is not presumed more accurate.'}
    flags=('roleChange','limitedHistory','limitedEvidence','unstableMinutes','samePlayer')
    for flag in flags:
        groups={}
        for value in (False,True):
            mask=np.array([r.get('flags',{}).get(flag)==value for r in rows],dtype=bool)
            groups[str(value)]={'n':int(mask.sum()),'meanRange':float(ranges[mask].mean()) if mask.any() else None,
              'highDisagreementFraction':float(high[mask].mean()) if mask.any() else None,
              'baseline':score(base[mask],y[mask])}
        groups['unknown']=sum(flag not in r.get('flags',{}) for r in rows)
        out['associations'][flag]=groups
    return out


def support(rows, expected):
    counts=Counter(tuple(m for m in expected if m in r['models']) for r in rows)
    return {'events':len(rows),'expectedModels':expected,
            'perModel':{m:sum(m in r['models'] for r in rows) for m in expected},
            'patterns':[{'models':list(k),'n':n} for k,n in sorted(counts.items())],
            'complete':sum(all(m in r['models'] for m in expected) for r in rows)}
