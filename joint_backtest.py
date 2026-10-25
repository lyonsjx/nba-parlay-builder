"""Offline joint-probability research; never changes production recommendations.

.venv/bin/python joint_backtest.py --stage development
.venv/bin/python joint_backtest.py --stage holdout
"""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import platform
import time
import numpy as np

from backtest import ROOT,load_season,sha256,previous_season
from joint_data import DEFAULT_SETTINGS,generate_season,augment_opportunities,write_jsonl,read_jsonl
from joint_models import fit_logistic,logistic_predict,fit_simulation,GameSimulator,save_model,load_model,HISTORICAL_ID,SIMULATION_ID,BASELINE_ID,CALIBRATION_ID
from joint_evaluation import score,evaluate,dependency_analysis,paired_interval

COMPUTATION_FILES=('joint_backtest.py','joint_data.py','joint_models.py','joint_evaluation.py','recommendations.py','analytics.py','backtest.py','points.py')
DEFAULT_OUTPUT=ROOT/'reports'/'joint-probability-2025-26'


def timestamp():return datetime.now(timezone.utc).isoformat()
def write_json(path,data):Path(path).write_text(json.dumps(data,indent=2,sort_keys=True,allow_nan=False)+'\n')
def source_hashes():return {p:sha256(ROOT/p) for p in COMPUTATION_FILES}


def dataset(season,settings,destination):
    path=destination/f'tickets-{season}.jsonl.gz';residual_path=destination/f'residuals-{season}.jsonl.gz';meta_path=destination/f'dataset-{season}.json'
    prior_season=previous_season(season)
    current,info=load_season(season);prior,prior_info=load_season(prior_season)
    key={'settings':settings,'code':sha256(ROOT/'joint_data.py'),'modelCode':sha256(ROOT/'recommendations.py'),'inputs':[info['sha256'],prior_info['sha256']]}
    if meta_path.exists() and path.exists() and residual_path.exists():
        meta=json.loads(meta_path.read_text())
        if meta.get('key')==key and meta['ticketSha256']==sha256(path) and meta['residualSha256']==sha256(residual_path):
            print(f'Reuse {season} deterministic tickets',flush=True);return read_jsonl(path),read_jsonl(residual_path),meta
    augment_opportunities(current,ROOT/info['archive']);augment_opportunities(prior,ROOT/prior_info['archive'])
    print(f'Generate {season} pregame tickets',flush=True);started=time.perf_counter()
    rows,residuals,counts=generate_season(current,prior,settings,progress=lambda d,n,g:print(f'  {d}: {n:,} generated / {g:,} gradable',flush=True))
    write_jsonl(path,rows);write_jsonl(residual_path,residuals)
    graded=[r for r in rows if r['outcome'] is not None]
    def universe(items):return {'tickets':len(items),'dates':len({r['date'] for r in items}),'games':len({l['gameId'] for r in items for l in r['legs']}),'players':len({l['playerId'] for r in items for l in r['legs']})}
    completeness={}
    for group,predicate in [(f'Legs {n}',lambda r,n=n:len(r['legs'])==n) for n in settings['ticketSizes']]+[(f'Category {cat}',lambda r,cat=cat:cat in r['samplingCategories']) for cat in ('same_player','teammates','opponents','cross_game','mixed_slate')]:
        selected=[r for r in rows if predicate(r)];completeness[group]={'generated':len(selected),'graded':sum(r['outcome'] is not None for r in selected)}
    meta={'season':season,'key':key,'inputs':[prior_info,info],'counts':counts,'generatedUniverse':universe(rows),'gradedUniverse':universe(graded),'completeness':completeness,
        'ticketSha256':sha256(path),'residualSha256':sha256(residual_path),'generationSeconds':time.perf_counter()-started,'residuals':len(residuals),
        'interpretation':'Tickets selected without current appearances. Scores condition on all selected players appearing; ungradable tickets retained in the archive.'}
    write_json(meta_path,meta);return rows,residuals,meta


