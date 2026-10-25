"""Independent offline expected-minutes study; no serving or activation hooks."""
import argparse,json,sys,platform
from pathlib import Path
from datetime import datetime,timezone
import numpy as np
from expected_minutes_data import build,FEATURES,ROLES,BASELINES,VERSION
from expected_minutes_model import METHODS,RIDGES,PROB_RIDGES,PROB_METHODS,fit_minutes,predict_minutes,Residuals,minutes_features,fit_probability,predict_probability
from contextual_research import FOLDS
from contextual_model import fit as context_fit,predict as context_predict,matrix as context_matrix
from contextual_data import logical_hash,digest,METRICS
from contextual_evaluation import compare,take,overlap_count
from joint_evaluation import score,paired_interval,block_weights
ROOT=Path(__file__).resolve().parent;OUT=ROOT/'reports/expected-minutes';SEED=20261024
SEED_FOLDS=(('2023-12-31','2024-01-01','2024-02-14'),('2024-02-14','2024-02-15','2024-04-14'))
POLICY={'study':'expected-minutes-v1','featureVersion':VERSION,'features':FEATURES,'seed':SEED,
 'minutesSelectionFolds':SEED_FOLDS,'milestoneSelectionFolds':FOLDS,'minutesRidges':RIDGES,'probabilityRidges':PROB_RIDGES,
 'minutesSelection':'previous-season-only baseline excluded from selection because 2022-23 is unavailable; 2023-24 pooled out-of-time MAE; tie RMSE, then simpler method; no 2024-25 or 2025-26 model selection for minutes',
 'minutesCrossFitting':'frozen method selected on 2023-24; fit at each 2024-25 calendar month boundary using all eligible earlier seasons/dates',
 'finalMinutesFit':'same selected method fitted on eligible 2023-24 plus 2024-25; weights frozen for 2025-26',
 'residualCalibration':'2023-24 selected OOT errors initialize 2024-25; append only earlier date OOT errors; freeze calibration bank after 2024-25 for evaluation',
 'probabilitySelection':'two chronological 2024-25 folds select ridge independently per metric and method by original-baseline [0.70,0.90) Brier; no 2025-26 tuning',
 'participation':'conditional on observed positive-minute appearance; no DNP, injury or lineup inference',
 'warning':'2025-26 and earlier historical seasons were already inspected; this is retrospective reuse, not a fresh holdout',
 'productionActive':False,'shadowActive':False}

def write(name,value):
    path=OUT/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n')
def load(season):
    with np.load(OUT/'data'/f'{season}.npz',allow_pickle=False) as z:return {k:z[k] for k in z.files}
def select(data,mask):return {k:v[mask] if isinstance(v,np.ndarray) else v for k,v in data.items()}
def concat(a,b):return {k:np.concatenate([a[k],b[k]]) for k in a}
def source_hashes():
    names=('expected_minutes_data.py','expected_minutes_model.py','expected_minutes_research.py','contextual_data.py','contextual_model.py','contextual_evaluation.py','recommendations.py','analytics.py','backtest.py','joint_evaluation.py','minutes_challenger.py','models/minutes-role-v1.json','models/minutes-role-v1-manifest.json','reports/contextual-milestones/development-lock.json')
    return {p:digest(ROOT/p) for p in names}
def minute_score(actual,pred):
    error=pred-actual
    return {'n':len(actual),'mae':float(np.mean(abs(error))) if len(error) else None,'rmse':float(np.sqrt(np.mean(error**2))) if len(error) else None,
      'bias':float(np.mean(error)) if len(error) else None,'medianAbsoluteError':float(np.median(abs(error))) if len(error) else None}
