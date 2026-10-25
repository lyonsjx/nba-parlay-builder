"""Paired proper scores, calibration, and dependent-block uncertainty."""
from collections import defaultdict
from datetime import date,timedelta
import hashlib
import itertools
import math
import numpy as np

from joint_data import contract,relationship,stable_seed


def calibration(probabilities,outcomes,bins=10):
    p=np.asarray(probabilities,dtype=float);y=np.asarray(outcomes,dtype=float)
    if len(p)!=len(y) or not np.all(np.isfinite(p)) or np.any((p<0)|(p>1)) or np.any((y!=0)&(y!=1)):raise ValueError('Invalid calibration observations')
    output=[]
    for i in range(bins):
        mask=np.minimum(bins-1,(p*bins).astype(int))==i;n=int(mask.sum())
        output.append({'from':i/bins,'to':(i+1)/bins,'n':n,'predicted':float(p[mask].mean()) if n else None,'observed':float(y[mask].mean()) if n else None})
    return output


def score(probabilities,outcomes):
    p=np.asarray(probabilities,dtype=float);y=np.asarray(outcomes,dtype=float);table=calibration(p,y)
    if not len(p):return {'n':0,'brier':None,'logLoss':None,'predicted':None,'observed':None,'ece':None,'calibration':table}
    clipped=np.clip(p,1e-12,1-1e-12)
    return {'n':len(p),'brier':float(np.mean((p-y)**2)),'logLoss':float(np.mean(-(y*np.log(clipped)+(1-y)*np.log1p(-clipped)))),
        'predicted':float(p.mean()),'observed':float(y.mean()),'ece':sum(r['n']/len(p)*abs(r['predicted']-r['observed']) for r in table if r['n']),'calibration':table}


def week(day):
    d=date.fromisoformat(day);return d-timedelta(days=d.weekday())


