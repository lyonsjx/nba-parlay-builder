"""Chronological offline research. Never imported by the server or scheduler."""
import argparse,hashlib,json,platform,sys
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
from contextual_data import METRICS,FEATURE_NAMES,VERSION,build,logical_hash,digest
from contextual_model import FAMILIES,RIDGES,fit,predict
from contextual_evaluation import evaluate,take,logloss
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'reports/contextual-milestones'
FOLDS=(('2024-12-31','2025-01-01','2025-02-14'),('2025-02-14','2025-02-15','2025-04-13'))
SETTINGS={'version':'contextual-study-v1','seed':20261024,'metrics':METRICS,'ridges':RIDGES,'families':FAMILIES,'folds':FOLDS,
 'trainingUnit':'one threshold nearest 80% original baseline per player-game-stat; ties choose lower threshold',
 'selection':'minimum pooled out-of-time Brier in original-baseline [0.70,0.90), tie lower complexity then stronger ridge; 2025-26 excluded',
 'primaryRange':[.7,.9],'artifactGate':'context must improve pooled development Brier by >=0.0001 vs both baseline and calibration, improve in both folds vs each, and not worsen pooled log loss vs either',
 'evaluationSeason':'2025-26','evaluationWarning':'2025-26 was previously inspected in earlier research; retrospective reuse, not a fresh holdout',
 'sourcePopulation':'historical realized positive-minute appearances, conditional on appearance; no pregame injury/lineup database or historical market availability',
 'featureVersion':VERSION,'featureNames':FEATURE_NAMES}

def write(path,data):Path(path).write_text(json.dumps(data,sort_keys=True,indent=2,allow_nan=False)+'\n')
def code_hashes():return {name:digest(ROOT/name) for name in ('contextual_data.py','contextual_model.py','contextual_evaluation.py','contextual_research.py','recommendations.py','analytics.py','backtest.py','joint_evaluation.py')}
def load_data(season,metric):
    with np.load(OUT/'data'/f'{season}-{metric}.npz',allow_pickle=False) as z:return {k:z[k] for k in z.files}
def mini(data,p):
    y=data['y'];mask=(data['p']>=.7)&(data['p']<.9)
    return {'n':len(y),'nPrimary':int(mask.sum()),'brier':float(np.mean((p-y)**2)),
      'logLoss':float(np.mean(logloss(p,y))),'primaryBrier':float(np.mean((p[mask]-y[mask])**2)),
      'primaryLogLoss':float(np.mean(logloss(p[mask],y[mask])))}

def development():
    inputs=json.loads((OUT/'data/dataset.json').read_text());hashes=code_hashes()
    lock=OUT/'development-lock.json'
    if lock.exists():
        old=json.loads(lock.read_text())
        if old['codeHashes']!=hashes or old['settings']!=json.loads(json.dumps(SETTINGS)) or old['developmentDatasetHashes']!=inputs['seasons']['2024-25']['logicalDatasetHashes']:raise ValueError('Development lock mismatch: make a new version/directory rather than retuning an evaluated study')
        print('Reusing immutable development lock',flush=True);return old
    report={'settings':SETTINGS,'codeHashes':hashes,'developmentDatasetHashes':inputs['seasons']['2024-25']['logicalDatasetHashes'],'metrics':{},'createdAt':datetime.now(timezone.utc).isoformat()}
    for metric in METRICS:
        raw=load_data('2024-25',metric);data=take(raw,raw['representative']);fold_data=[];candidate_scores={}
        for until,start,end in FOLDS:
            train=take(data,data['date']<=until);valid=take(data,(data['date']>=start)&(data['date']<=end))
            if max(train['date'])>=min(valid['date']):raise ValueError('chronology_overlap')
            result={'trainedThrough':until,'validatedFrom':start,'validatedThrough':end,'trainingRows':len(train['y']),'validationRows':len(valid['y']),
                    'scores':{'bayesian':mini(valid,valid['p'])}}
            for family in FAMILIES:
                for ridge in RIDGES:
                    name=f'{family}:{ridge}';model=fit(train,family,ridge)
                    if not model['converged']:raise ValueError('fit_not_converged')
                    result['scores'][name]=mini(valid,predict(model,valid))
                    candidate_scores.setdefault(name,[]).append(result['scores'][name])
            fold_data.append(result)
        def pooled(rows,key):
            nkey='nPrimary' if key.startswith('primary') else 'n'
            return sum(r[key]*r[nkey] for r in rows)/sum(r[nkey] for r in rows)
        summaries={name:{key:pooled(scores,key) for key in ('brier','logLoss','primaryBrier','primaryLogLoss')} for name,scores in candidate_scores.items()}
        family_best={f:min((f'{f}:{r}' for r in RIDGES),key=lambda name:(summaries[name]['primaryBrier'],-float(name.rsplit(':',1)[1]))) for f in FAMILIES}
        context_families=('opponent_ridge','context_offset','context_ridge','context_nonlinear')
        best=min((family_best[f] for f in context_families),key=lambda name:(summaries[name]['primaryBrier'],FAMILIES.index(name.split(':')[0]),-float(name.rsplit(':',1)[1])))
        calibration=family_best['calibration'];base_rows=[f['scores']['bayesian'] for f in fold_data]
        base_summary={k:pooled(base_rows,k) for k in ('brier','logLoss','primaryBrier','primaryLogLoss')}
        gate={
          'brierImprovesVsBaseline':base_summary['primaryBrier']-summaries[best]['primaryBrier']>=.0001,
          'brierImprovesVsCalibration':summaries[calibration]['primaryBrier']-summaries[best]['primaryBrier']>=.0001,
          'eachFoldImprovesVsBoth':all(f['scores'][best]['primaryBrier']<min(f['scores']['bayesian']['primaryBrier'],f['scores'][calibration]['primaryBrier']) for f in fold_data),
          'logLossDoesNotWorsenVsBoth':summaries[best]['primaryLogLoss']<=min(base_summary['primaryLogLoss'],summaries[calibration]['primaryLogLoss'])}
        models={}
        for family,name in family_best.items():
            model=fit(data,family,float(name.rsplit(':',1)[1]));model.update(metric=metric,trainedFrom=min(data['date']),trainedThrough=max(data['date']),featureVersion=VERSION,
                       developmentChoice=name,developmentDatasetSha256=inputs['seasons']['2024-25']['logicalDatasetHashes'][metric])
            if not model['converged']:raise ValueError('refit_not_converged')
            models[family]=model
        report['metrics'][metric]={'folds':fold_data,'pooledOutOfTime':summaries,'bayesianPooledOutOfTime':base_summary,'familyBest':family_best,
            'selectedContext':best,'calibrationChoice':calibration,'artifactGate':gate,'artifactJustifiedOnDevelopment':all(gate.values()),'models':models}
        print('Development',metric,'best',best,'gate',gate,flush=True)
    # This is the chronological freeze. Evaluation cannot call fitting functions.
    write(lock,report)
    for metric,r in report['metrics'].items():
        if r['artifactJustifiedOnDevelopment']:
            family=r['selectedContext'].split(':')[0];model=r['models'][family]
            write(OUT/f'contextual-milestones-v1-{metric}.json',{'schemaVersion':1,'researchOnly':True,'productionActivation':False,'shadowActivation':False,
              'model':model,'developmentGate':r['artifactGate'],'codeHashes':hashes,'settings':SETTINGS,
              'provenance':'Frozen using 2024-25 out-of-time folds before 2025-26 evaluation. Retained for research reproduction only; not approved for activation.'})
    return report

