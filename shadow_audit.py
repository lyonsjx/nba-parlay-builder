"""Reproducible read-only audit of prospective snapshots and frozen features.

Parity fixtures use synthetic clocks/offers solely to exercise the live API
shape. They are never sent to the collector and are not historical quotes.
"""
import argparse
from collections import Counter,defaultdict
from contextlib import contextmanager
from datetime import datetime,timezone
import csv
import gzip
import io
import hashlib
import json
from pathlib import Path
import sqlite3
import numpy as np

from backtest import load_season,previous_season
from betlog import instant
from joint_data import read_jsonl,augment_opportunities,pregame_legs,schedule_from_logs,DEFAULT_SETTINGS
from joint_models import features,logistic_predict,FEATURE_NAMES
from recommendations import assess_leg,model_context
from shadow_forecasts import ShadowStore,Controls,contract
from shadow_models import FrozenDependency,history_feature,digest,EXPECTED_HASH
from shadow_diagnostics import coverage,diagnose,diagnostic_csv
from shadow_support import families

ROOT=Path(__file__).resolve().parent
OUTPUT=ROOT/'reports/shadow-validation/audit'


def write(path,value):Path(path).write_text(json.dumps(value,indent=2,sort_keys=True,allow_nan=False)+'\n')
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class ReadOnlyStore(ShadowStore):
    def __init__(self,path):self.path=Path(path);self.controls=Controls()
    @contextmanager
    def connect(self):
        db=sqlite3.connect(f'file:{self.path}?mode=ro',uri=True);db.row_factory=sqlite3.Row
        try:yield db
        finally:db.close()


def historical_inputs():
    result={}
    for season in ('2023-24','2024-25','2025-26'):
        # Existing archives only: this audit must never initiate ingestion.
        path=ROOT/f'data/backtests/nba_{season}_Regular_Season.json.gz'
        if not path.exists():raise ValueError('Required existing NBA archive missing: '+str(path))
        logs,info=load_season(season);augment_opportunities(logs,path)
        with gzip.open(path,'rt') as f:raw=json.load(f)
        aux=defaultdict(dict)
        for r in raw['rows']:
            if all(r.get(k) is not None for k in ('FGA','FTA','TOV')):aux[str(r['PLAYER_ID'])][str(r['GAME_ID'])]={k:r[k] for k in ('FGA','FTA','TOV')}
        result[season]=(logs,info,aux,raw)
    return result


