"""Offline support-expansion study; no runtime/optimizer integration.

Run .venv/bin/python expanded_research.py --stage all
Re-running uses a frozen model. Development refuses retuning after comparison.
"""
import argparse
from collections import Counter,defaultdict
from datetime import datetime,timezone
import csv
import hashlib
import json
from pathlib import Path
import time
import numpy as np
from backtest import ROOT,load_season,previous_season,sha256
from joint_data import read_jsonl,write_jsonl,augment_opportunities,probability_at
from joint_models import logistic_predict,logit
from joint_evaluation import score
from recommendations import assess_leg,model_context,role_context
from shadow_audit import ReadOnlyStore
from shadow_diagnostics import paired_ready
from betlog import instant
from expanded_settings import SETTINGS
from expanded_features import FEATURE_NAMES,VERSION,profile,historical_leg,live_leg,context_leg,support,earlier
from expanded_data import generate,categories
from expanded_model import MODEL_ID,matrix,fit,predict_many,predict,save,load
from expanded_evaluation import evaluate,BASE,OLD,NEW

OUTPUT=ROOT/'reports/joint-probability-expanded'
COMPUTATION=('expanded_settings.py','expanded_features.py','expanded_data.py','expanded_model.py','expanded_evaluation.py','expanded_research.py',
             'recommendations.py','joint_data.py','joint_models.py','joint_evaluation.py','backtest.py','analytics.py','points.py')


def stamp():return datetime.now(timezone.utc).isoformat()
def write(path,data):Path(path).write_text(json.dumps(data,sort_keys=True,indent=2,allow_nan=False)+'\n')
def hashes():return {p:sha256(ROOT/p) for p in COMPUTATION}
def csv_file(path,rows):
    with Path(path).open('w',newline='') as stream:
        if not rows:return
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)


def inputs(season):
    # Offline only; a missing archive is an error, never a network ingestion.
    path=ROOT/f'data/backtests/nba_{season}_Regular_Season.json.gz'
    if not path.exists():raise ValueError('required_existing_archive_missing: '+season)
    logs,info=load_season(season);augment_opportunities(logs,path);return logs,info


def dataset(season,out,settings):
    current,info=inputs(season);prior,old_info=inputs(previous_season(season))
    event_data=json.loads((out/'roster-events.json').read_text());events=event_data['events']
    key={'settings':settings,'sourceHashes':hashes(),'archives':[info['sha256'],old_info['sha256']],'eventsSha256':sha256(out/'roster-events.json')}
    path=out/f'tickets-{season}.jsonl.gz';meta_path=out/f'dataset-{season}.json'
    if path.exists() and meta_path.exists():
        meta=json.loads(meta_path.read_text())
        if meta['key']==key and meta['ticketSha256']==sha256(path):
            print('Reuse expanded '+season,flush=True);return read_jsonl(path),meta,current,prior,info
    start=time.perf_counter()
    rows,summary=generate(current,prior,events,settings,lambda d,n,g:print(f'  {season} {d}: {n:,} synthetic / {g:,} complete appearances',flush=True))
    write_jsonl(path,rows)
    meta={'season':season,'key':key,'inputs':[old_info,info],'summary':summary,'ticketSha256':sha256(path),'generationSeconds':time.perf_counter()-start,
        'generated':len(rows),'gradable':sum(r['outcome'] is not None for r in rows),'ungradable':sum(r['outcome'] is None for r in rows),
        'sizes':{str(n):{'generated':sum(len(r['legs'])==n for r in rows),'gradable':sum(len(r['legs'])==n and r['outcome'] is not None for r in rows)} for n in range(2,9)}}
    write(meta_path,meta);return rows,meta,current,prior,info


def objective(rows,p):
    values=[np.mean([(q-r['outcome'])**2 for r,q in zip(rows,p) if len(r['legs'])==n]) for n in (6,7)]
    if not np.isfinite(values).all():raise ValueError('six_seven_development_validation_missing')
    return float(np.mean(values))


