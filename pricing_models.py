"""Offline NumPy pricing models. JSON parameters only; never imported by inference."""
import math
from collections import Counter
from pricing_dataset import finite,FEATURE_SCHEMA

def weights(rows):
    n=Counter(r['gameId'] for r in rows)
    return [1/n[r['gameId']] for r in rows]

def fit(rows,kind,alpha=10):
    import numpy as np
    y=np.array([r['logDiscrepancy'] for r in rows]);w=np.array(weights(rows));mean=float(np.average(y,weights=w))
    model={'kind':kind,'featureSchema':FEATURE_SCHEMA,'global':mean,'support':{'books':sorted({r['book'] for r in rows}),'legCounts':sorted({r['legCount'] for r in rows})}}
    if kind=='independence':return {**model,'global':0}
    if kind in ('book-mean','book-leg-mean'):
        key=lambda r:r['book'] if kind=='book-mean' else r['book']+':'+str(r['legCount'])
        model['means']={k:float(np.average([r['logDiscrepancy'] for r in rows if key(r)==k],weights=[v for r,v in zip(rows,w) if key(r)==k])) for k in sorted({key(r) for r in rows})}
        return model
    keys=sorted(rows[0]['features']);raw=np.array([[r['features'].get(k) if finite(r['features'].get(k)) else np.nan for k in keys] for r in rows],dtype=float)
    med=np.array([np.median(c[np.isfinite(c)]) if np.isfinite(c).any() else 0 for c in raw.T]);missing=~np.isfinite(raw);x=np.where(missing,med,raw);center=np.average(x,axis=0,weights=w);scale=np.sqrt(np.average((x-center)**2,axis=0,weights=w));scale=np.where(scale>1e-8,scale,1);x=np.column_stack(((x-center)/scale,missing.astype(float)))
    model.update(keys=keys,median=med.tolist(),center=center.tolist(),scale=scale.tolist(),alpha=alpha)
    if kind=='ridge':
        z=np.column_stack((np.ones(len(x)),x));penalty=np.eye(z.shape[1])*alpha;penalty[0,0]=0
        model['coefficients']=np.linalg.solve(z.T@(w[:,None]*z)+penalty,z.T@(w*y)).tolist()
    elif kind=='tree':
        def node(indices,depth):
            target=y[indices];ws=w[indices];value=float(np.average(target,weights=ws));leaf={'value':value};best=None
            if depth>=2 or len(indices)<60 or len({rows[i]['gameId'] for i in indices})<20:return leaf
            base=float(np.sum(ws*(target-value)**2))
            for j in range(len(keys)):
                for cut in np.unique(np.quantile(x[indices,j],[.25,.5,.75])):
                    a=indices[x[indices,j]<=cut];b=indices[x[indices,j]>cut]
                    if min(len(a),len(b))<30 or min(len({rows[i]['gameId'] for i in a}),len({rows[i]['gameId'] for i in b}))<10:continue
                    loss=sum(float(np.sum(w[ix]*(y[ix]-np.average(y[ix],weights=w[ix]))**2)) for ix in (a,b))
                    if loss<base-1e-8 and (best is None or loss<best[0]):best=(loss,j,float(cut),a,b)
            if best:
                _,j,cut,a,b=best;leaf.update(feature=j,cut=cut,left=node(a,depth+1),right=node(b,depth+1))
            return leaf
        model['tree']=node(np.arange(len(rows)),0)
    else:raise ValueError('Unsupported model')
    return model

def predict(model,row):
    if row.get('featureSchema')!=model['featureSchema'] or not 2<=row.get('legCount',0)<=8 or row.get('book') not in model['support']['books'] or row['legCount'] not in model['support']['legCounts']:raise ValueError('Unsupported pricing structure/schema')
    kind=model['kind']
    if kind=='independence':return 0.
    if kind in ('book-mean','book-leg-mean'):
        key=row['book'] if kind=='book-mean' else row['book']+':'+str(row['legCount'])
        if key not in model['means']:raise ValueError('Unsupported book/leg group')
        return model['means'][key]
    values=[row['features'].get(k) for k in model['keys']];miss=[not finite(v) for v in values];x=[((model['median'][i] if miss[i] else v)-model['center'][i])/model['scale'][i] for i,v in enumerate(values)]+[float(v) for v in miss]
    if kind=='ridge':return model['coefficients'][0]+sum(a*b for a,b in zip(model['coefficients'][1:],x))
    node=model['tree']
    while 'feature' in node:node=node['left'] if x[node['feature']]<=node['cut'] else node['right']
    return node['value']

