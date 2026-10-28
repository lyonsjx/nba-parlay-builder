"""Separate research follow-up: keep supported v1, learn distinct missing-support cohorts."""
from pathlib import Path
from datetime import datetime,timezone
import json
import numpy as np
from minutes_support import FEATURES,SOURCES as BASE_SOURCES,context,vector,build,fit,probabilities as base_probabilities
from minutes_challenger import MinutesChallenger
from probability_repair import ROOT,write
from probability_repair_data import archives,digest
from joint_evaluation import score,paired_interval

POLICY=ROOT/'docs/minutes-support-v3.json'
SOURCES=(*BASE_SOURCES,'minutes_stratified.py')
MODEL_ID='minutes-role-stratified-v3'


def regimes(X):
    X=np.asarray(X);out=np.full(len(X),'v1',dtype='U8')
    out[X[:,14]>0]='bench';out[X[:,7]<.3]='newteam';out[X[:,15]>0]='sparse'
    return out


def probabilities(model,X):
    X=np.asarray(X);groups=regimes(X);q=np.empty(len(X))
    for name in ('v1','bench','newteam','sparse'):
        mask=groups==name
        if not mask.any():continue
        m=model['models'][name]
        if name=='v1':
            z=(X[mask,:12]-np.asarray(m['means']))/np.asarray(m['scales'])@np.asarray(m['coefficients'])
            q[mask]=1/(1+np.exp(-np.clip(z,-35,35)))
        else:q[mask]=base_probabilities(m,X[mask])
    return q


def prediction(model,p,metric,current,prior,day,team):
    ctx=context(current,prior,day,team,metric);x=vector(p,metric,ctx)
    return {'probability':float(probabilities(model,[x])[0]),'context':ctx,'features':x,'regime':str(regimes([x])[0])}


def train(output):
    output=Path(output).resolve()
    if not output.is_relative_to(ROOT/'reports/probability-repair'):raise ValueError('research_output_required')
    output.mkdir(parents=True)
    plan={'at':datetime.now(timezone.utc).isoformat(),'policy':json.loads(POLICY.read_text()),'policySha256':digest(POLICY),
          'sources':{s:digest(ROOT/s) for s in SOURCES}}
    write(output/'plan.json',plan)
    logs,inventory=archives(ROOT);data,excluded=build(logs['2024-25'],logs['2023-24']);group=regimes(data['X'])
    frozen=MinutesChallenger();models={'v1':frozen.model};counts={}
    for name in ('bench','newteam','sparse'):
        mask=data['representative']&(group==name);n=int(mask.sum())
        if n<100:raise ValueError('insufficient_training_regime:'+name)
        models[name]=fit({'X':data['X'][mask],'y':data['y'][mask],'w':np.full(n,.25)})
        counts[name]={'representatives':n,'dates':len(set(data['date'][mask]))}
    model={'modelId':MODEL_ID,'models':models,'plan':plan,'v1ArtifactSha256':frozen.hash,'trainingCounts':counts,
           'trainingInventory':{s:inventory[s] for s in ('2023-24','2024-25')},'productionActive':False,'excluded':excluded}
    write(output/'artifact.json',model);write(output/'freeze.json',{'at':datetime.now(timezone.utc).isoformat(),
         'artifactSha256':digest(output/'artifact.json'),'promotionAllowed':False})
    return counts


def load(folder):
    folder=Path(folder);m=json.loads((folder/'artifact.json').read_text());f=json.loads((folder/'freeze.json').read_text())
    if digest(folder/'artifact.json')!=f['artifactSha256'] or digest(POLICY)!=m['plan']['policySha256']:
        raise ValueError('changed_artifact_or_policy')
    if any(digest(ROOT/s)!=h for s,h in m['plan']['sources'].items()):raise ValueError('changed_model_source')
    frozen=MinutesChallenger()
    if m['v1ArtifactSha256']!=frozen.hash or m['models']['v1']!=frozen.model:raise ValueError('changed_supported_v1')
    return m,f


def evaluate(experiment,output):
    model,freeze=load(experiment);logs,inventory=archives(ROOT);d,excluded=build(logs['2025-26'],logs['2024-25'])
    q=probabilities(model,d['X']);rep=d['representative'];groups=regimes(d['X']);p=d['p'];y=d['y'];scores={}
    masks={'primary':rep,'baseline70plus':rep&(p>=.7),**{name:rep&(groups==name) for name in ('v1','bench','newteam','sparse')},
           **{m:rep&(d['metric']==m) for m in ('PTS','REB','AST','FG3M')}}
    for name,mask in masks.items():
        scores[name]={'candidate':score(q[mask],y[mask]),'production':score(p[mask],y[mask]),
            'intervals':{str(n):paired_interval(d['date'][mask],(q[mask]-y[mask])**2-(p[mask]-y[mask])**2,block_weeks=n) for n in (2,4)}}
    same=(d['player'][1:]==d['player'][:-1])&(d['game'][1:]==d['game'][:-1])&(d['metric'][1:]==d['metric'][:-1])
    if np.any(same&(q[1:]>q[:-1]+1e-12)):raise ValueError('nonmonotone_predictions')
    result={'artifactSha256':freeze['artifactSha256'],'sourceSha256':digest(Path(__file__)),'groups':scores,
        'games':len(set(d['game'])),'dates':len(set(d['date'])),'rows':len(y),'representatives':int(rep.sum()),
        'excludedMetricAppearances':excluded,'historicalStatus':'REUSED_DEVELOPMENT_ONLY','monotonicViolations':0,
        'promotionAllowed':False,'limitations':['Historical team is from completed appearance, not original pregame roster.',
        'Previously inspected historical season; not fresh proof.','Synthetic milestone grid is not the actual bookmaker ticket population.',
        'Products still assume independence; new actual-ticket test is required.']}
    write(Path(output),result)
    return {k:result[k] for k in ('games','dates','rows','representatives')}|{'primary':scores['primary']}