def predict(rows,historical,simulation,calibration_model):
    outputs={BASELINE_ID:[r['independence'] for r in rows]};cost={}
    start=time.perf_counter();outputs[HISTORICAL_ID]=[logistic_predict(historical,r['legs']) for r in rows];cost[HISTORICAL_ID]=time.perf_counter()-start
    start=time.perf_counter();outputs[CALIBRATION_ID]=[logistic_predict(calibration_model,r['legs']) for r in rows];cost[CALIBRATION_ID]=time.perf_counter()-start
    simulator=GameSimulator(simulation);start=time.perf_counter();outputs[SIMULATION_ID]=[]
    for i,row in enumerate(rows):
        outputs[SIMULATION_ID].append(simulator.predict(row['legs']))
        if i and i%10000==0:print(f'  simulated {i:,}/{len(rows):,}',flush=True)
    cost[SIMULATION_ID]=time.perf_counter()-start
    # Time the actual multiplication as a comparable per-query lower bound.
    from joint_data import independence
    start=time.perf_counter()
    for row in rows:independence(row['legs'])
    cost[BASELINE_ID]=time.perf_counter()-start
    return outputs,{key:{'seconds':seconds,'microsecondsPerTicket':seconds/len(rows)*1e6} for key,seconds in cost.items()}


def tuning_score(rows,predictions):
    # Predeclared primary development objective: equal emphasis on 6 and 7 legs.
    by_size=[[(p-r['outcome'])**2 for r,p in zip(rows,predictions) if len(r['legs'])==n] for n in (6,7)]
    if any(not scores for scores in by_size):raise ValueError('No six/seven-leg development validation support')
    return float(np.mean([np.mean(values) for values in by_size]))


def development(output,settings):
    if (output/'results.json').exists():raise ValueError('A holdout has already been evaluated. Do not retune this experiment; use a new explicitly exploratory study.')
    write_json(output/'experiment-plan.json',{'createdAt':timestamp(),'settings':settings,'sourceHashes':source_hashes(),'holdoutOutcomesUsedForTuning':False})
    rows,residuals,meta=dataset(settings['developmentSeason'],settings,output)
    graded=[r for r in rows if r['outcome'] is not None];cut=settings['developmentSplit']
    train=[r for r in graded if r['date']<cut];validation=[r for r in graded if r['date']>=cut];training_residuals=[r for r in residuals if r['date']<cut]
    if max(r['date'] for r in train)>=min(r['date'] for r in validation):raise ValueError('Chronological development split failed')
    trials=[];best_historical=None;best_simulation=None;best_calibration=None;best_hp=best_sp=best_cp=None;start=time.perf_counter()
    for ridge in settings['ridgeGrid']:
        model=fit_logistic(train,ridge);p=[logistic_predict(model,r['legs']) for r in validation];objective=tuning_score(validation,p)
        trials.append({'modelId':HISTORICAL_ID,'ridge':ridge,'sixSevenBrier':objective,'overall':score(p,[r['outcome'] for r in validation])})
        print(f'Development ridge {ridge}: 6–7 Brier {objective:.6f}',flush=True)
        if best_historical is None or objective<best_historical[0]:best_historical=(objective,ridge);best_hp=p
    for ridge in settings['ridgeGrid']:
        model=fit_logistic(train,ridge,calibration_only=True);p=[logistic_predict(model,r['legs']) for r in validation];objective=tuning_score(validation,p)
        trials.append({'modelId':CALIBRATION_ID,'ridge':ridge,'sixSevenBrier':objective,'overall':score(p,[r['outcome'] for r in validation])})
        print(f'Development calibration-only ridge {ridge}: 6–7 Brier {objective:.6f}',flush=True)
        if best_calibration is None or objective<best_calibration[0]:best_calibration=(objective,ridge);best_cp=p
    for shrinkage in settings['simulationShrinkageGrid']:
        model=fit_simulation(training_residuals,shrinkage,settings['simulationDraws'],settings['seed']);sim=GameSimulator(model)
        p=[sim.predict(r['legs']) for r in validation];objective=tuning_score(validation,p)
        trials.append({'modelId':SIMULATION_ID,'shrinkage':shrinkage,'sixSevenBrier':objective,'overall':score(p,[r['outcome'] for r in validation])})
        print(f'Development simulation shrinkage {shrinkage}: 6–7 Brier {objective:.6f}',flush=True)
        if best_simulation is None or objective<best_simulation[0]:best_simulation=(objective,shrinkage);best_sp=p
    validation_predictions={BASELINE_ID:[r['independence'] for r in validation],HISTORICAL_ID:best_hp,SIMULATION_ID:best_sp,CALIBRATION_ID:best_cp}
    validation_scores=evaluate(validation,validation_predictions,settings)
    historical=fit_logistic(graded,best_historical[1]);simulation=fit_simulation(residuals,best_simulation[1],settings['simulationDraws'],settings['seed'])
    save_model(output/(HISTORICAL_ID+'.json'),historical);save_model(output/(SIMULATION_ID+'.json'),simulation)
    calibration_model=fit_logistic(graded,best_calibration[1],calibration_only=True);save_model(output/(CALIBRATION_ID+'.json'),calibration_model)
    frozen={'frozenAt':timestamp(),'sourceHashes':source_hashes(),'settings':settings,'developmentDatasetHash':meta['ticketSha256'],
        'modelHashes':{m:sha256(output/(m+'.json')) for m in (HISTORICAL_ID,SIMULATION_ID,CALIBRATION_ID)},
        'development':meta,'split':{'trainTickets':len(train),'validationTickets':len(validation),'trainThrough':max(r['date'] for r in train),'validationFrom':min(r['date'] for r in validation)},
        'selectionObjective':'Mean of six-leg and seven-leg Brier on chronological development validation only; full-development refit afterward',
        'selectedRidge':best_historical[1],'selectedCalibrationRidge':best_calibration[1],'selectedSimulationShrinkage':best_simulation[1],'trials':trials,
        'validationScores':validation_scores,'developmentFittingSeconds':time.perf_counter()-start,'holdoutOutcomesUsedForTuning':False}
    write_json(output/'frozen-models.json',frozen)
    print('FROZEN development models saved. No joint holdout outcomes used.',flush=True)
    return frozen