def minute_comparison(data,candidate,reference):
    y=data['actual'];ca=(candidate-y)**2;re=(reference-y)**2;delta=abs(candidate-y)-abs(reference-y)
    result={'n':len(y),'maeDifference':float(delta.mean()),'rmseDifference':float(np.sqrt(ca.mean())-np.sqrt(re.mean())),
      'strictOverlapComponents':overlap_count(data),'intervals':{}}
    for label in ('2Week','4Week','player'):
        if label=='player':
            groups,index=np.unique(data['player'],return_inverse=True);n=len(groups)
            if n<30:result['intervals'][label]=None;continue
            rng=np.random.default_rng(SEED);draw=rng.integers(0,n,(2000,n));W=np.asarray([np.bincount(d,minlength=n) for d in draw])
        else:
            W,index,n=block_weights(data['date'].tolist(),2000,int(label[0]),SEED)
            if len(set(index))<6:result['intervals'][label]=None;continue
        counts=np.bincount(index,minlength=n);den=W@counts
        get=lambda values:W@np.bincount(index,weights=values,minlength=n)/den
        mae=get(delta);rmse=np.sqrt(get(ca))-np.sqrt(get(re))
        result['intervals'][label]={'mae':[float(np.quantile(mae,.025)),float(np.quantile(mae,.975))],
          'rmse':[float(np.quantile(rmse,.025)),float(np.quantile(rmse,.975))],'groups':n,'repetitions':2000,'seed':SEED}
    return result

def choose_minutes():
    path=OUT/'minutes-selection.json'
    if path.exists():
        value=json.loads(path.read_text());assert value['sourceHashes']==source_hashes(),'frozen_source_changed';return value
    data=load('2023-24');candidates=list(BASELINES)+[f'{m}:{r}' for m in METHODS for r in RIDGES];predictions={c:[] for c in candidates};parts=[];folds=[]
    for until,start,end in SEED_FOLDS:
        train=select(data,data['date']<=until);valid=select(data,(data['date']>=start)&(data['date']<=end));fold={'through':until,'from':start,'to':end,'scores':{}}
        parts.append(valid)
        for c in candidates:
            method=c.split(':')[0];model=fit_minutes(train,method,float(c.split(':')[1])) if ':' in c else {'method':method}
            p=predict_minutes(model,valid);predictions[c].append(p);fold['scores'][c]=minute_score(valid['actual'],p)
        folds.append(fold)
    combined={k:np.concatenate([d[k] for d in parts]) for k in data};scores={c:minute_score(combined['actual'],np.concatenate(predictions[c])) for c in candidates}
    chosen=min([c for c in candidates if c!='previous_season'],key=lambda c:(scores[c]['mae'],scores[c]['rmse'],candidates.index(c)))
    seed=[];p=np.concatenate(predictions[chosen])
    for day,role,error,sd in zip(combined['date'],combined['role'],combined['actual']-p,combined['X'][:,6]):seed.append((str(day),str(role),float(error)/max(3,float(sd))))
    value={'policy':POLICY,'sourceHashes':source_hashes(),'selected':chosen,'folds':folds,'pooled':scores,'seedResiduals':seed,
       'selectionDataLogicalHash':logical_hash(data),'createdAt':datetime.now(timezone.utc).isoformat()}
    write('minutes-selection.json',value);print('Selected minutes method',chosen,scores[chosen],flush=True);return value

def fit_chosen(train,chosen):return fit_minutes(train,chosen.split(':')[0],float(chosen.split(':')[1])) if ':' in chosen else {'method':chosen,'trainedThrough':max(train['date'])}
def forecast_uncertainty(data,points,bank,update=False):
    d=np.zeros((len(points),10));lower=np.zeros(len(points));upper=lower.copy();n=lower.copy();through=np.empty(len(points),dtype='U10')
    for day in sorted(set(data['date'])):
        indices=np.flatnonzero(data['date']==day)
        for i in indices:d[i],lower[i],upper[i],n[i],through[i]=bank.distribution(str(day),str(data['role'][i]),points[i],data['X'][i,6])
        if update:
            for i in indices:bank.add(day,data['role'][i],data['actual'][i]-points[i],data['X'][i,6])
    return {'point':points,'draws':d,'lower':lower,'upper':upper,'calibrationN':n,'calibrationThrough':through}

