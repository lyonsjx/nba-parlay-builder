"""Read-only regressions plus reproducibility evidence for expanded research.

Run original replays and both test suites first, as documented in completion.md.
This never changes fitted artifacts, production inputs or shadow forecasts.
"""
import csv
import gc
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import urllib.request
import numpy as np
from expanded_research import OUTPUT,ROOT,hashes,inputs,enrich_original,stamp
from expanded_model import MODEL_ID,load,fit,matrix,predict_many
from expanded_evaluation import BASE,OLD,NEW
from expanded_features import FEATURE_NAMES
from joint_data import read_jsonl
from joint_models import logistic_predict


def read(path):return json.loads(Path(path).read_text())
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,data):Path(path).write_text(json.dumps(data,sort_keys=True,indent=2,allow_nan=False)+'\n')
def csv_write(path,rows):
    with Path(path).open('w',newline='') as stream:
        w=csv.DictWriter(stream,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def get(path):
    with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=30) as response:return json.load(response)


def main():
    out=OUTPUT;result=read(out/'results.json');frozen=read(out/'frozen.json');model_path=out/(MODEL_ID+'.json')
    model=load(model_path,frozen['modelSha256']);assert hashes()==frozen['sourceHashes']
    protected=read(out/'protected-before.json');assert all(sha(ROOT/p)==v for p,v in protected.items())
    old_hash=sha(ROOT/'reports/joint-probability-2025-26/historical-dependency-v1.json')
    assert old_hash=='5204f8a98715f90b4d6d5bf3b00f6566a4884b7ed6e9cbd32e7936cc2356cf18'
    # Exact selected-development refit, with no changed hyperparameters and no
    # holdout data. Compare only, never save/replace the frozen artifact.
    development=read_jsonl(out/'tickets-2024-25.jsonl.gz');complete=[r for r in development if r['outcome'] is not None]
    again=fit(complete,matrix(complete),model['ridge'],model['formulation'])
    differences={k:float(np.max(np.abs(np.array(again[k])-np.array(model[k])))) for k in ('coefficients','mean','scale')}
    assert max(differences.values())<=1e-12
    del development,complete;gc.collect()
    # Preserve original A/B replay numbers, including deterministic archives.
    before=read(out/'original-joint-before.json');current=read(ROOT/'reports/joint-probability-2025-26/results.json')
    keys=[k for k in current if k not in ('generatedAt','computationalCost')]
    assert all(before[k]==current[k] for k in keys)
    assert current['predictionArchiveHash']==sha(ROOT/'reports/joint-probability-2025-26/holdout-predictions.jsonl.gz')
    individual=read(ROOT/'reports/joint-probability-2025-26/individual-regression/verification.json')
    assert individual['unchanged'] and individual==read(out/'original-individual-before.json')
    # Existing pre-instrumentation fixture, synthetic and separate from bets.
    fixture=out/'optimizer-baseline.json'
    if not fixture.exists():shutil.copyfile(ROOT/'.cache/shadow-optimizer-before.json',fixture)
    code="""
import fs from 'node:fs';import assert from 'node:assert/strict';
import {optimizeParlays} from './web/parlay-optimizer.mjs';
const s=JSON.parse(fs.readFileSync('reports/joint-probability-expanded/optimizer-baseline.json','utf8'));
assert.deepEqual(optimizeParlays(s.input),s.result);
const {researchSample,sampling,...production}=optimizeParlays({...s.input,researchSampleLimit:12});
assert.deepEqual(production,s.result);console.log('Exact production optimizer regression passed.');
"""
    optimizer=subprocess.run(['node','--input-type=module','-e',code],cwd=ROOT,text=True,capture_output=True,check=True)
    # Additional ticket-level predictions/losses for the unchanged comparison
    # population, not reselected after viewing expanded model performance.
    cur,_=inputs('2025-26');prior,_=inputs('2024-25')
    original=[r for r in read_jsonl(ROOT/'reports/joint-probability-2025-26/tickets-2025-26.jsonl.gz') if r['outcome'] is not None]
    original=enrich_original(original,cur,prior);p=predict_many(model,original,matrix(original))
    old=read(ROOT/'reports/joint-probability-2025-26/historical-dependency-v1.json');records=[]
    for row,value in zip(original,p):
        entry={'ticketId':row['id'],'date':row['date'],'size':len(row['legs']),'outcome':row['outcome']}
        probabilities={BASE:row['independence'],OLD:logistic_predict(old,row['legs']),NEW:float(value)}
        for name,prob in probabilities.items():
            q=min(1-1e-12,max(1e-12,prob));y=row['outcome']
            entry[name]=prob;entry[name+'_brier']=(prob-y)**2;entry[name+'_logLoss']=-(y*math.log(q)+(1-y)*math.log1p(-q))
        records.append(entry)
    csv_write(out/'original-comparable-scores.csv',records)
    del original,records,cur,prior;gc.collect()
    # Make legitimate missing seasonal means explicit alongside parity evidence.
    audit=read(out/'feature-audit.json');profiles=list(result['liveCoverage']['uniquePlayerProfiles'].values())
    audit['availability']={'livePrimary':result['liveCoverage']['primary'],'liveUniquePlayers':len(profiles),
        'livePlayersWithoutPriorSeason':sum(p['priorMinutes'] is None for p in profiles),
        'livePlayersWithoutCurrentSeason':sum(p['currentSeasonMinutes'] is None for p in profiles),
        'opportunityInputsRequired':False,'missingSeasonMeans':'Known absence only, neutral code plus explicit missing indicators.',
        'sourceMissing':'An absent source or unrecorded required summary is unavailable, never assumed empty.',
        'savedArchiveMaximumFeatureDifference':max(c['savedArchiveDifference'] for c in audit['cases'] if c['savedArchiveDifference'] is not None)}
    write(out/'feature-audit.json',audit)
    # Verify that the original immutable payloads and primary timestamps survive.
    def original_rows(path):
        db=sqlite3.connect(f'file:{path}?mode=ro',uri=True)
        try:return {r[0]:r for r in db.execute('SELECT id,payload,predicted_at,is_primary FROM forecasts')}
        finally:db.close()
    snapshot=original_rows(out/'live-input-snapshot.sqlite3');live=original_rows(ROOT/'data/shadow_forecasts.sqlite3')
    assert all(live[k]==v for k,v in snapshot.items())
    api=get('/api/shadow/report');health=get('/api/health')
    assert health['ok'] and api['modelIntegrityError'] is None and api['settlementService']['error'] is None
    assert api['dependencyCoverage']['policyVersion']=='historical-generator-support-v2'
    py=(ROOT/'.cache/expanded-python-tests.txt').read_text();js=(ROOT/'.cache/expanded-javascript-tests.txt').read_text()
    match=re.search(r'Ran (\d+) tests .*?\n\nOK\s*$',py,re.S);jmatch=re.search(r'pass (\d+)\n.*fail 0',js)
    assert match and jmatch
    logs={'python-tests.txt':'expanded-python-tests.txt','javascript-tests.txt':'expanded-javascript-tests.txt','development.log':'expanded-development.log',
          'historical-comparison.log':'expanded-historical-comparison.log','original-joint-replay.log':'expanded-original-joint-replay.log',
          'original-individual-replay.log':'expanded-original-individual-replay.log'}
    for target,source in logs.items():shutil.copyfile(ROOT/'.cache'/source,out/target)
    verification={'verifiedAt':stamp(),'status':'passed','tests':{'python':int(match[1]),'javascript':int(jmatch[1]),'total':int(match[1])+int(jmatch[1]),'failed':0},
        'model':{'id':MODEL_ID,'sha256':sha(model_path),'frozenHashMatches':True,'featureCount':len(model['featureNames']),
            'version':model['featureVersion'],'selectedFormulation':model['formulation'],'selectedRidge':model['ridge'],
            'sameDevelopmentRefitMaximumDifference':differences,'originalFrozenModelSha256':old_hash,'originalModelUnchanged':True},
        'chronology':{'selectionOnly2024_25':True,'trainedThrough':model['trainedThrough'],'holdoutPreviouslyInspected':True,'noForwardOutcomesUsed':True,
                      'modelFrozenBeforeExpandedHoldoutComparison':True,'liveArchiveScoresAreRetrospectiveOnly':True},
        'reproducibility':{'originalJointExactKeys':keys,'originalJointPredictionSha256':current['predictionArchiveHash'],'individual':individual,
                           'productionOptimizerExact':True,'samplingDoesNotAffectRecommendations':True},
        'protectedSourceSha256':protected,'originalShadowPayloadsTimesAndPrimaryUnchanged':len(snapshot),'existingShadowSystemOperational':True,
        'existingShadowModelsNotReplaced':True,'existingShadowCoverage':api['dependencyCoverage']['primary'],'expandedShadowIntegrationEnabled':False,
        'featureParity':{k:audit[k] for k in ('caseCount','savedContextCaseCount','maxAbsoluteFeatureDifference','maxProbabilityDifference','tolerance','availability')},
        'sourceHashes':hashes(),'reportSourceSha256':sha(ROOT/'expanded_report.py'),'verificationSourceSha256':sha(ROOT/'verify_expanded_research.py'),
        'notes':['Empty, unobserved cohorts report null metrics; the exploratory evaluator emits NumPy empty-slice warnings for those cohorts, not invalid model predictions.',
                 'All calendar/player intervals remain approximate; strict shared-player/game/date inference has one component for major cohorts.',
                 'No production, optimizer, original frozen-model or shadow-scoring source was edited. README and new isolated research files only.'],
        'liveInputSnapshotSha256':sha(out/'live-input-snapshot.sqlite3'),
        'artifacts':{p.name:sha(p) for p in out.iterdir() if p.is_file() and not p.name.endswith(('.sqlite3','-wal','-shm')) and p.name!='verification.json'}}
    write(out/'verification.json',verification)
    print(json.dumps({'tests':verification['tests'],'unchangedOriginalFiles':len(protected),'unchangedShadowRecords':len(snapshot),
        'expandedArtifact':verification['model']['sha256'],'developmentRefitDifferences':differences,'originalBacktestsReproduced':True}))

if __name__=='__main__':main()