def evaluation():
    lock=OUT/'development-lock.json';frozen=json.loads(lock.read_text())
    if frozen['codeHashes']!=code_hashes():raise ValueError('frozen_source_hash_mismatch')
    result={'schemaVersion':1,'studyVersion':SETTINGS['version'],'developmentLockSha256':digest(lock),'settings':SETTINGS,
            'inputs':json.loads((OUT/'data/dataset.json').read_text()),'environment':{'python':sys.version,'numpy':np.__version__,'platform':platform.platform()},
            'generatedAt':datetime.now(timezone.utc).isoformat(),'metrics':{}}
    for metric in METRICS:
        data=load_data('2025-26',metric)
        if logical_hash(data)!=result['inputs']['seasons']['2025-26']['logicalDatasetHashes'][metric]:raise ValueError('evaluation_dataset_hash_mismatch')
        models=frozen['metrics'][metric]['models'];predictions={'bayesian':data['p'],**{family:predict(model,data) for family,model in models.items()}}
        scores=evaluate(data,predictions)
        monotonic={}
        for name,p in predictions.items():
            # Dataset order is player-date appearance then ascending threshold.
            same=(data['player'][1:]==data['player'][:-1])&(data['game'][1:]==data['game'][:-1])
            monotonic[name]=int(np.sum(same&(p[1:]>p[:-1]+1e-12)))
        if any(monotonic.values()):raise ValueError('nonmonotone_milestones')
        result['metrics'][metric]={'selectedContext':frozen['metrics'][metric]['selectedContext'],'artifactJustifiedOnDevelopment':frozen['metrics'][metric]['artifactJustifiedOnDevelopment'],
                                 'monotonicViolations':monotonic,'evaluation':scores}
        np.savez_compressed(OUT/'data'/f'2025-26-{metric}-predictions.npz',**predictions)
        print('Evaluation',metric,{m:round(s['brier'],6) for m,s in scores['representative_70_90']['scores'].items()},flush=True)
    path=OUT/'results.json'
    if path.exists():
        old=json.loads(path.read_text())
        # Generated timestamp/environment can change; numerical results cannot.
        if old['metrics']!=result['metrics'] or old['developmentLockSha256']!=result['developmentLockSha256']:raise ValueError('refusing_to_replace_changed_evaluation')
    else:write(path,result)
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--stage',choices=('data','development','evaluation','all'),default='all');args=p.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    if args.stage in ('data','all'):
        if (OUT/'development-lock.json').exists():print('Dataset rebuild blocked after freeze; reuse verified archives or copy this study to a fresh version',flush=True)
        else:build(ROOT,OUT/'data')
    if args.stage in ('development','all'):development()
    if args.stage in ('evaluation','all'):evaluation()
if __name__=='__main__':main()