def crossfit_minutes(selection):
    path=OUT/'minutes-crossfit.json'
    if path.exists():return json.loads(path.read_text())
    seed=load('2023-24');data=load('2024-25');point=np.zeros(len(data['actual']));folds=[]
    for month in sorted({d[:7] for d in data['date']}):
        current=data['date']<month+'-01';train=concat(seed,select(data,current));mask=np.char.startswith(data['date'],month)
        model=fit_chosen(train,selection['selected']);point[mask]=predict_minutes(model,select(data,mask));folds.append({'month':month,'trainingN':len(train['actual']),'trainedThrough':max(train['date']),'firstPredictionDate':min(data['date'][mask])})
        assert max(train['date'])<min(data['date'][mask])
    bank=Residuals(selection['seedResiduals']);unc=forecast_uncertainty(data,point,bank,True);np.savez_compressed(OUT/'data/2024-25-minutes-forecasts.npz',**unc)
    final=fit_chosen(concat(seed,data),selection['selected']);value={'selected':selection['selected'],'folds':folds,'finalModel':final,'frozenResidualBank':bank.records,
       'oofScore':minute_score(data['actual'],point),'sourceHashes':source_hashes(),'forecastHash':logical_hash(unc)}
    write('minutes-crossfit.json',value);print('2024-25 OOF minutes',value['oofScore'],flush=True);return value

def attach(season,metric,unc):
    with np.load(ROOT/'reports/contextual-milestones/data'/f'{season}-{metric}.npz',allow_pickle=False) as z:ctx={k:z[k] for k in z.files}
    md=load(season);lookup={(p,g):i for i,(p,g) in enumerate(zip(md['player'],md['game']))};index=np.array([lookup[(p,g)] for p,g in zip(ctx['player'],ctx['game'])])
    if len(set(zip(md['player'],md['game'])))!=len(md['player']):raise ValueError('duplicate_minutes_identity')
    if not np.array_equal(md['date'][index],ctx['date']):raise ValueError('date_join_mismatch')
    a,b,c=minutes_features(md,unc['draws'],unc['lower'],unc['upper'],unc['point']);frozen=json.loads((ROOT/'reports/contextual-milestones/development-lock.json').read_text());family=frozen['metrics'][metric]['selectedContext'].split(':')[0]
    raw,names=context_matrix(ctx,family)
    if 'baseline_logit_correction' in names:raw=raw[:,1:];names=names[1:]
    ctx.update(minutesX=a[index],pointX=b[index],roleX=c[index],role=md['role'][index],contextX=raw,contextNames=names)
    return ctx,frozen['metrics'][metric]['models'][family]

def mini(data,p):
    mask=data['representative']&(data['p']>=.7)&(data['p']<.9);y=data['y'][mask];p=p[mask]
    return {'n':len(y),'brier':float(np.mean((p-y)**2)),'logLoss':float(np.mean(-(y*np.log(np.clip(p,1e-12,1))+(1-y)*np.log(np.clip(1-p,1e-12,1)))))}

