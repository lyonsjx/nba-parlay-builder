"""Research-only broad-support minutes model; frozen v1 is never modified."""
from collections import defaultdict, Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import numpy as np
from backtest import TARGETS as ALL_TARGETS
from recommendations import posterior_parameters, role_context
from minutes_challenger import FEATURES as V1_FEATURES, vector as v1_vector
from probability_repair_data import archives, digest
from probability_repair import ROOT, write

MODEL_ID='minutes-role-coverage-v2'
POLICY=ROOT/'docs/minutes-support-v2.json'
FEATURES=tuple(V1_FEATURES)+('log_history_n','no_prior','low_recent_minutes','short_history')
TARGETS={m:ALL_TARGETS[m] for m in ('PTS','REB','AST','FG3M')}
SOURCES=('minutes_support.py','minutes_challenger.py','recommendations.py','backtest.py','probability_repair_data.py')


def context(current, prior, day, team, metric):
    cur=sorted(current,key=lambda g:(g['date'],str(g['id'])),reverse=True)
    old=sorted(prior,key=lambda g:(g['date'],str(g['id'])),reverse=True)
    history=cur+old
    if metric not in TARGETS or not history: raise ValueError('no_earlier_history_or_unsupported_stat')
    if any(g['date']>=day for g in history): raise ValueError('same_day_or_future_history')
    if len({str(g['id']) for g in history})!=len(history): raise ValueError('duplicate_history')
    if any(not isinstance(g.get('MIN'),(int,float)) or not math.isfinite(g['MIN']) or g['MIN']<=0
           or any(not isinstance(g.get(m),(int,float)) or not math.isfinite(g[m]) or g[m]<0 for m in TARGETS)
           for g in history): raise ValueError('invalid_history_values')
    recent=[]
    for g in history:
        if g['team']!=team:break
        recent.append(g)
        if len(recent)==10:break
    if not recent:raise ValueError('no_current_team_history')
    role=role_context(cur,old,team);_,_,strength=posterior_parameters(0,len(cur),0,len(old),role['roleChanged'])
    wprior=strength/len(old) if old else 0
    minutes=sum(g['MIN'] for g in cur)+wprior*sum(g['MIN'] for g in old)
    exposure=len(cur)+strength
    if minutes<=0 or exposure<=0:raise ValueError('no_reference_minutes')
    ref=minutes/exposure;stat=sum(g[metric] for g in cur)+wprior*sum(g[metric] for g in old)
    weights=[.85**i for i in range(len(recent))];weight=sum(weights)
    projected=sum(w*g['MIN'] for w,g in zip(weights,recent))/weight
    variance=sum(w*(g['MIN']-projected)**2 for w,g in zip(weights,recent))/weight
    rate=(sum(w*g[metric] for w,g in zip(weights,recent))+.5)/(sum(w*g['MIN'] for w,g in zip(weights,recent))+1)
    reference_rate=(stat+.5)/(minutes+1)
    five=sum(g['MIN'] for g in recent[:5])/len(recent[:5]);ten=sum(g['MIN'] for g in recent)/len(recent)
    clip=lambda v,a,b:max(a,min(b,v))
    values=[clip(math.log(projected/ref),-1.5,1.5),clip(math.sqrt(variance)/projected,0,1.5),len(recent)/10,
            clip(math.log(rate/reference_rate),-2,2),len(cur)/(len(cur)+20),
            float(role['teamChanged'] or role['currentTeamChanged']),clip(math.log(five/ten),-1,1)]
    mean10=sum(g['MIN'] for g in history[:10])/min(10,len(history))
    return {'available':True,'values':values,'extra':[math.log1p(len(history)),float(not old),float(mean10<20),float(len(history)<10)],
            'historyN':len(history),'teamN':len(recent),'currentN':len(cur),'recentMeanMinutes':mean10,
            'projectedMinutes':projected,'through':max(g['date'] for g in history),
            'v1Supported':len(history)>=10 and mean10>=20 and len(recent)>=3}


def vector(p, metric, ctx):
    if not math.isfinite(p) or not 0<p<1:raise ValueError('invalid_probability')
    return v1_vector(p,metric,ctx)+ctx['extra']


def probabilities(model, X):
    if model['features']!=list(FEATURES) or not .1<=model['coefficients'][0]<=3:
        raise ValueError('invalid_model_schema_or_monotonicity')
    z=(np.asarray(X)-np.asarray(model['means']))/np.asarray(model['scales'])@np.asarray(model['coefficients'])
    return 1/(1+np.exp(-np.clip(z,-35,35)))


def prediction(model, p, metric, current, prior, day, team):
    ctx=context(current,prior,day,team,metric); x=vector(p,metric,ctx)
    return {'probability':float(probabilities(model,[x])[0]),'context':ctx,'features':x}