def holdout(output):
    frozen=json.loads((output/'frozen-models.json').read_text());settings=frozen['settings']
    if frozen['sourceHashes']!=source_hashes():raise ValueError('Research computation changed after freezing. Do not silently reuse this holdout as independent validation.')
    for model,expected in frozen['modelHashes'].items():
        if sha256(output/(model+'.json'))!=expected:raise ValueError('Frozen model artifact changed')
    historical=load_model(output/(HISTORICAL_ID+'.json'));simulation=load_model(output/(SIMULATION_ID+'.json'))
    calibration_model=load_model(output/(CALIBRATION_ID+'.json'))
    rows,residuals,meta=dataset(settings['holdoutSeason'],settings,output);graded=[r for r in rows if r['outcome'] is not None]
    if max(historical['trainedThrough'],simulation['trainedThrough'])>=min(r['date'] for r in graded):raise ValueError('Model fit overlaps holdout')
    if any(l['latestHistoryDate']>=r['date'] for r in rows for l in r['legs']):raise ValueError('Feature date leakage')
    predictions,cost=predict(graded,historical,simulation,calibration_model);scores=evaluate(graded,predictions,settings)
    scored=[]
    for i,row in enumerate(graded):scored.append({**row,'predictions':{m:float(p[i]) for m,p in predictions.items()}})
    write_jsonl(output/'holdout-predictions.jsonl.gz',scored)
    print('Descriptive pair analysis (not used for model fitting)',flush=True)
    dev_rows=read_jsonl(output/f'tickets-{settings["developmentSeason"]}.jsonl.gz')
    dev_pairs,dev_counts=dependency_analysis(dev_rows,settings['developmentSeason'],settings)
    holdout_pairs,pair_counts=dependency_analysis(rows,settings['holdoutSeason'],settings)
    sensitivity={}
    for group in ('Overall','Legs 6','Legs 7','Legs 6–7'):
        selected=[i for i,r in enumerate(graded) if group=='Overall' or len(r['legs']) in ((6,7) if group=='Legs 6–7' else (int(group[-1]),))]
        y=np.asarray([graded[i]['outcome'] for i in selected]);base=np.asarray(predictions[BASELINE_ID])[selected];dates=[graded[i]['date'] for i in selected]
        sensitivity[group]={m:paired_interval(dates,(np.asarray(p)[selected]-y)**2-(base-y)**2,repetitions=settings['bootstrapRepetitions'],block_weeks=4,seed=settings['seed']) for m,p in predictions.items() if m!=BASELINE_ID}
    calibration_comparisons={}
    for group in ('Overall','Legs 6','Legs 7','Legs 6–7'):
        selected=[i for i,r in enumerate(graded) if group=='Overall' or len(r['legs']) in ((6,7) if group=='Legs 6–7' else (int(group[-1]),))]
        y=np.asarray([graded[i]['outcome'] for i in selected]);dates=[graded[i]['date'] for i in selected]
        reference=np.asarray(predictions[CALIBRATION_ID])[selected]
        calibration_comparisons[group]={m:paired_interval(dates,(np.asarray(predictions[m])[selected]-y)**2-(reference-y)**2,
            repetitions=settings['bootstrapRepetitions'],block_weeks=settings['bootstrapBlockWeeks'],seed=settings['seed']) for m in (HISTORICAL_ID,SIMULATION_ID)}
    # Fixed systematic sample, doubled draws and a second seed: numerical check,
    # not another hyperparameter search or a change to the primary predictions.
    sim=GameSimulator(simulation,draws=settings['simulationDraws']*2,seed=settings['seed']+1)
    selected=list(range(0,len(graded),max(1,len(graded)//500)))[:500]
    differences=[sim.predict(graded[i]['legs'])-predictions[SIMULATION_ID][i] for i in selected]
    numerical={'tickets':len(selected),'draws':settings['simulationDraws']*2,'seed':settings['seed']+1,
        'meanAbsoluteProbabilityDifference':float(np.mean(np.abs(differences))),'maximumAbsoluteProbabilityDifference':float(np.max(np.abs(differences))),
        'note':'Monte Carlo sensitivity only; model parameters and primary predictions unchanged.'}
    report={'schemaVersion':1,'generatedAt':timestamp(),'productionModel':BASELINE_ID,'productionChanged':False,'contracts':'hypothetical, no prices, no profitability evaluation',
        'chronology':'2023–24 context; chronological split within 2024–25; 2025–26 joint holdout; same-date outcomes excluded from every pregame feature',
        'settings':settings,'frozenAt':frozen['frozenAt'],'modelHashes':frozen['modelHashes'],'sourceHashes':source_hashes(),
        'versions':{'python':platform.python_version(),'numpy':np.__version__},'reportSourceHash':sha256(ROOT/'joint_report.py'),
        'development':frozen,'holdoutDataset':meta,'holdoutScores':scores,
        'comparisonsAgainstCalibrationOnly':calibration_comparisons,'predictionArchiveHash':sha256(output/'holdout-predictions.jsonl.gz'),'computationalCost':cost,'fourWeekBlockSensitivity':sensitivity,
        'simulationNumericalSensitivity':numerical,'dependencyCounts':{settings['developmentSeason']:dev_counts,settings['holdoutSeason']:pair_counts},
        'limitations':['Final/revised NBA history, not as-published snapshots.','No historical active rosters, injuries, starting lineups or sportsbook markets/prices.',
            'Candidate teams are inferred from earlier appearances; missing observations remain ungradable, not losses.',
            'Complete-case scores are conditional on every selected player appearing and may be affected by availability selection.',
            'Tickets overlap; block intervals are approximate, conditional on fitted models, and do not incorporate all fitting/model-selection uncertainty.',
            'Subgroup and dependency comparisons are exploratory, with no multiple-comparison correction.',
            'Pooled pairwise lift can reflect heterogeneity and selection as well as dependence; it is not causal or a complete joint model.',
            'The latent Gaussian simulation generates milestone outcomes, not validated basketball box scores; opponent negative same-stat dependence is restricted by the shared-factor structure.',
            'One held-out season and one synthetic selection policy cannot establish transport to the live optimizer or betting profitability.'],
        'recommendation':'Retain the production independence baseline. Research models require further frozen-season and actual-offered-market validation; no automatic promotion.'}
    write_json(output/'results.json',report)
    from joint_report import write_report
    write_report(report,dev_pairs+holdout_pairs,output)
    print('Joint report: '+str(output/'report.html'),flush=True)
    for group in ('Overall','Legs 6','Legs 7'):
        print(group,{m:round(s['brier'],6) for m,s in scores[group].items()},flush=True)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--stage',choices=('development','holdout','all'),default='all');parser.add_argument('--output',type=Path,default=DEFAULT_OUTPUT)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    if args.stage in ('development','all'):
        if args.stage=='all' and (args.output/'frozen-models.json').exists():print('Using already frozen development artifact',flush=True)
        else:development(args.output,DEFAULT_SETTINGS)
    if args.stage in ('holdout','all'):holdout(args.output)


if __name__=='__main__':main()
