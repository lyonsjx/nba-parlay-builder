"""Fixed-policy chronological benchmark. Never downloads data or tunes on evaluation."""
from pathlib import Path
from collections import defaultdict,Counter
from datetime import date,timedelta
import sys,json,gzip,hashlib,math,time
import numpy as np
from backtest import load_season,previous_season,Scores,phase
from recommendations import posterior_parameters,role_context
from minutes_challenger import MODEL_ID,FEATURES,context,vector,sha
ROOT=Path(__file__).resolve().parent;OUT=ROOT/'reports/minutes-role-challenger-20261023';POLICY=json.loads((OUT/'policy.json').read_text());TARGETS=POLICY['targets']
def write(path,data):Path(path).write_text(json.dumps(data,indent=2,allow_nan=False)+'\n')
def collect(season):
    for s in [season,previous_season(season)]:
        if not (ROOT/f'data/backtests/nba_{s}_Regular_Season.json.gz').is_file():raise ValueError('Missing existing archive; ingestion is forbidden in this study')
    logs,info=load_season(season);prior,old_info=load_season(previous_season(season));timeline=defaultdict(list)
    for pid,gs in logs.items():
        for g in gs:timeline[g['date']].append((pid,g))
    past=defaultdict(list);counts=defaultdict(lambda:defaultdict(int));oldcounts={pid:{(m,t):sum(g[m]>=t for g in gs) for m,ts in TARGETS.items() for t in ts} for pid,gs in prior.items()}
    X=[];Y=[];P=[];W=[];META=[];coverage=Counter();seen=set()
    for day in sorted(timeline):
        pending=[]
        for pid,g in sorted(timeline[day],key=lambda v:(v[1]['id'],v[0])):
            if (pid,g['id']) in seen:continue
            seen.add((pid,g['id']));pending.append((pid,g));cur=past[pid];old=prior.get(pid,[]);history=cur+old;coverage['appearances']+=1
            if len(history)<10:coverage['insufficientHistory']+=1;continue
            if sum(h['MIN'] for h in history[:10])/10<20:coverage['lowHistoricalMinutes']+=1;continue
            coverage['baselineEligibleAppearances']+=1;role=role_context(cur,old,g['team'])
            for metric,targets in TARGETS.items():
                ctx=context(cur,old,g['team'],metric)
                if not ctx['available']:coverage['unsupportedMetricAppearances']+=1;continue
                for target in targets:
                    a,b,_=posterior_parameters(counts[pid][(metric,target)],len(cur),oldcounts.get(pid,{}).get((metric,target),0),len(old),role['roleChanged']);p=a/(a+b)
                    X.append(vector(p,metric,ctx));Y.append(int(g[metric]>=target));P.append(p);W.append(1/(4*len(targets)));META.append((day,metric,len(cur),pid,g['id']))
        for pid,g in pending:
            past[pid].insert(0,g)
            for m,ts in TARGETS.items():
                for t in ts:counts[pid][(m,t)]+=int(g[m]>=t)
    return np.asarray(X,dtype=np.float64),np.asarray(Y,dtype=np.float64),np.asarray(P),np.asarray(W),META,{'current':info,'prior':old_info,'coverage':dict(coverage)}
def fit(X,y,w):
    means=np.zeros(X.shape[1]);scales=np.ones(X.shape[1]);means[5:]=np.average(X[:,5:],axis=0,weights=w);scales[5:]=np.maximum(.05,np.sqrt(np.average((X[:,5:]-means[5:])**2,axis=0,weights=w)));X=(X-means)/scales
    coef=np.zeros(X.shape[1]);coef[0]=1;center=coef.copy();ridge=POLICY['regularization']
    def loss(b):
        z=X@b;return float(np.dot(w,np.logaddexp(0,z)-y*z)+.5*ridge*np.sum((b-center)**2))
    for iteration in range(POLICY['maxIterations']):
        z=np.clip(X@coef,-35,35);p=1/(1+np.exp(-z));grad=X.T@(w*(p-y))+ridge*(coef-center);H=X.T@((w*p*(1-p))[:,None]*X)+ridge*np.eye(X.shape[1]);step=np.linalg.solve(H,grad);old=loss(coef);scale=1.
        for _ in range(25):
            candidate=coef-scale*step;candidate[0]=np.clip(candidate[0],.1,3)
            if loss(candidate)<=old+1e-9:break
            scale*=.5
        if np.max(np.abs(candidate-coef))<1e-8:coef=candidate;break
        coef=candidate
    return {'modelId':MODEL_ID,'features':list(FEATURES),'coefficients':coef.tolist(),'means':means.tolist(),'scales':scales.tolist(),'productionActive':False,'policy':POLICY,'sourceSha256':sha(ROOT/'minutes_challenger.py'),'iterations':iteration+1}