def block_weights(dates,repetitions=1000,block_weeks=2,seed=20261022):
    weeks=[week(d) for d in dates];first=min(weeks);last=max(weeks);n=(last-first).days//7+1
    index=np.asarray([(w-first).days//7 for w in weeks]);rng=np.random.default_rng(seed)
    weights=np.zeros((repetitions,n),dtype=int)
    starts=rng.integers(0,n,size=(repetitions,math.ceil(n/block_weeks)))
    for r in range(repetitions):
        sequence=((starts[r,:,None]+np.arange(block_weeks))%n).ravel()[:n]
        weights[r]=np.bincount(sequence,minlength=n)
    return weights,index,n


def paired_interval(dates,values,repetitions=1000,block_weeks=2,seed=20261022):
    values=np.asarray(values,dtype=float)
    if not len(dates) or len({week(d) for d in dates})<6:return None
    W,index,n=block_weights(dates,repetitions,block_weeks,seed)
    totals=np.bincount(index,weights=values,minlength=n);counts=np.bincount(index,minlength=n)
    denominator=W@counts;estimates=(W@totals)[denominator>0]/denominator[denominator>0]
    return {'difference':float(values.mean()),'lower':float(np.quantile(estimates,.025)),'upper':float(np.quantile(estimates,.975)),
        'calendarWeeks':n,'weeksWithObservations':len({week(d) for d in dates}),'blockWeeks':block_weeks,'repetitions':repetitions,'seed':seed,
        'method':'paired circular moving blocks of calendar weeks; all shared dates/games/tickets retained together'}


def evaluation_groups(rows):
    groups={'Overall':list(range(len(rows)))}
    for i,row in enumerate(rows):
        legs=row['legs'];n=len(legs)
        keys=[f'Legs {n}',f'Same-game extras {n-len({l["gameId"] for l in legs})}',f'Same-player extras {n-len({l["playerId"] for l in legs})}']
        if n in (6,7):keys.append('Legs 6–7')
        keys.extend('Category '+category for category in row['samplingCategories'])
        keys.extend(f'Minimum {int(floor*100)}%' for floor in row['selectionFloors'])
        for key in keys:groups.setdefault(key,[]).append(i)
    return groups


def evaluate(rows,predictions,settings):
    if any(row['outcome'] is None for row in rows):raise ValueError('Ungradable tickets cannot enter scores')
    y=np.asarray([r['outcome'] for r in rows]);base=np.asarray(predictions['independence-baseline-v1']);result={}
    for group,indices in evaluation_groups(rows).items():
        take=np.asarray(indices,dtype=int);dates=[rows[i]['date'] for i in indices];models={}
        for model,values in predictions.items():
            p=np.asarray(values)[take];s=score(p,y[take])
            if model!='independence-baseline-v1':
                brier=(p-y[take])**2-(base[take]-y[take])**2
                loss=-(y[take]*np.log(np.clip(p,1e-12,1))+(1-y[take])*np.log(np.clip(1-p,1e-12,1)))
                base_loss=-(y[take]*np.log(np.clip(base[take],1e-12,1))+(1-y[take])*np.log(np.clip(1-base[take],1e-12,1)))
                args={'repetitions':settings['bootstrapRepetitions'],'block_weeks':settings['bootstrapBlockWeeks'],'seed':stable_seed(settings['seed'],group)}
                s['brierDifferenceVsIndependence']=paired_interval(dates,brier,**args)
                s['logLossDifferenceVsIndependence']=paired_interval(dates,loss-base_loss,**args)
                s['absoluteBrierImprovement']=float(-brier.mean())
                s['relativeBrierImprovement']=float(-brier.mean()/np.mean((base[take]-y[take])**2)) if np.mean((base[take]-y[take])**2)>0 else None
            models[model]=s
        result[group]=models
    return result


def pair_statistics(cells):
    a=np.asarray(cells,dtype=float)+.5;n=a.sum()
    p_a=(a[2]+a[3])/n;p_b=(a[1]+a[3])/n;p_ab=a[3]/n
    return {'pA':float(p_a),'pB':float(p_b),'pAB':float(p_ab),'independentMarginalProduct':float(p_a*p_b),
        'lift':float(p_ab/(p_a*p_b)),'pBgivenA':float(a[3]/(a[2]+a[3])),'association':float(p_ab-p_a*p_b)}


def dependency_analysis(rows,season,settings):
    groups={};seen=set()
    for row in rows:
        for (i,a),(j,b) in itertools.combinations(enumerate(row['legs']),2):
            ya,yb=row['legOutcomes'][i],row['legOutcomes'][j]
            if ya is None or yb is None:continue
            if (a['metric'],contract(a))>(b['metric'],contract(b)):a,b,ya,yb=b,a,yb,ya
            identity=hashlib.sha256(repr((contract(a),contract(b))).encode()).digest()[:16]
            if identity in seen:continue
            seen.add(identity);relation=relationship(a,b);pair=a['metric']+' / '+b['metric']
            pmin=min(a['probability'],b['probability']);probability='60–69%' if pmin<.7 else '70–79%' if pmin<.8 else '80–95%'
            ratio=(a['relativeDifficulty']+b['relativeDifficulty'])/2;difficulty='<0.75 × recent mean' if ratio<.75 else '0.75–1 × recent mean' if ratio<=1 else '>1 × recent mean'
            minutes=min(a['recentMinutes'],b['recentMinutes']);minutes_group='20–24' if minutes<25 else '25–31' if minutes<32 else '32+'
            usage=[a.get('opportunitiesPerMinute'),b.get('opportunitiesPerMinute')]
            usage_group='unknown' if any(v is None for v in usage) else '<0.5 per minute' if np.mean(usage)<.5 else '0.5+ per minute'
            keys=[(relation,'All','All'),(relation,'Stat pair',pair),(relation,'Minimum probability',probability),
                (relation,'Threshold difficulty',difficulty),(relation,'Earlier minutes',minutes_group),(relation,'Earlier opportunity proxy',usage_group)]
            for key in keys:
                if key not in groups:groups[key]={'cells':np.zeros(4,dtype=int),'modelSum':np.zeros(3),'weeks':defaultdict(lambda:np.zeros(4,dtype=int)),'dates':set(),'games':set(),'players':set()}
                g=groups[key];cell=int(ya)*2+int(yb);g['cells'][cell]+=1;g['weeks'][week(row['date']).isoformat()][cell]+=1
                g['modelSum']+=np.asarray([a['probability'],b['probability'],a['probability']*b['probability']])
                g['dates'].add(row['date']);g['games'].update((a['gameId'],b['gameId']));g['players'].update((a['playerId'],b['playerId']))
    output=[]
    for (relation,dimension,label),g in sorted(groups.items()):
        stats=pair_statistics(g['cells']);n=int(g['cells'].sum());interval=None;classification='insufficient support'
        if n>=100 and len(g['dates'])>=10 and len(g['weeks'])>=6:
            week_dates=sorted(g['weeks']);W,index,nweeks=block_weights(week_dates,settings['bootstrapRepetitions'],settings['bootstrapBlockWeeks'],stable_seed(settings['seed'],relation,dimension,label))
            counts=np.zeros((nweeks,4))
            for key,i in zip(week_dates,index):counts[i]+=g['weeks'][key]
            cells=W@counts+.5;den=cells.sum(axis=1);pa=(cells[:,2]+cells[:,3])/den;pb=(cells[:,1]+cells[:,3])/den;pab=cells[:,3]/den
            delta=pab-pa*pb;low,high=np.quantile(delta,[.025,.975]);lift=pab/(pa*pb)
            interval={'associationLower':float(low),'associationUpper':float(high),'liftLower':float(np.quantile(lift,.025)),'liftUpper':float(np.quantile(lift,.975))}
            classification='positive' if low>.01 else 'negative' if high<-.01 else 'negligible at ±1 pp' if low>=-.01 and high<=.01 else 'uncertain'
        output.append({'season':season,'relationship':relation,'dimension':dimension,'group':label,'pairs':n,'dates':len(g['dates']),'games':len(g['games']),'players':len(g['players']),
            **stats,'meanModelProbabilityA':float(g['modelSum'][0]/n),'meanModelProbabilityB':float(g['modelSum'][1]/n),
            'meanModelProduct':float(g['modelSum'][2]/n),
            **(interval or {'associationLower':None,'associationUpper':None,'liftLower':None,'liftUpper':None}),'classification':classification,
            'smoothing':'Jeffreys Dirichlet(0.5,0.5,0.5,0.5); uncertainty by two-week blocks'})
    return output,{'distinctGradedPairs':len(seen),'groups':len(groups)}