def development(out,settings):
    if (out/'results.json').exists() or (out/'frozen.json').exists():raise ValueError('experiment_already_frozen_do_not_retune')
    plan=json.loads((out/'experiment-plan.json').read_text())
    if plan['settings']!=settings:raise ValueError('predeclared_settings_mismatch')
    rows,meta,_,_,_=dataset(settings['developmentSeason'],out,settings)
    graded=[r for r in rows if r['outcome'] is not None];train=[r for r in graded if r['date']<settings['developmentSplit']]
    valid=[r for r in graded if r['date']>=settings['developmentSplit']]
    if not train or not valid or max(r['date'] for r in train)>=min(r['date'] for r in valid):raise ValueError('chronological_development_isolation_failed')
    print(f'Development: {len(train):,} train / {len(valid):,} chronological validation',flush=True)
    X=matrix(train);V=matrix(valid);trials=[];best=None;selected_predictions=None
    for form in settings['formulations']:
        for ridge in settings['ridgeGrid']:
            model=fit(train,X,ridge,form);p=predict_many(model,valid,V);value=objective(valid,p)
            result={'formulation':form,'ridge':ridge,'selectionSixSevenBrier':value,'overall':score(p,[r['outcome'] for r in valid]),
                'previouslyExcluded':score([q for r,q in zip(valid,p) if not r['originalSupported']],[r['outcome'] for r in valid if not r['originalSupported']])}
            trials.append(result);print(f'  {form} ridge={ridge}: 6/7 Brier {value:.8f}',flush=True)
            if best is None or value<best['selectionSixSevenBrier']:best=result;selected_predictions=p
    selected_validation=evaluate(valid,{BASE:[r['independence'] for r in valid],NEW:selected_predictions.tolist()},settings)
    model=fit(graded,matrix(graded),best['ridge'],best['formulation'])
    frozen_at=stamp();model.update(frozenAt=frozen_at,featureDefinitions={
        'structure':'Original 21 core structure/marginal/difficulty/minute features, omitting both shooting-opportunity fields entirely.',
        'roleContinuous':'Unique-player means: '+', '.join(__import__('expanded_features').CONTINUOUS),
        'roleIndicators':'Unique-player counts: '+', '.join(__import__('expanded_features').FLAGS),
        'counts':'Two explicit missing-season minute counts; latest-team/low-minute/role-change counts times baseline logit.',
        'source':'expanded_features.profile, features and live_leg; exact definitions pinned by source hashes; units minutes, counts, fraction change and days.',
        'startsAndInjuries':'Unavailable, not inferred or encoded from target-game totals.'},
        supportRestrictions={'ticketSizes':list(range(2,9)),'metrics':['PTS','REB','AST','FG3M'],'targets':settings['targets'],
            'minimumEarlierAppearances':5,'minimumRecentMinutes':5,'maximumHistoryAgeDays':365,
            'marginalRange':[.6,.95],'uniquePlayerStatPerGame':True,
            'team':'Known fixture membership from pregame dated transaction or strictly earlier observation; no appearance-based future assignment.',
            'structure':'All valid 2–8-leg core-stat structures; expanded deterministic sampler includes unconstrained/free and live-like combinations.',
            'missing':'Known absent seasons have explicit indicators. Absent source, role summary or complete current-team counts => unavailable.'},
        trainingMetadata={'season':settings['developmentSeason'],'datasetSha256':meta['ticketSha256'],'inputArchiveSha256':[x['sha256'] for x in meta['inputs']],
            'sourceHashes':hashes(),'rosterEventsSha256':sha256(out/'roster-events.json'),'selection':plan['selection'],'holdoutUsedForTuning':False,'forwardOutcomesUsedForTuning':False},
        validationResults={'period':'2024-25 chronological development validation only','selectedTrial':best,'cohorts':selected_validation},
        historicalComparison='2025-26 previously inspected holdout; results.json, not a new independent test',
        prospectiveActivation=False,reviewRequired=True)
    model_hash=save(out/(MODEL_ID+'.json'),model)
    frozen={'frozenAt':frozen_at,'modelId':MODEL_ID,'modelSha256':model_hash,'sourceHashes':hashes(),'settings':settings,
        'developmentDatasetSha256':meta['ticketSha256'],'selected':best,'trials':trials,'selectionObjective':plan['selection'],
        'chronology':{'trainThrough':max(r['date'] for r in train),'validationFrom':min(r['date'] for r in valid),'refitThrough':model['trainedThrough']},
        'holdoutUsedForTuning':False,'forwardOutcomesUsedForTuning':False,'prospectiveActivation':False}
    write(out/'frozen.json',frozen);print('FROZEN expanded model: '+model_hash,flush=True)
    return frozen