def parity(inputs=None):
    inputs=inputs or historical_inputs();model=FrozenDependency();cases=[];distributions={}
    for season in ('2024-25','2025-26'):
        tickets=read_jsonl(ROOT/f'reports/joint-probability-2025-26/tickets-{season}.jsonl.gz')
        chosen={};sizes=Counter();graded=Counter();topology=Counter();ranges=defaultdict(list)
        for r in tickets:
            n=len(r['legs']);sizes[n]+=1
            if not families(r['legs']):raise AssertionError('Original generated ticket outside original families')
            topology['|'.join(families(r['legs']))]+=1
            if r['outcome'] is None:continue
            graded[n]+=1
            for l in r['legs']:
                for k in ('probability','recentMinutes','relativeDifficulty','opportunitiesPerMinute'):ranges[k].append(l[k])
            for category in r['samplingCategories']:chosen.setdefault((n,category),r)
        current,info,aux,_=inputs[season];prior,prior_info,prior_aux,_=inputs[previous_season(season)]
        fixtures={f['id']:f for f in schedule_from_logs(current)}
        distributions[season]={'generated':sum(sizes.values()),'graded':sum(graded.values()),'generatedBySize':dict(sizes),'gradedBySize':dict(graded),
            'topologyFamilies':dict(topology),'featureRanges':{k:{'min':min(v),'max':max(v)} for k,v in ranges.items()},'inputSha256':info['sha256']}
        for (n,category),ticket in sorted(chosen.items()):
            day=ticket['date'];now=datetime.fromisoformat(day+'T16:00:00+00:00');live=[];records={};leg_differences=[]
            for expected in ticket['legs']:
                pid=expected['playerId'];cur=[g for g in current.get(pid,[]) if g['date']<day];old=[g for g in prior.get(pid,[]) if g['date']<day]
                fixture=fixtures[expected['gameId']]
                generated=pregame_legs(pid,fixture,cur,old,DEFAULT_SETTINGS)
                original=next(l for l in generated if l['metric']==expected['metric'] and l['threshold']==expected['threshold'])
                for k in ('probability','relativeDifficulty','recentMinutes','opportunitiesPerMinute'):assert abs(original[k]-expected[k])<=1e-12,(ticket['id'],k)
                # Synthetic price and clock scaffolding exercise normal readiness
                # checks; none of these offers are claimed real or archived.
                row={'book':'fanduel','gameId':expected['gameId'],'playerId':pid,'team':expected['team'],
                    'opponent':next(t for t in fixture['teams'] if t!=expected['team']),
                    'metric':expected['metric'],'threshold':expected['threshold'],'gameStatus':1,
                    'startsAt':day+'T23:59:59+00:00','checkedAt':now.isoformat(),'american':-200,'decimal':1.5,'breakEven':100/1.5}
                cur_data={'season':season,'seasonType':'Regular Season','seasonFirstDate':info['firstDate'],'games':cur,'auxiliary':aux.get(pid,{}),'fetchedAt':now.isoformat()}
                old_data={'season':previous_season(season),'seasonType':'Regular Season','games':old,'auxiliary':prior_aux.get(pid,{}),'fetchedAt':now.isoformat()}
                row['recommendation']=assess_leg(row,model_context(day,{'id':expected['gameId']}),cur_data,old_data,now=now);row['key']=contract(row)
                record=history_feature(row,cur_data,old_data,now);assert record.get('available'),record
                live.append(row);records[row['key']]=record
                leg_differences.append({k:abs(record['leg'][k]-expected[k]) for k in ('probability','relativeDifficulty','recentMinutes','opportunitiesPerMinute')})
            predicted=model.predict(live,records);assert predicted['status']=='available',predicted
            historical=features(ticket['legs']);actual=np.asarray(predicted['featureVector']);differences=np.abs(actual-historical)
            deterministic=[0,1,2,10,11,12,13]
            assert np.array_equal(actual[deterministic],historical[deterministic])
            assert np.max(differences)<=1e-12
            original_probability=logistic_predict(model.model,ticket['legs']);assert abs(predicted['probability']-original_probability)<=1e-12
            cases.append({'season':season,'ticketId':ticket['id'],'date':day,'size':n,'category':category,'featureNames':list(FEATURE_NAMES),
                'historicalFeatures':historical.tolist(),'liveFeatures':actual.tolist(),'absoluteDifferences':differences.tolist(),
                'maxFeatureDifference':float(differences.max()),'legDifferences':leg_differences,
                'historicalProbability':original_probability,'liveProbability':predicted['probability'],
                'probabilityDifference':abs(predicted['probability']-original_probability),'exactDeterministicFeatures':True,
                'support':predicted['support']['status']})
    return {'artifactSha256':EXPECTED_HASH,'modelId':'historical-dependency-v1','featureNames':list(FEATURE_NAMES),
        'cases':cases,'caseCount':len(cases),'maxAbsoluteFeatureDifference':max(c['maxFeatureDifference'] for c in cases),
        'maxProbabilityDifference':max(c['probabilityDifference'] for c in cases),'floatingAbsoluteTolerance':1e-12,
        'toleranceRationale':'float64 summation order and percent-to-fraction round-trip; integer/categorical counts require exact equality',
        'testOnlyScaffolding':'Synthetic pregame clock and a dummy offer only exercise live readiness. No historic sportsbook prices, forecasts or outcomes are invented.',
        'historicalDistributions':distributions}