def score(p,y,meta):
    groups=defaultdict(lambda:Scores());weeks=defaultdict(lambda:[0.,0.,0])
    for probability,outcome,(day,metric,n,pid,gid) in zip(p,y,meta):
        probability=float(probability);outcome=int(outcome);b=(probability-outcome)**2;l=-math.log(max(1e-15,probability if outcome else 1-probability))
        keys=['overall','metric:'+metric,'phase:'+phase(n)]
        if n<20:keys.append('first20')
        if .7<=probability<.95:keys.append('predicted70to95')
        for k in keys:groups[k].add(probability,outcome,b,l)
        d=date.fromisoformat(day);week=(d-timedelta(days=d.weekday())).isoformat();weeks[week][0]+=b;weeks[week][1]+=l;weeks[week][2]+=1
    return {k:v.report() for k,v in groups.items()},dict(weeks)
def main():
    artifact=ROOT/'models/minutes-role-v1.json';manifest=ROOT/'models/minutes-role-v1-manifest.json'
    if artifact.exists():raise ValueError('Refusing to overwrite frozen challenger')
    print('Building chronological development rows',flush=True);X,y,p,w,meta,inputs=collect('2024-25');print('Fitting',X.shape,flush=True);model=fit(X,y,w);model['trainingInputs']=inputs;model['trainingRows']=len(y);write(artifact,model);write(manifest,{'modelId':MODEL_ID,'artifactSha256':sha(artifact),'policySha256':sha(OUT/'policy.json'),'productionActive':False})
    print('Frozen artifact; evaluating reused later-season benchmark',flush=True);X,y,p,w,meta,inputs=collect('2025-26');z=(X-np.asarray(model['means']))/np.asarray(model['scales'])@np.asarray(model['coefficients']);q=1/(1+np.exp(-np.clip(z,-35,35)))
    a,wa=score(p,y,meta);b,wb=score(q,y,meta)
    # Same rows for the high-estimate baseline band, never compare model-selected populations.
    band=(p>=.7)&(p<.95);aa,_=score(p[band],y[band],[m for m,keep in zip(meta,band) if keep]);bb,_=score(q[band],y[band],[m for m,keep in zip(meta,band) if keep])
    weeks=sorted(wa);delta=np.asarray([wb[k][0]-wa[k][0] for k in weeks]);ns=np.asarray([wa[k][2] for k in weeks]);rng=np.random.default_rng(20261023);draws=rng.integers(0,len(weeks),(1000,len(weeks)));boot=delta[draws].sum(axis=1)/ns[draws].sum(axis=1)
    result={'modelId':MODEL_ID,'artifactSha256':sha(artifact),'policy':POLICY,'evaluationInputs':inputs,'rows':len(y),'appearances':len({(m[3],m[4]) for m in meta}),'dates':len({m[0] for m in meta}),'baseline':a,'challenger':b,'sameBaseline70to95Band':{'baseline':aa['overall'],'challenger':bb['overall']},'brierDifference':{'challengerMinusBaseline':b['overall']['brier']-a['overall']['brier'],'weeklyDescriptiveInterval':[float(np.quantile(boot,.025)),float(np.quantile(boot,.975))],'weeks':len(weeks),'limitation':'Paired week grouping preserves nested contracts within a week, but repeated players across weeks remain dependent. Descriptive only.'},'promotion':False,'limitations':['Reused historical benchmark, not a pristine holdout.','Conditional on participation; no injury, lineup or DNP probability forecast.','Synthetic milestone grid; no historical market availability, prices, SGP correlation adjustment or profitability claim.','Probabilities frozen before evaluation; no tuning on this evaluation or the audited two games.']}
    write(OUT/'results.json',result);print(json.dumps({'rows':len(y),'baselineBrier':a['overall']['brier'],'challengerBrier':b['overall']['brier'],'baselineLogLoss':a['overall']['logLoss'],'challengerLogLoss':b['overall']['logLoss'],'artifactSha256':sha(artifact)}),flush=True)
if __name__=='__main__':main()