def build(logs, prior):
    timeline=defaultdict(list);past=defaultdict(list);counts=defaultdict(lambda:Counter())
    for pid,gs in logs.items():
        for g in gs:timeline[g['date']].append((pid,g))
    oldcounts={pid:{(m,t):sum(g[m]>=t for g in gs) for m,ts in TARGETS.items() for t in ts} for pid,gs in prior.items()}
    nmax=sum(len(v) for v in TARGETS.values())*sum(len(v) for v in timeline.values())
    if nmax>2_000_000:raise ValueError('resource_bound')
    X=np.empty((nmax,len(FEATURES)));y=np.empty(nmax);p=np.empty(nmax);w=np.empty(nmax)
    fields={'date':'U10','game':'U16','player':'U16','metric':'U5','target':'i2','representative':'bool',
            'shortHistory':'bool','lowMinutes':'bool','shortTeam':'bool','early':'bool','v1Supported':'bool'}
    meta={k:np.empty(nmax,dtype=v) for k,v in fields.items()};i=0;excluded=Counter();seen=set()
    for day,entries in sorted(timeline.items()):
        for pid,g in sorted(entries,key=lambda v:(v[1]['id'],v[0])):
            if (pid,g['id']) in seen:raise ValueError('duplicate_target_game')
            seen.add((pid,g['id']));cur=past[pid];old=prior.get(pid,[]);role=role_context(cur,old,g['team'])
            for metric,targets in TARGETS.items():
                try:ctx=context(cur,old,day,g['team'],metric)
                except ValueError as e:
                    if str(e) not in ('no_earlier_history_or_unsupported_stat','no_current_team_history'):raise
                    excluded[str(e)]+=1;continue
                start=i
                for target in targets:
                    a,b,_=posterior_parameters(counts[pid][metric,target],len(cur),oldcounts.get(pid,{}).get((metric,target),0),len(old),role['roleChanged'])
                    p[i]=a/(a+b);X[i]=vector(p[i],metric,ctx);y[i]=g[metric]>=target;w[i]=1/(4*len(targets))
                    values={'date':day,'game':g['id'],'player':pid,'metric':metric,'target':target,'representative':False,
                            'shortHistory':ctx['historyN']<10,'lowMinutes':ctx['recentMeanMinutes']<20,
                            'shortTeam':ctx['teamN']<3,'early':len(cur)<20,'v1Supported':ctx['v1Supported']}
                    for k,v in values.items():meta[k][i]=v
                    i+=1
                meta['representative'][start+int(np.argmin(abs(p[start:i]-.8)))]=True
        # All appearances on a date become history together, after that date's forecasts.
        for pid,g in entries:
            past[pid].insert(0,g)
            for m,ts in TARGETS.items():
                for t in ts:counts[pid][m,t]+=g[m]>=t
    return {'X':X[:i],'y':y[:i],'p':p[:i],'w':w[:i],**{k:v[:i] for k,v in meta.items()}},dict(excluded)


def fit(data):
    raw=data['X'];y=data['y'];w=data['w'];means=np.zeros(raw.shape[1]);scales=np.ones(raw.shape[1])
    means[5:]=np.average(raw[:,5:],axis=0,weights=w)
    scales[5:]=np.maximum(.05,np.sqrt(np.average((raw[:,5:]-means[5:])**2,axis=0,weights=w)))
    X=(raw-means)/scales;coef=np.zeros(X.shape[1]);coef[0]=1;center=coef.copy();ridge=5.
    loss=lambda b:float(w@(np.logaddexp(0,X@b)-y*(X@b))+.5*ridge*np.sum((b-center)**2))
    for iteration in range(35):
        p=1/(1+np.exp(-np.clip(X@coef,-35,35)));grad=X.T@(w*(p-y))+ridge*(coef-center)
        H=X.T@((w*p*(1-p))[:,None]*X)+ridge*np.eye(X.shape[1]);step=np.linalg.solve(H,grad);old=loss(coef)
        for j in range(25):
            candidate=coef-step*(.5**j);candidate[0]=np.clip(candidate[0],.1,3)
            if loss(candidate)<=old+1e-9:break
        else:raise ValueError('line_search_failed')
        if np.max(abs(candidate-coef))<1e-8:coef=candidate;break
        coef=candidate
    else:raise ValueError('fit_not_converged')
    return {'modelId':MODEL_ID,'features':list(FEATURES),'coefficients':coef.tolist(),'means':means.tolist(),
            'scales':scales.tolist(),'iterations':iteration+1,'trainingRows':len(y),'productionActive':False}


def train(output):
    output=Path(output).resolve()
    if not output.is_relative_to(ROOT/'reports/probability-repair'):raise ValueError('research_output_required')
    output.mkdir(parents=True)
    plan={'at':datetime.now(timezone.utc).isoformat(),'policy':json.loads(POLICY.read_text()),
          'policySha256':digest(POLICY),'sources':{f:digest(ROOT/f) for f in SOURCES}}
    write(output/'plan.json',plan)
    logs,inventory=archives(ROOT);data,excluded=build(logs['2024-25'],logs['2023-24'])
    model=fit(data);model.update(plan=plan,trainingInventory={s:inventory[s] for s in ('2023-24','2024-25')},excluded=excluded)
    write(output/'artifact.json',model)
    write(output/'freeze.json',{'at':datetime.now(timezone.utc).isoformat(),'artifactSha256':digest(output/'artifact.json'),'promotionAllowed':False})
    return {'rows':len(data['y']),'representatives':int(data['representative'].sum()),'excluded':excluded}


def load(folder):
    folder=Path(folder);m=json.loads((folder/'artifact.json').read_text());f=json.loads((folder/'freeze.json').read_text())
    if digest(folder/'artifact.json')!=f['artifactSha256'] or digest(POLICY)!=m['plan']['policySha256']:
        raise ValueError('changed_artifact_or_policy')
    if any(digest(ROOT/name)!=h for name,h in m['plan']['sources'].items()):raise ValueError('changed_model_source')
    return m,f