def audit_captures(rows,inputs):
    model=FrozenDependency();available_checks=[];missing=[]
    source_rows={}
    for season,(_,info,_,raw) in inputs.items():
        source_rows[season]=({(str(r['PLAYER_ID']),str(r['GAME_ID'])):r for r in raw['rows']},info,raw['fetchedAt'])
    for r in rows:
        if r['dependency']['status']=='available':
            saved=r['dependency'];legs=[]
            for row in r['legs']:
                f=r['featureReferences'][row['key']];earlier=f['earlier']
                legs.append({'gameId':row['gameId'],'playerId':row['playerId'],'team':row['team'],'metric':row['metric'],'threshold':row['threshold'],
                    'probability':row['recommendation']['estimatedHit']/100,
                    'relativeDifficulty':row['threshold']/max(.5,sum(g[row['metric']] for g in earlier)/len(earlier)),
                    'recentMinutes':sum(g['MIN'] for g in earlier)/len(earlier),
                    'opportunitiesPerMinute':sum((g['opportunityInputs']['FGA']+.44*g['opportunityInputs']['FTA']+g['opportunityInputs']['TOV'])/g['MIN'] for g in earlier)/len(earlier)})
            vector=features(legs);difference=float(np.max(np.abs(vector-np.asarray(saved['featureVector']))))
            p=logistic_predict(model.model,legs);assert difference<=1e-12;assert abs(p-saved['probability'])<=1e-12
            available_checks.append({'forecastId':r['id'],'maxFeatureDifference':difference,'probabilityDifference':abs(p-saved['probability'])})
        else:
            needed=[]
            for row in r['legs']:
                f=r['featureReferences'][row['key']]
                for g in f['earlier']:
                    if g['opportunityInputs'] is not None:continue
                    season=next((s for s in source_rows if (row['playerId'],g['id']) in source_rows[s][0]),None)
                    raw,info,fetched=(source_rows[season] if season else ({},None,None));source=raw.get((row['playerId'],g['id']))
                    matches=bool(source and source['GAME_DATE'][:10]==g['date'] and source['TEAM_ABBREVIATION']==g['team'] and all(source[k]==g[k] for k in ('MIN','PTS','REB','AST','FG3M')))
                    before_capture=bool(fetched and instant(fetched)<=instant(r['predictedAt']))
                    needed.append({'playerId':row['playerId'],'gameId':g['id'],'fields':['FGA','FTA','TOV'],'exactStoredCountsAndMinutesMatch':matches,
                        'archiveExistedBeforeCapture':before_capture,'archiveSha256':info['sha256'] if info else None})
            missing.append({'forecastId':r['id'],'rootCauseCategory':'B: historical feature-capture omission; recovery already implemented',
                'operationalCategory':'A: required inputs absent in original stored capture','recoverableFromAlreadyExistingArchive':all(x['exactStoredCountsAndMinutesMatch'] and x['archiveExistedBeforeCapture'] for x in needed),
                'missingInputs':needed,'noRetrospectivePredictionWritten':True})
    return {'recordedAvailablePredictionChecks':available_checks,'recordedMissingCaptureChecks':missing}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--input',type=Path,default=OUTPUT/'input-snapshot.sqlite3');args=parser.parse_args()
    OUTPUT.mkdir(parents=True,exist_ok=True);store=ReadOnlyStore(args.input);rows=store.records();inputs=historical_inputs()
    result=parity(inputs);capture_checks=audit_captures(rows,inputs);result.update(capture_checks)
    write(OUTPUT/'feature-parity.json',result);write(OUTPUT/'coverage.json',coverage(rows))
    excluded=[r for r in rows if not diagnose(r)['pairedReadyBeforeSettlement']]
    raw=list(csv.DictReader(io.StringIO(diagnostic_csv(excluded))))
    missing_by_id={m['forecastId']:m for m in capture_checks['recordedMissingCaptureChecks']}
    for item in raw:
        missing=missing_by_id.get(item['forecastId']);d=diagnose(next(r for r in rows if r['id']==item['forecastId']))
        categories=sorted({r['category'] for r in d['checkedSupport']['reasons']+d['checkedSupport']['unverifiedChecks']})
        if missing and missing['recoverableFromAlreadyExistingArchive']:
            categories.append('B: feature-capture omission (already fixed)')
            item['auditRootCauseExplanation']='Prior NBA opportunity inputs existed before capture but were not retained/recovered by the original live adapter; immutable original remains unavailable.'
        else:item['auditRootCauseExplanation']='; '.join(sorted({r['code'] for r in d['checkedSupport']['reasons']+d['checkedSupport']['unverifiedChecks']}))
        item['auditRootCauseCategories']='|'.join(categories)
    with (OUTPUT/'exclusions.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(raw[0]) if raw else []);writer.writeheader();writer.writerows(raw)
    write(OUTPUT/'record-diagnostics.json',[diagnose(r) for r in rows])
    print(json.dumps({'snapshots':len(rows),'parityCases':result['caseCount'],'maxFeatureDifference':result['maxAbsoluteFeatureDifference'],
        'maxProbabilityDifference':result['maxProbabilityDifference'],'capturedAvailableChecked':len(capture_checks['recordedAvailablePredictionChecks']),
        'missingRecoverable':sum(r['recoverableFromAlreadyExistingArchive'] for r in capture_checks['recordedMissingCaptureChecks'])}))

if __name__=='__main__':main()
