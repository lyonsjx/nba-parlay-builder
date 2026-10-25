"""Versioned offset/direct ridge logistic research, never imported by server."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import math
import numpy as np
from expanded_features import FEATURE_NAMES,STRUCTURE_NAMES,VERSION,features,support
from joint_models import logit,frechet
from joint_data import independence

MODEL_ID='historical-dependency-expanded-v1'


def matrix(rows):return np.asarray([features(r['legs']) for r in rows])


def fit(rows,X,ridge=.01,formulation='role_offset'):
    if any(r['outcome'] is None for r in rows):raise ValueError('training_requires_complete_appearances')
    if len(rows)<30 or len({r['date'] for r in rows})<5:raise ValueError('insufficient_training_dates')
    if formulation not in ('role_offset','structure_offset','role_direct'):raise ValueError('unknown_formulation')
    names=STRUCTURE_NAMES if formulation=='structure_offset' else FEATURE_NAMES
    columns=[FEATURE_NAMES.index(n) for n in names];raw=X[:,columns]
    if raw.shape!=(len(rows),len(names)) or not np.isfinite(raw).all():raise ValueError('invalid_training_matrix')
    count=Counter(r['date'] for r in rows);w=np.array([1/count[r['date']] for r in rows]);w/=w.sum()
    mu=np.sum(raw*w[:,None],axis=0);scale=np.sqrt(np.sum((raw-mu)**2*w[:,None],axis=0));scale[scale<1e-8]=1
    design=np.column_stack([np.ones(len(rows)),(raw-mu)/scale])
    offset=np.zeros(len(rows)) if formulation=='role_direct' else np.array([logit(r['independence']) for r in rows])
    y=np.array([r['outcome'] for r in rows]);beta=np.zeros(len(names)+1);penalty=np.full(len(beta),ridge);penalty[0]=ridge/10
    def objective(b):
        eta=offset+design@b
        return float(np.sum(w*(np.logaddexp(0,eta)-y*eta))+.5*np.sum(penalty*b*b))
    for iteration in range(80):
        eta=offset+design@beta;p=1/(1+np.exp(-np.clip(eta,-40,40)))
        gradient=design.T@(w*(p-y))+penalty*beta
        hessian=design.T@((w*p*(1-p))[:,None]*design)+np.diag(penalty+1e-10)
        step=np.linalg.solve(hessian,gradient);rate=1.;before=objective(beta)
        while rate>1e-8 and objective(beta-rate*step)>before:rate/=2
        beta-=rate*step
        if np.max(np.abs(rate*step))<1e-8:break
    return {'modelId':MODEL_ID,'featureVersion':VERSION,'featureNames':list(names),'mean':mu.tolist(),'scale':scale.tolist(),'coefficients':beta.tolist(),
        'ridge':ridge,'formulation':formulation,'offset':'none' if formulation=='role_direct' else 'logit of unchanged independence',
        'iterations':iteration+1,'trainingTickets':len(rows),'trainingDates':len(count),'trainedThrough':max(r['date'] for r in rows),
        'trainingWeight':'each forecast date has equal total weight; overlapping tickets are not independent evidence',
        'probabilityBounds':'Frechet bounds of unchanged marginals; numerical logit clamp +/-40',
        'missingRules':'Only absent current/prior seasonal minute means use neutral zero with explicit player missing counts. No opportunity, injury or lineup inputs.',
        'validationStatus':'experimental; disabled; previously inspected historical holdout is not independent validation'}


def predict_many(model,rows,X):
    cols=[FEATURE_NAMES.index(n) for n in model['featureNames']]
    scaled=(X[:,cols]-np.array(model['mean']))/np.array(model['scale'])
    eta=np.column_stack([np.ones(len(rows)),scaled])@np.array(model['coefficients'])
    if model['formulation']!='role_direct':eta+=np.array([logit(r['independence']) for r in rows])
    raw=1/(1+np.exp(-np.clip(eta,-40,40)))
    return np.array([frechet(p,r['legs']) for p,r in zip(raw,rows)])


def predict(model,legs):
    reasons=support(legs,model['supportRestrictions']['targets'])
    if reasons:return {'modelId':MODEL_ID,'status':'unavailable','probability':None,'reasons':reasons}
    columns=[FEATURE_NAMES.index(n) for n in model['featureNames']];x=features(legs)[columns]
    x=(x-np.array(model['mean']))/np.array(model['scale']);eta=float(np.r_[1.,x]@np.array(model['coefficients']))
    if model['formulation']!='role_direct':eta+=logit(independence(legs))
    p=frechet(1/(1+math.exp(-max(-40,min(40,eta)))),legs)
    return {'modelId':MODEL_ID,'status':'available','probability':p,'reasons':[],
            'validationStatus':'retrospective research diagnostic, not an original prospective forecast'}


def save(path,model):
    Path(path).write_text(json.dumps(model,sort_keys=True,indent=2,allow_nan=False)+'\n')
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path,expected_hash=None):
    raw=Path(path).read_bytes()
    if expected_hash and hashlib.sha256(raw).hexdigest()!=expected_hash:raise ValueError('expanded_artifact_hash_mismatch')
    m=json.loads(raw)
    expected=STRUCTURE_NAMES if m.get('formulation')=='structure_offset' else FEATURE_NAMES
    if m.get('modelId')!=MODEL_ID or m.get('featureVersion')!=VERSION or m.get('featureNames')!=list(expected):raise ValueError('expanded_artifact_schema_mismatch')
    if len(m['coefficients'])!=len(expected)+1 or len(m['mean'])!=len(expected) or len(m['scale'])!=len(expected):raise ValueError('expanded_artifact_dimensions_mismatch')
    if not np.isfinite(np.array(m['coefficients']+m['mean']+m['scale'])).all() or min(m['scale'])<=0:raise ValueError('expanded_artifact_invalid_numeric_parameters')
    return m