def enrich_original(rows,current,prior):
    cache={};result=[]
    for row in rows:
        legs=[]
        for old in row['legs']:
            key=(row['date'],old['playerId'],old['team'])
            if key not in cache:
                cur,past=earlier(current.get(old['playerId'],[]),prior.get(old['playerId'],[]),row['date'])
                cache[key]=(cur,past,profile(cur,past,old['team'],row['date']))
            cur,past,role=cache[key]
            expected=probability_at(cur,past,old['metric'],old['threshold'],bool(role['roleChanged']))
            if abs(expected-old['probability'])>1e-12:raise ValueError('original_marginal_changed')
            legs.append({**old,'role':role})
        result.append({**row,'legs':legs,'historyCategories':categories(legs),'originalSupported':True,'liveLike':False})
    return result


def parity(rows,current,prior,model):
    # Include every available size and each observed role category. Full live
    # context is tested for all histories; old saved-context reconstruction is
    # additionally tested only when that exact archive shape contains enough.
    chosen={}
    for row in rows:
        for category in row['historyCategories']+['all']:
            chosen.setdefault((len(row['legs']),category),row)
    cases=[];saved_cases=0;missing=Counter()
    for (size,category),row in sorted(chosen.items()):
        live=[];saved=[];saved_ok=True
        now=datetime.fromisoformat(row['date']+'T16:00:00+00:00')
        for l in row['legs']:
            cur,past=earlier(current.get(l['playerId'],[]),prior.get(l['playerId'],[]),row['date'])
            quote={**l,'decimal':1.5,'american':-200,'breakEven':100/1.5,'checkedAt':now.isoformat(),'startsAt':row['date']+'T23:59:59Z','gameStatus':1}
            rec=assess_leg(quote,model_context(row['date'],{'id':l['gameId']}),{'games':cur},{'games':past},now=now)
            quote['recommendation']=rec
            live.append(context_leg(quote,{'games':cur,'fetchedAt':now.isoformat()},{'games':past,'fetchedAt':now.isoformat()},now))
            games=[{k:g[k] for k in ('id','date','team','MIN','PTS','REB','AST','FG3M')} for g in (cur+past)[:10]]
            try:saved.append(live_leg(quote,{'earlier':games}))
            except ValueError as e:saved_ok=False;missing[str(e)]+=1
        actual=__import__('expanded_features').features(row['legs']);transformed=__import__('expanded_features').features(live)
        difference=float(np.max(np.abs(actual-transformed)))
        if difference>1e-12:raise AssertionError(('full_context_parity',category,difference))
        original_p=predict(model,row['legs']);live_p=predict(model,live)
        probability_difference=abs(original_p['probability']-live_p['probability']) if original_p['probability'] is not None else None
        if probability_difference is None or probability_difference>1e-12:raise AssertionError('expanded_inference_parity')
        saved_difference=None
        if saved_ok:
            saved_cases+=1;saved_difference=float(np.max(np.abs(actual-__import__('expanded_features').features(saved))))
            if saved_difference>1e-12:raise AssertionError(('saved_context_parity',category,saved_difference))
        cases.append({'ticketId':row['id'],'date':row['date'],'size':size,'category':category,'historicalFeatures':actual.tolist(),
            'liveFeatures':transformed.tolist(),'maxAbsoluteDifference':difference,'probabilityDifference':probability_difference,
            'savedArchivePathTested':saved_ok,'savedArchiveDifference':saved_difference})
    return {'featureVersion':VERSION,'featureNames':list(FEATURE_NAMES),'caseCount':len(cases),'savedContextCaseCount':saved_cases,
        'maxAbsoluteFeatureDifference':max(c['maxAbsoluteDifference'] for c in cases),'maxProbabilityDifference':max(c['probabilityDifference'] for c in cases),
        'tolerance':1e-12,'deterministicFeatureCountsExact':all(c['maxAbsoluteDifference']==0 for c in cases),
        'oldArchivePathUnavailableReasons':dict(missing),'cases':cases,
        'testOnlyScaffolding':'Historical parity fixtures have synthetic pregame clock and dummy readiness quote; never archived, never claimed historical prices.'}