def development():
    selection=choose_minutes();cross=crossfit_minutes(selection);lock=OUT/'development-lock.json'
    if lock.exists():
        value=json.loads(lock.read_text());assert value['sourceHashes']==source_hashes(),'frozen_source_changed';return value
    with np.load(OUT/'data/2024-25-minutes-forecasts.npz') as z:unc={k:z[k] for k in z.files}
    value={'studyVersion':POLICY['study'],'policy':POLICY,'sourceHashes':source_hashes(),'minutesSelectionSha256':digest(OUT/'minutes-selection.json'),
       'minutesCrossfitSha256':digest(OUT/'minutes-crossfit.json'),'dataset':json.loads((OUT/'data/dataset.json').read_text()),'metrics':{},'createdAt':datetime.now(timezone.utc).isoformat()}
    for metric in METRICS:
        raw,ctx_frozen=attach('2024-25',metric,unc);data=select(raw,raw['representative']);folds=[]
        for until,start,end in FOLDS:
            train=select(data,data['date']<=until);valid=select(data,(data['date']>=start)&(data['date']<=end));scores={'bayesian':mini(valid,valid['p'])}
            # Refit the previous matchup family's fixed settings using training dates only.
            ctx_model=context_fit(train,ctx_frozen['family'],ctx_frozen['ridge']);scores['matchup']=mini(valid,context_predict(ctx_model,valid))
            for method in PROB_METHODS:
                for ridge in PROB_RIDGES:scores[f'{method}:{ridge}']=mini(valid,predict_probability(fit_probability(train,method,ridge),valid))
            folds.append({'through':until,'from':start,'to':end,'trainingN':len(train['y']),'scores':scores})
        pooled={}
        for name in folds[0]['scores']:
            n=sum(f['scores'][name]['n'] for f in folds);pooled[name]={key:sum(f['scores'][name][key]*f['scores'][name]['n'] for f in folds)/n for key in ('brier','logLoss')}
        choices={method:min((f'{method}:{ridge}' for ridge in PROB_RIDGES),key=lambda name:(pooled[name]['brier'],-float(name.rsplit(':',1)[1]))) for method in PROB_METHODS}
        models={method:fit_probability(data,method,float(name.rsplit(':',1)[1])) for method,name in choices.items()}
        value['metrics'][metric]={'folds':folds,'pooled':pooled,'choices':choices,'models':models,'frozenContextModel':ctx_frozen,'trainingForecastLogicalHash':logical_hash({k:v for k,v in data.items() if isinstance(v,np.ndarray)})}
        print('Milestone development',metric,choices,flush=True)
    write('development-lock.json',value);return value

def uncertainty_score(actual,unc,mask):
    y=actual[mask];lo=unc['lower'][mask];hi=unc['upper'][mask]
    if not len(y):return {'n':0}
    return {'n':len(y),'nominalCoverage':.8,'empiricalCoverage':float(np.mean((y>=lo)&(y<=hi))),'meanWidth':float(np.mean(hi-lo)),
     'intervalScore':float(np.mean(hi-lo+10*np.maximum(lo-y,0)+10*np.maximum(y-hi,0))),
     'lowerMissFraction':float(np.mean(y<lo)),'upperMissFraction':float(np.mean(y>hi))}

def evaluate_minutes(cross):
    data=load('2025-26');training=concat(load('2023-24'),load('2024-25'));preds={name:predict_minutes({'method':name},data) for name in BASELINES}
    # Diagnostic candidate fits have fixed settings and no evaluation-based selection.
    for method in METHODS:
        for ridge in RIDGES:preds[f'{method}:{ridge}']=predict_minutes(fit_minutes(training,method,ridge),data)
    preds['selected']=predict_minutes(cross['finalModel'],data)
    bank=Residuals(cross['frozenResidualBank']);unc=forecast_uncertainty(data,preds['selected'],bank,False)
    np.savez_compressed(OUT/'data/2025-26-minutes-forecasts.npz',**unc)
    masks={'all':np.ones(len(data['actual']),bool),**{role:data['role']==role for role in ROLES},'role_change':np.isin(data['role'],['new_team','minutes_up','minutes_down'])}
    scores={group:{name:minute_score(data['actual'][mask],p[mask]) for name,p in preds.items()} for group,mask in masks.items()}
    comparisons={group:{ref:minute_comparison(select(data,mask),preds['selected'][mask],preds[ref][mask]) for ref in ('last10','season_blend')} for group,mask in masks.items()}
    intervals={group:uncertainty_score(data['actual'],unc,mask) for group,mask in masks.items()}
    np.savez_compressed(OUT/'data/2025-26-point-predictions.npz',**preds)
    return {'selected':cross['selected'],'scores':scores,'comparisons':comparisons,'uncertainty':intervals,
      'actualMinutesAbove48':int(np.sum(data['actual']>48)),'participationWarning':POLICY['participation']},unc

