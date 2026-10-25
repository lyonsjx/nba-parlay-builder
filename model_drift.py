"""Research-only drift diagnostics. No training or activation interfaces."""
from datetime import timedelta,date
import math,numpy as np
from model_health_metrics import performance,block_rows,day
from shadow_pilot_evaluation import overlap_blocks
POLICY='overlap-block-drift-v1'
MARGINS={'brier':.01,'logLoss':.02,'calibration':.05}
MIN_BLOCKS=12

def overlap_labels(rows):
    """Game-date components unioned by shared players/games across both windows.

    Do not pre-bucket 7/14/30-day windows into fourteen-day buckets: that
    would make their minimum block requirement mathematically unreachable.
    The existing joint-model intervals keep their stricter two-week policy.
    """
    parent={};seen={}
    def find(k):
        parent.setdefault(k,k)
        if parent[k]!=k:parent[k]=find(parent[k])
        return parent[k]
    for r in rows:
        a=find(r['id'])
        tokens={('date',day(l['startsAt'])) for l in r['legs']}|{('game',l['gameId']) for l in r['legs']}|{('player',str(l['playerId'])) for l in r['legs']}
        for token in tokens:
            if token in seen:
                b=find(seen[token]);a=find(a)
                if a!=b:parent[b]=a
            seen[token]=a
    return {r['id']:find(r['id']) for r in rows}

def losses(r):
    p=min(1-1e-12,max(1e-12,r['p']));y=r['y']
    return [(p-y)**2,-y*math.log(p)-(1-y)*math.log1p(-p),p-y]
def distribution_shift(recent,reference,key='p',bins=None):
    a=[r.get(key) for r in recent if r.get(key) is not None];b=[r.get(key) for r in reference if r.get(key) is not None]
    if not a or not b:return {'psi':None,'status':'missing data','recent':len(a),'reference':len(b)}
    if bins is not None:
        aa=np.histogram(a,bins=bins)[0];bb=np.histogram(b,bins=bins)[0]
    else:
        keys=sorted(set(map(str,a+b)));aa=np.array([sum(str(x)==k for x in a) for k in keys]);bb=np.array([sum(str(x)==k for x in b) for k in keys])
    x=(aa+.5)/(len(a)+.5*len(aa));y=(bb+.5)/(len(b)+.5*len(bb));psi=float(np.sum((x-y)*np.log(x/y)))
    return {'psi':psi,'status':'descriptive shift; not a significance test','recent':len(a),'reference':len(b),'bins':'fixed before outcomes','missingRecent':len(recent)-len(a),'missingReference':len(reference)-len(b)}
def comparison(recent,reference,labels=None,repetitions=1000):
    allrows=recent+reference;labels=labels or overlap_labels(allrows);a=performance(recent,labels);b=performance(reference,labels)
    intervals={k:{'difference':None,'lower':None,'upper':None} for k in MARGINS};blocks=len(set(labels.values()))
    ready=len(recent)>=30 and len(reference)>=30 and a['blocks']>=MIN_BLOCKS and b['blocks']>=MIN_BLOCKS
    shifts={k:distribution_shift(recent,reference,k,np.linspace(0,1,11) if k=='p' else None) for k in ['p','roleChanged','teamChanged','currentGamesBand','priorWeightBand','metric','sampling','coverage']}
    for name in sorted({name for r in allrows for name in r.get('features',{})}):
        shifts['Frozen feature: '+name]=distribution_shift([{**r,'design':r.get('features',{}).get(name)} for r in recent],[{**r,'design':r.get('features',{}).get(name)} for r in reference],'design',[-math.inf,-2,-1,0,1,2,math.inf])
    if recent and reference:
        for k in ['brier','logLoss']:intervals[k]['difference']=a[k]-b[k]
        intervals['calibration']['difference']=abs(a['predicted']-a['observed'])-abs(b['predicted']-b['observed'])
    if ready:
        keys=sorted(set(labels.values()));indices={k:i for i,k in enumerate(keys)};totals=np.zeros((2,len(keys),4))
        for which,rows in enumerate((recent,reference)):
            for r in rows:
                i=indices[labels[r['id']]];totals[which,i,:3]+=losses(r);totals[which,i,3]+=1
        rng=np.random.default_rng(20261023);draws=rng.integers(0,len(keys),(repetitions,len(keys)));sums=totals[:,draws].sum(axis=2);valid=(sums[0,:,3]>0)&(sums[1,:,3]>0);v=sums[:,:,:3]/np.maximum(sums[:,:,3,None],1)
        differences=v[0]-v[1];differences[:,2]=np.abs(v[0,:,2])-np.abs(v[1,:,2])
        # Three predeclared deterioration endpoints; Bonferroni one-sided alpha .05/3.
        for i,k in enumerate(MARGINS):intervals[k].update(lower=float(np.quantile(differences[valid,i],.05/3)),upper=float(np.quantile(differences[valid,i],1-.05/3)))
    strong=ready and any(v['lower'] is not None and v['lower']>MARGINS[k] for k,v in intervals.items())
    possible=any(v['difference'] is not None and v['difference']>MARGINS[k] for k,v in intervals.items()) or any((v['psi'] or 0)>.2 for v in shifts.values())
    watch=possible and a['dates']>=12 and b['dates']>=12 and len(recent)>=30 and len(reference)>=30
    status='Drift detected' if strong else 'Watch' if watch else 'Healthy' if ready else 'Insufficient evidence'
    return {'policy':POLICY,'status':status,'recent':a,'reference':b,'independentBlocks':blocks,'intervals':intervals,'featureShift':shifts,'enoughIndependentEvidence':ready,'method':'Shared-player/game/date components resampled jointly across both disjoint time windows; three predeclared one-sided deterioration tests, family alpha .05. No IID ticket bootstrap.','requirements':{'minimumPerWindow':30,'minimumBlocksPerWindow':MIN_BLOCKS,'materialMargins':MARGINS,'rationale':'30 records is the inherited score floor; 12 distinct overlap blocks is a conservative operational floor for unstable cluster-bootstrap tails, not a power guarantee. Material margins are explicit investigation tolerances, not fitted cutoffs. Intervals must exceed the margin; repeated tickets cannot manufacture blocks.'},'limitations':'A comparison is descriptive under selection/composition changes. Shared NBA players can merge an entire season into one component, preventing any strong alert. Repeated monitoring is exploratory, not a sequential confirmatory test.'}
def windows(rows,as_of,historical=None):
    end=date.fromisoformat(as_of);season=date(end.year if end.month>=10 else end.year-1,10,1)
    out={}
    for days in (7,14,30):
        start=end-timedelta(days=days-1);refstart=start-timedelta(days=days)
        recent=[r for r in rows if start<=date.fromisoformat(r['date'])<=end];reference=[r for r in rows if refstart<=date.fromisoformat(r['date'])<start]
        labels=overlap_labels(recent+reference);out[str(days)+'d']=comparison(recent,reference,labels)
    current=[r for r in rows if season<=date.fromisoformat(r['date'])<=end]
    out['season']={'status':'Insufficient evidence','recent':performance(current,overlap_blocks(block_rows(current))),'reference':historical,'note':'Historical synthetic and selected prospective cohorts differ; historical scores are context only and cannot establish prospective drift. Rolling prior-window comparisons provide the operational alerts.'}
    return out
