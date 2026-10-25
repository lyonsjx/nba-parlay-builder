"""Paired individual scores with grouped temporal/player uncertainty."""
from datetime import date,timedelta
import numpy as np
from joint_evaluation import score,paired_interval

SEED=20261024

def take(data,mask):return {k:v[mask] for k,v in data.items()}
def logloss(p,y):
    p=np.clip(p,1e-12,1-1e-12);return -(y*np.log(p)+(1-y)*np.log1p(-p))
def grouped_interval(labels,values,minimum=30,repetitions=2000):
    unique,index=np.unique(labels,return_inverse=True)
    if len(unique)<minimum:return None
    sums=np.bincount(index,weights=values);counts=np.bincount(index)
    rng=np.random.default_rng(SEED);draw=rng.integers(0,len(unique),size=(repetitions,len(unique)))
    estimates=sums[draw].sum(axis=1)/counts[draw].sum(axis=1)
    return {'difference':float(np.mean(values)),'lower':float(np.quantile(estimates,.025)),
            'upper':float(np.quantile(estimates,.975)),'groups':len(unique),'repetitions':repetitions,'seed':SEED,
            'method':'paired player-cluster bootstrap sensitivity; retains all thresholds/dates for a resampled player; does not retain opponent/date dependence'}

def overlap_count(data):
    parent={}
    def find(x):
        parent.setdefault(x,x)
        root=x
        while parent[root]!=root:root=parent[root]
        while parent[x]!=x:next_x=parent[x];parent[x]=root;x=next_x
        return root
    for p,g,d in set(zip(data['player'],data['game'],data['date'])):
        a=find('p'+p)
        for b in ('g'+g,'d'+d):parent[find(b)]=a
    return len({find(p) for p in parent})

def compare(data,candidate,reference):
    y=data['y'];deltas={'brier':(candidate-y)**2-(reference-y)**2,'logLoss':logloss(candidate,y)-logloss(reference,y)}
    out={'n':len(y),'players':len(set(data['player'])),'games':len(set(data['game'])),'dates':len(set(data['date'])),'strictOverlapComponents':overlap_count(data),'metrics':{}}
    for k,d in deltas.items():
        intervals={f'{weeks}Week':paired_interval(data['date'].tolist(),d,repetitions=2000,block_weeks=weeks,seed=SEED) for weeks in (2,4)}
        intervals['playerCluster']=grouped_interval(data['player'],d)
        out['metrics'][k]={'difference':float(d.mean()) if len(d) else None,**intervals,
                          'allApproximateUpperBoundsBelowZero':all(v is not None and v['upper']<0 for v in intervals.values())}
    out['strictOverlapInterval']=None
    out['strictOverlapNote']='No independence claim: shared player/game/date graph forms too few components; temporal/player intervals are approximate conditional sensitivities. No model refit in bootstrap; no multiplicity correction.'
    return out

def masks(data):
    p=data['p'];rep=data['representative']
    out={'representative_all':rep,'representative_70_90':rep&(p>=.7)&(p<.9),
         'all_grid_descriptive':np.ones(len(p),bool),'all_grid_70_90_descriptive':(p>=.7)&(p<.9),
         'representative_first20':rep&(data['currentN']<20),'representative_later':rep&(data['currentN']>=20)}
    for lo,hi in ((0,.5),(.5,.7),(.7,.75),(.75,.8),(.8,.85),(.85,.9),(.9,1.000000001)):
        out[f'baseline_range_{lo:.2f}_{min(hi,1):.2f}']=rep&(p>=lo)&(p<hi)
    return out

def evaluate(data,predictions):
    output={};all_masks=masks(data)
    for group,mask in all_masks.items():
        selected=take(data,mask);y=selected['y']
        scores={name:score(p[mask],y) for name,p in predictions.items()}
        result={'scores':scores,'contracts':len(y),'players':len(set(selected['player'])),'games':len(set(selected['game'])),'dates':len(set(selected['date']))}
        if group in ('representative_all','representative_70_90'):
            result['comparisons']={}
            for name,p in predictions.items():
                if name=='bayesian':continue
                result['comparisons'][name]={'vsBayesian':compare(selected,p[mask],predictions['bayesian'][mask])}
                if name!='calibration':result['comparisons'][name]['vsCalibration']=compare(selected,p[mask],predictions['calibration'][mask])
        output[group]=result
    # Model-selected ranges are descriptive; different models select different rows.
    output['model_defined_70_90_descriptive']={name:score(p[(p>=.7)&(p<.9)&data['representative']],data['y'][(p>=.7)&(p<.9)&data['representative']]) for name,p in predictions.items()}
    return output