def live_diagnostics(out,model):
    rows=ReadOnlyStore(out/'live-input-snapshot.sqlite3').records();output=[];profiles={}
    for row in rows:
        legs=[];errors=[]
        for l in row['legs']:
            ref=row['featureReferences'].get(l['key'])
            try:
                if not ref or not ref.get('valid'):raise ValueError('original_history_context_invalid')
                if any(instant(p['fetchedAt'])>instant(row['predictedAt']) for p in ref['provenance']):raise ValueError('history_available_after_prediction')
                value=live_leg(l,ref);legs.append(value);profiles[str(l['playerId'])]=value['role']
            except (ValueError,KeyError,TypeError) as error:errors.append(str(error))
        prediction=predict(model,legs) if not errors else {'status':'unavailable','probability':None,'reasons':sorted(set(errors))}
        output.append({'forecastId':row['id'],'identity':row['identity'],'primary':row['primary'],'eligible':row['eligible'],'book':row['book'],
            'size':len(row['legs']),'originalNumericalAvailable':row['dependency']['status']=='available',
            'originalPairedSupport':paired_ready(row),'expandedAvailable':prediction['status']=='available',
            'expandedProbability':prediction['probability'],'reasons':prediction['reasons'],'historyCategories':categories(legs) if legs else [],
            'originalPredictedAt':row['predictedAt'],'diagnosticScoredAt':stamp(),'prospectiveForecast':False})
    primary=[r for r in output if r['primary'] and r['eligible']]
    def coverage(items):
        n=len(items)
        return {'total':n,'originalNumerical':sum(r['originalNumericalAvailable'] for r in items),'originalSupported':sum(r['originalPairedSupport'] for r in items),
                'expandedSupported':sum(r['expandedAvailable'] for r in items),'percent':100*sum(r['expandedAvailable'] for r in items)/n if n else None,
                'unavailableReasons':dict(Counter(reason for r in items for reason in set(r['reasons'])))}
    summary={'snapshots':coverage([r for r in output if r['eligible']]),'primary':coverage(primary),
        'sixLegPrimary':coverage([r for r in primary if r['size']==6]),'sevenLegPrimary':coverage([r for r in primary if r['size']==7]),
        'sportsbooks':{b:coverage([r for r in primary if r['book']==b]) for b in ('fanduel','bet365')},
        'historyCategories':{c:coverage([r for r in primary if c in r['historyCategories']]) for c in sorted({c for r in primary for c in r['historyCategories']})},
        'uniquePlayerProfiles':profiles,'interpretation':'Retrospective feature-availability diagnostic after model freeze. Original predictions/times are untouched. No forward outcomes are read for fitting or accuracy.'}
    csv_file(out/'live-diagnostics.csv',[{**r,'reasons':'|'.join(r['reasons']),'historyCategories':'|'.join(r['historyCategories'])} for r in output])
    return summary


