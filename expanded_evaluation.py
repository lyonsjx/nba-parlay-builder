"""Same-ticket paired proper scores with temporal and player-cluster checks."""
from collections import defaultdict
import math
import numpy as np
from joint_evaluation import score,paired_interval
from joint_data import stable_seed

BASE='independence-baseline-v1';OLD='historical-dependency-v1';NEW='historical-dependency-expanded-v1'


def overlap_component_count(rows):
    """Cross-season repeated players can connect almost the entire NBA.

    Report the exact overlap components rather than claiming temporal blocks
    remove every source of repeated-player dependence.
    """
    parent={}
    def find(x):
        parent.setdefault(x,x)
        if parent[x]!=x:parent[x]=find(parent[x])
        return parent[x]
    for r in rows:
        ps=sorted({'date:'+r['date']}|{'player:'+str(l['playerId']) for l in r['legs']}|{'game:'+str(l['gameId']) for l in r['legs']})
        if not ps:continue
        a=find(ps[0])
        for p in ps[1:]:
            b=find(p)
            if a!=b:parent[b]=a
    return len({find(p) for p in parent})


def players_interval(rows,differences,repetitions=1000,seed=20261022):
    # A fractional multiple-membership player-cluster sensitivity. Each ticket's
    # paired loss is allocated equally to its unique players before clustering.
    groups=defaultdict(lambda:[0.,0.])
    for row,d in zip(rows,differences):
        players={str(l['playerId']) for l in row['legs']};w=1/len(players)
        for p in players:groups[p][0]+=d*w;groups[p][1]+=w
    if len(groups)<30:return None
    a=np.array([groups[p] for p in sorted(groups)]);rng=np.random.default_rng(seed)
    draw=rng.integers(0,len(a),(repetitions,len(a)));values=a[draw].sum(axis=1);estimates=values[:,0]/values[:,1]
    return {'difference':float(np.mean(differences)),'lower':float(np.quantile(estimates,.025)),'upper':float(np.quantile(estimates,.975)),
        'players':len(a),'method':'fractional multiple-membership player-cluster sensitivity; approximate, not independent ticket resampling'}


def comparison(rows,a,b,settings,label):
    y=np.array([r['outcome'] for r in rows]);a=np.array(a);b=np.array(b)
    def loss(p):
        p=np.clip(p,1e-12,1-1e-12);return -(y*np.log(p)+(1-y)*np.log1p(-p))
    differences={'brier':(b-y)**2-(a-y)**2,'logLoss':loss(b)-loss(a)}
    output={'n':len(rows),'dates':len({r['date'] for r in rows}),'games':len({l['gameId'] for r in rows for l in r['legs']}),
            'players':len({l['playerId'] for r in rows for l in r['legs']}),'metrics':{}}
    for metric,d in differences.items():
        reference=float(np.mean((a-y)**2)) if metric=='brier' else float(np.mean(loss(a)))
        seed=stable_seed(settings['seed'],label,metric)
        interval=paired_interval([r['date'] for r in rows],d,repetitions=settings['bootstrapRepetitions'],block_weeks=settings['bootstrapBlockWeeks'],seed=seed) if rows else None
        sensitivity=paired_interval([r['date'] for r in rows],d,repetitions=settings['bootstrapRepetitions'],block_weeks=settings['sensitivityBlockWeeks'],seed=seed) if rows else None
        player=players_interval(rows,d,settings['bootstrapRepetitions'],seed)
        output['metrics'][metric]={'difference':float(d.mean()) if len(d) else None,'absoluteImprovement':float(-d.mean()) if len(d) else None,
             'relativeImprovement':float(-d.mean()/reference) if len(d) and reference>0 else None,
             'twoWeekInterval':interval,'fourWeekInterval':sensitivity,'playerClusterSensitivity':player,
             'allApproximateIntervalsBelowZero':bool(interval and sensitivity and player and max(interval['upper'],sensitivity['upper'],player['upper'])<0)}
    output['interpretation']='Paired same-ticket losses. Temporal and player intervals are approximate and conditional on the fitted model; no multiplicity correction.'
    return output


def evaluate(rows,predictions,settings,legacy=False):
    masks={'A original-supported':[i for i,r in enumerate(rows) if r['originalSupported']],
        'B previously-excluded':[i for i,r in enumerate(rows) if not r['originalSupported']],
        'C combined':list(range(len(rows))),'D live-like':[i for i,r in enumerate(rows) if r['liveLike']]}
    if legacy:masks={'Original comparable holdout':list(range(len(rows)))}
    for n in range(2,9):masks['Legs '+str(n)]=[i for i,r in enumerate(rows) if len(r['legs'])==n]
    for n in (6,7):
        masks[f'B previously-excluded / {n} legs']=[i for i,r in enumerate(rows) if not r['originalSupported'] and len(r['legs'])==n]
        masks[f'D live-like / {n} legs']=[i for i,r in enumerate(rows) if r['liveLike'] and len(r['legs'])==n]
    for cat in sorted({c for r in rows for c in r['historyCategories']}):masks['History '+cat]=[i for i,r in enumerate(rows) if cat in r['historyCategories']]
    for cat in sorted({c for r in rows for c in r['samplingCategories']}):masks['Construction '+cat]=[i for i,r in enumerate(rows) if cat in r['samplingCategories']]
    output={}
    for label,indices in masks.items():
        selected=[rows[i] for i in indices];y=[r['outcome'] for r in selected]
        scores={};available={}
        for name,values in predictions.items():
            if any(values[i] is None for i in indices):continue
            ps=[values[i] for i in indices];available[name]=ps;scores[name]=score(ps,y)
        comps={}
        if BASE in available and NEW in available:comps['expandedMinusIndependence']=comparison(selected,available[BASE],available[NEW],settings,label)
        if OLD in available and NEW in available:comps['expandedMinusOriginal']=comparison(selected,available[OLD],available[NEW],settings,label+'old')
        output[label]={'tickets':len(indices),'dates':len({r['date'] for r in selected}),'games':len({l['gameId'] for r in selected for l in r['legs']}),
            'strictOverlapComponents':overlap_component_count(selected),
            'strictOverlapInference':'Not estimable when shared player/game/date graph has fewer than six components; approximate temporal/player sensitivities are separate.',
            'scores':scores,'comparisons':comps}
    return output