def metrics(rows,pred,interval=None):
    import numpy as np
    if not rows:return {'n':0}
    y=np.array([r['logDiscrepancy'] for r in rows]);p=np.array(pred);w=np.array(weights(rows));actual=np.array([r['actualPreBoostDecimal'] for r in rows]);estimated=np.array([r['individualProduct'] for r in rows])*np.exp(np.clip(p,-30,30));error=estimated-actual
    out={'n':len(rows),'games':len({r['gameId'] for r in rows}),'dates':len({r['gameDate'] for r in rows}),'maeLogOdds':float(np.average(abs(p-y),weights=w)),'medianAbsolutePercentageError':float(np.median(abs(error)/actual)*100),'maeDecimal':float(np.average(abs(error),weights=w)),'maeCashPayoutAt25':float(np.average(abs(error)*25,weights=w)),'intervalCoverage':float(np.average(abs(p-y)<=interval,weights=w)) if interval is not None else None,'intervalHalfWidthLog':interval,'nominalCoverage':.9 if interval is not None else None}
    return out

def grouped_difference(rows,first,second,seed=20261025,reps=500):
    """Paired date-cluster bootstrap; same sampled dates for both models."""
    import numpy as np
    groups={}
    for r,a,b,w in zip(rows,first,second,weights(rows)):groups.setdefault(r['gameDate'],[]).append((w,abs(a-r['logDiscrepancy'])-abs(b-r['logDiscrepancy'])))
    if len(groups)<8:return {'status':'insufficient-date-clusters','dates':len(groups)}
    pairs=np.array([(sum(w*d for w,d in v),sum(w for w,d in v)) for _,v in sorted(groups.items())]);rng=np.random.default_rng(seed);est=[]
    for _ in range(reps):
        sample=pairs[rng.integers(0,len(pairs),len(pairs))];est.append(float(sample[:,0].sum()/sample[:,1].sum()))
    return {'status':'descriptive-grouped-bootstrap','estimate':float(pairs[:,0].sum()/pairs[:,1].sum()),'ci95':np.quantile(est,[.025,.975]).tolist(),'dates':len(groups),'replicates':reps,'unit':'paired MAE log-odds difference; negative favors first'}

def breakdowns(rows,pred,interval=None):
    """Descriptive evaluation slices; overlapping groups are not extra samples."""
    dimensions={
        'sportsbook':lambda r:r['book'],
        'legCount':lambda r:str(r['legCount']),
        'samePlayer':lambda r:'yes' if r['features']['samePlayerPairs'] else 'no',
        'categoryCombination':lambda r:'+'.join(sorted({l['metric'] for l in r['legs']})),
        'complexity':lambda r:'same-player-or-logical-overlap' if r['features']['samePlayerPairs'] or r['features']['logicalPointsThrees'] else 'distinct-player',
        'individualOddsRange':lambda r:'mean-decimal<1.5' if math.exp(r['features']['logOddsMean'])<1.5 else 'mean-decimal1.5-2' if math.exp(r['features']['logOddsMean'])<2 else 'mean-decimal>=2',
        'marketFreshness':lambda r:'<=60s' if r['features']['maxPriceAgeSeconds']<=60 else '61-300s' if r['features']['maxPriceAgeSeconds']<=300 else '301-900s',
        'samplingOrigin':lambda r:r.get('sampleOrigin','legacy-unknown')}
    result=[]
    for name,key in dimensions.items():
        groups={}
        for r,p in zip(rows,pred):groups.setdefault(key(r),[]).append((r,p))
        for label,values in sorted(groups.items()):
            subset=[r for r,p in values];m=metrics(subset,[p for r,p in values],interval);result.append({'dimension':name,'group':label,**m,'inference':'Descriptive slice only; insufficient date clusters' if m.get('dates',0)<8 else 'Descriptive slice; paired overall CI is reported separately'})
    return result