def evaluation():
    lock=json.loads((OUT/'development-lock.json').read_text());assert lock['sourceHashes']==source_hashes(),'frozen_source_changed'
    dataset=json.loads((OUT/'data/dataset.json').read_text())
    for season in dataset['seasons']:assert logical_hash(load(season))==dataset['seasons'][season]['logicalHash'],'dataset_changed'
    cross=json.loads((OUT/'minutes-crossfit.json').read_text());minutes,unc=evaluate_minutes(cross)
    result={'study':POLICY['study'],'warning':POLICY['warning'],'developmentLockSha256':digest(OUT/'development-lock.json'),'minutes':minutes,'metrics':{},
      'environment':{'python':sys.version,'numpy':np.__version__,'platform':platform.platform()},'generatedAt':datetime.now(timezone.utc).isoformat()}
    for metric in METRICS:
        data,frozen=attach('2025-26',metric,unc);preds={'bayesian':data['p'],'matchup':context_predict(frozen,data),**{method:predict_probability(model,data) for method,model in lock['metrics'][metric]['models'].items()}}
        masks={'representative_all':data['representative'],'primary_70_90':data['representative']&(data['p']>=.7)&(data['p']<.9)}
        primary=masks['primary_70_90'];masks.update({f'role_{role}':primary&(data['role']==role) for role in ROLES});masks['role_change']=primary&np.isin(data['role'],['new_team','minutes_up','minutes_down'])
        masks['first20']=primary&(data['currentN']<20);masks['later']=primary&(data['currentN']>=20)
        for lo,hi in ((0,.5),(.5,.7),(.7,.75),(.75,.8),(.8,.85),(.85,.9),(.9,1.00000001)):masks[f'range_{lo:.2f}_{min(hi,1):.2f}']=data['representative']&(data['p']>=lo)&(data['p']<hi)
        groups={}
        for label,mask in masks.items():
            d=select(data,mask);scores={name:score(p[mask],d['y']) for name,p in preds.items()};comps={}
            if label in ('representative_all','primary_70_90','role_change',*[f'role_{role}' for role in ROLES]):
                for candidate,refs in [('minutes_uncertainty',('bayesian','calibration','role_only','minutes_point')),('combined',('bayesian','matchup','context_refit','minutes_uncertainty'))]:
                    comps[candidate]={ref:compare(d,preds[candidate][mask],preds[ref][mask]) for ref in refs}
            groups[label]={'n':len(d['y']),'scores':scores,'comparisons':comps}
        violations={}
        same=(data['player'][1:]==data['player'][:-1])&(data['game'][1:]==data['game'][:-1])
        for name,p in preds.items():violations[name]=int(np.sum(same&(p[1:]>p[:-1]+1e-12)))
        assert not any(violations.values()),'nonmonotone_milestones'
        result['metrics'][metric]={'groups':groups,'monotonicViolations':violations};np.savez_compressed(OUT/'data'/f'2025-26-{metric}-probabilities.npz',**preds)
        print('Evaluation',metric,{name:round(v['brier'],6) for name,v in groups['primary_70_90']['scores'].items()},flush=True)
    path=OUT/'results.json'
    if path.exists():
        old=json.loads(path.read_text());assert old['metrics']==result['metrics'] and old['minutes']==result['minutes'],'changed_evaluation_refused'
    else:write('results.json',result)
    return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--stage',choices=('data','development','evaluation','all'),default='all');args=parser.parse_args();OUT.mkdir(parents=True,exist_ok=True)
    if args.stage in ('data','all'):
        if (OUT/'minutes-selection.json').exists():print('Dataset rebuild blocked after first selection; use a new study version for changes',flush=True)
        else:build(ROOT,OUT/'data')
    if args.stage in ('development','all'):development()
    if args.stage in ('evaluation','all'):evaluation()
if __name__=='__main__':main()