def write_scores(out,rows,predictions):
    csv_file(out/'scores.csv',[{'ticketId':r['id'],'date':r['date'],'size':len(r['legs']),'outcome':r['outcome'],'originalSupported':r['originalSupported'],
        'liveLike':r['liveLike'],'historyCategories':'|'.join(r['historyCategories']),'samplingCategories':'|'.join(r['samplingCategories']),
        'selectionFloors':'|'.join(map(str,r['selectionFloors'])),**{name:predictions[name][i] for name in predictions}} for i,r in enumerate(rows)])


def holdout(out):
    frozen=json.loads((out/'frozen.json').read_text());settings=frozen['settings']
    if frozen['sourceHashes']!=hashes():raise ValueError('expanded_computation_changed_after_freeze')
    model=load(out/(MODEL_ID+'.json'),frozen['modelSha256'])
    rows,meta,current,prior,info=dataset(settings['holdoutSeason'],out,settings);graded=[r for r in rows if r['outcome'] is not None]
    if model['trainedThrough']>=min(r['date'] for r in rows):raise ValueError('fit_overlaps_historical_comparison')
    if any(l['latestHistoryDate']>=r['date'] for r in rows for l in r['legs']):raise ValueError('target_date_feature_leakage')
    old=json.loads((ROOT/'reports/joint-probability-2025-26/historical-dependency-v1.json').read_text())
    predictions={BASE:[r['independence'] for r in graded],NEW:predict_many(model,graded,matrix(graded)).tolist(),
        OLD:[logistic_predict(old,r['legs']) if r['originalSupported'] else None for r in graded]}
    scores=evaluate(graded,predictions,settings);write_scores(out,graded,predictions)
    original=read_jsonl(ROOT/'reports/joint-probability-2025-26/tickets-2025-26.jsonl.gz')
    comparable=enrich_original([r for r in original if r['outcome'] is not None],current,prior)
    cp={BASE:[r['independence'] for r in comparable],OLD:[logistic_predict(old,r['legs']) for r in comparable],
        NEW:predict_many(model,comparable,matrix(comparable)).tolist()}
    legacy_scores=evaluate(comparable,cp,settings,legacy=True)
    feature_audit=parity(rows,current,prior,model);live=live_diagnostics(out,model)
    write(out/'feature-audit.json',feature_audit)
    excluded=scores['B previously-excluded']['scores'];legacy=legacy_scores['Original comparable holdout']['scores']
    improve=all(excluded[NEW][k]<excluded[BASE][k] for k in ('brier','logLoss'))
    preserve=(legacy[NEW]['brier']-legacy[OLD]['brier']<=settings['originalPopulationBrierTolerance']
              and legacy[NEW]['logLoss']-legacy[OLD]['logLoss']<=settings['originalPopulationLogLossTolerance'])
    recommendation={'excludedImprovesBothScores':improve,'originalComparableNoMaterialPointDegradation':preserve,
        'liveCoverageIncreases':live['primary']['expandedSupported']>live['primary']['originalSupported'],
        'recommendReviewForProspectivePilot':bool(improve and preserve and live['primary']['expandedSupported']>live['primary']['originalSupported']),
        'automaticallyActivated':False,'strictDependenceCompleteIndependentEvidence':False,
        'criteria':'Predeclared point-score screen; not a proved non-inferiority test or a model-promotion decision.'}
    result={'modelId':MODEL_ID,'generatedAt':stamp(),'frozenAt':frozen['frozenAt'],'modelSha256':frozen['modelSha256'],'settings':settings,'development':frozen,
        'historicalComparisonStatus':settings['holdoutStatus'],'dataset':meta,'scores':scores,'originalComparableScores':legacy_scores,
        'liveCoverage':live,'featureParitySummary':{k:v for k,v in feature_audit.items() if k!='cases'},'recommendation':recommendation,
        'productionChanged':False,'shadowIntegrationEnabled':False,
        'limitations':['Previously inspected 2025-26 comparison, not a new independent validation.',
            'Synthetic overlapping milestones are not historical sportsbook offerings or executable prices; no ROI or profitability claim.',
            'Final/revised NBA game logs and selected historical transaction facts, not complete as-published roster/injury/lineup archives.',
            'Dated trade events are a selected convenience sample; after an unrecorded move the latest known affiliation can be stale.',
            'Complete-case scores condition on every selected player appearing with the assigned team; missing/DNP/unknown totals are never losses.',
            'Prior-only/current-only evidence is explicit. Historical known-empty seasons differ from unavailable source logs.',
            'Approximate temporal/player cluster intervals do not eliminate all cross-time player dependence. Shared player/game/date overlap can connect the whole sample.',
            'Many overlapping descriptive subgroup comparisons; no multiplicity correction or accounting for all model-selection uncertainty.',
            'Current archive is one FanDuel slate of six-leg tickets. No seven-leg or bet365 primary coverage evidence.',
            'Current archive scores are retrospective diagnostics after freeze, even if games were still pending. They never replace original forecasts.']}
    comparisons=[]
    for source,table in [('expanded',scores),('original-comparable',legacy_scores)]:
        for cohort,c in table.items():
            for name,comp in c['comparisons'].items():
                for metric,v in comp['metrics'].items():
                    ci=v['twoWeekInterval'] or {};four=v['fourWeekInterval'] or {};player=v['playerClusterSensitivity'] or {}
                    comparisons.append({'population':source,'cohort':cohort,'comparison':name,'metric':metric,'n':c['tickets'],'dates':c['dates'],
                        'difference':v['difference'],'relativeImprovement':v['relativeImprovement'],'twoWeekLower':ci.get('lower'),'twoWeekUpper':ci.get('upper'),
                        'fourWeekLower':four.get('lower'),'fourWeekUpper':four.get('upper'),'playerLower':player.get('lower'),'playerUpper':player.get('upper'),
                        'strictOverlapComponents':c['strictOverlapComponents']})
    csv_file(out/'model-comparison.csv',comparisons)
    coverage=[]
    for scope,items in [('historical_generated',rows),('historical_gradable',graded),('historical_original_comparable',comparable)]:
        for n in (0,6,7):
            selected=[r for r in items if not n or len(r['legs'])==n]
            coverage.append({'scope':scope,'group':'all' if not n else str(n)+' legs','denominator':len(selected),
                'originalSupported':sum(r['originalSupported'] for r in selected),'expandedSupported':sum(not support(r['legs'],settings['targets']) for r in selected)})
    for group,c in [('primary',live['primary']),('six_leg_primary',live['sixLegPrimary']),('seven_leg_primary',live['sevenLegPrimary']),
                    *[('book_'+k,v) for k,v in live['sportsbooks'].items()],*[('history_'+k,v) for k,v in live['historyCategories'].items()]]:
        coverage.append({'scope':'live_retrospective','group':group,'denominator':c['total'],'originalSupported':c['originalSupported'],'expandedSupported':c['expandedSupported']})
    csv_file(out/'coverage.csv',coverage);write(out/'results.json',result)
    from expanded_report import report
    report(result,out)
    print(json.dumps({'recommendation':recommendation,'primaryCoverage':live['primary'],'previouslyExcluded':{m:{k:s[k] for k in ('n','brier','logLoss','ece')} for m,s in excluded.items()}}),flush=True)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--stage',choices=('development','holdout','all'),default='all');p.add_argument('--output',type=Path,default=OUTPUT);a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    if a.stage=='development' or a.stage=='all' and not (a.output/'frozen.json').exists():development(a.output,SETTINGS)
    if a.stage in ('holdout','all'):holdout(a.output)

if __name__=='__main__':main()
