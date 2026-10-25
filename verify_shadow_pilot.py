"""Read-only regressions plus isolated temporary-DB pilot verification.

Replays must be run into the completion report's replay directories first.
Never puts synthetic tickets into data/shadow_forecasts.sqlite3.
"""
from datetime import datetime,timezone,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
import urllib.request

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'reports/shadow-validation/three-model-pilot'
sys.path.insert(0,str(ROOT/'tests'))
from test_shadow_pilot import fixture,data,NOW
from test_shadow import final
from shadow_forecasts import ShadowStore
from shadow_pilot import ProspectiveModels,PILOT_ID,POLICY_HASH,EXPANDED_HASH,EXPECTED_HASH,sha
from shadow_pilot_evaluation import summary,prospective
from shadow_settlement import ShadowSettler


def read(path):return json.loads(Path(path).read_text())
def write(path,value):Path(path).write_text(json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n')
def rows(path,table,columns):
    with sqlite3.connect(f'file:{path}?mode=ro',uri=True) as db:return {r[0]:r for r in db.execute(f'SELECT {columns} FROM {table}')}


def synthetic():
    with TemporaryDirectory(prefix='courtside-pilot-verification-') as folder:
        store=ShadowStore(Path(folder)/'synthetic.sqlite3');models=ProspectiveModels();checks=[]
        assert not models.errors
        for kind,selected,n,offset in (('original','B',6,0),('expanded','C',7,10),('outside','A',6,20)):
            legs,context=fixture(kind,n,offset);request=data(store,legs,context)
            first=store.archive(request,models.original,NOW,pilot=models);again=store.archive(request,models.original,NOW+timedelta(seconds=1),pilot=models)
            assert first['stored']==1 and again['stored']==0 and again['duplicates']==1
            record=next(r for r in store.records() if r['identity']==__import__('shadow_forecasts').identity(legs))
            assert prospective(record) and record['primary'] and record['models']['H']['selectedKey']==selected
            checks.append({'fixture':kind,'legs':n,'hybridSelected':selected,'allPredictionsSharedSnapshot':len({m['snapshotSha256'] for m in record['models'].values()})==1,
                'models':{k:{q:m.get(q) for q in ('modelId','status','probability','artifactSha256','support')} for k,m in record['models'].items()},'duplicateSuppressed':True})
        all_legs=[l for r in store.records() for l in r['legs']];games=final(all_legs)
        ShadowSettler(store,lambda key,refresh:games[key]).run_once(NOW+timedelta(hours=8))
        report=summary(store.records())
        assert report['collection']['primary']==3 and report['collection']['settledGradable']==3
        assert report['hybridSelections']=={'B':1,'C':1,'A':1}
        assert {k:v['eligible']['numerator'] for k,v in report['coverage'].items()}=={'A':3,'B':1,'C':2,'H':3}
        assert report['cohorts']['D All eligible prospective']['pairs']['A vs B']['tickets']==1
        assert report['cohorts']['D All eligible prospective']['pairs']['A vs C']['tickets']==2
        assert report['cohorts']['D All eligible prospective']['pairs']['A vs H']['tickets']==3
        write(OUT/'synthetic-report.json',report)
        return {'isolatedTemporaryDatabaseOnly':True,'syntheticRealArchiveWrites':0,'cases':checks,'coverage':report['coverage'],'hybridSelections':report['hybridSelections']}


def main():
    checks=synthetic();manifest=read(OUT/'model-manifest.json');assert sha(OUT/'hybrid-policy.json')==POLICY_HASH
    before=read(OUT/'sources-before.json')
    authorized={'shadow_forecasts.py','shadow_service.py','shadow_evaluation.py','shadow_diagnostics.py','web/shadow-validation.html','web/shadow-validation.js','web/shadow-validation.css','tests/test_expanded_research.py'}
    unchanged={name:expected for name,expected in before.items() if name not in authorized}
    for name,expected in unchanged.items():assert sha(ROOT/name)==expected,name
    assert sha(ROOT/'reports/joint-probability-2025-26/historical-dependency-v1.json')==EXPECTED_HASH
    assert sha(ROOT/'reports/joint-probability-expanded/historical-dependency-expanded-v1.json')==EXPANDED_HASH
    # Every historical fitted artifact, dataset and result file stays untouched.
    for name,expected in read(OUT/'research-before.json').items():assert sha(ROOT/name)==expected,name
    old=read(ROOT/'reports/joint-probability-2025-26/results.json');replay=read(OUT/'replay-joint-probability-2025-26/results.json')
    joint_keys=[k for k in old if k not in ('generatedAt','computationalCost')]
    assert all(old[k]==replay[k] for k in joint_keys)
    c_before=read(ROOT/'reports/joint-probability-expanded/results.json');c_replay=read(OUT/'replay-joint-probability-expanded/results.json')
    c_keys=[k for k in c_before if k!='generatedAt']
    assert all(c_before[k]==c_replay[k] for k in c_keys)
    for name in ('scores.csv','model-comparison.csv','coverage.csv'):
        assert sha(ROOT/'reports/joint-probability-expanded'/name)==sha(OUT/'replay-joint-probability-expanded'/name),name
    individual=read(ROOT/'reports/joint-probability-2025-26/individual-regression/verification.json');assert individual['unchanged']
    code="""import fs from 'node:fs';import assert from 'node:assert/strict';import {optimizeParlays} from './web/parlay-optimizer.mjs';
const saved=JSON.parse(fs.readFileSync('reports/joint-probability-expanded/optimizer-baseline.json'));
assert.deepEqual(optimizeParlays(saved.input),saved.result);
const {researchSample,sampling,...production}=optimizeParlays({...saved.input,researchSampleLimit:12});assert.deepEqual(production,saved.result);"""
    subprocess.run(['node','--input-type=module','-e',code],cwd=ROOT,check=True)
    initial=rows(OUT/'before.sqlite3','forecasts','id,payload,predicted_at,is_primary');current=rows(ROOT/'data/shadow_forecasts.sqlite3','forecasts','id,payload,predicted_at,is_primary')
    assert all(current[key]==value for key,value in initial.items())
    bets_before=rows(OUT/'bets-before.sqlite3','bets','id,payload,request_id,created_at,archived');bets_after=rows(ROOT/'data/bets.sqlite3','bets','id,payload,request_id,created_at,archived')
    assert all(bets_after[key]==value for key,value in bets_before.items())
    py=(ROOT/'.cache/pilot-python-tests.txt').read_text();js=(ROOT/'.cache/pilot-javascript-tests.txt').read_text()
    python=re.search(r'Ran (\d+) tests .*?\n\nOK\s*$',py,re.S);javascript=re.search(r'pass (\d+)\n.*fail 0',js)
    assert python and javascript
    with urllib.request.urlopen('http://127.0.0.1:8766/api/shadow/report',timeout=30) as response:api=json.load(response)
    assert api['modelIntegrityError'] is None and not any(api['pilotIntegrityErrors'].values())
    assert api['prospectiveComparison']['pilotId']==PILOT_ID
    activation=read(OUT/'activation.json')
    result={'status':'passed','verifiedAt':datetime.now(timezone.utc).isoformat(),'collectionStartedAt':activation['collectionStartedAt'],
        'pilotId':PILOT_ID,'policySha256':POLICY_HASH,'modelHashes':{'B':EXPECTED_HASH,'C':EXPANDED_HASH},
        'tests':{'python':int(python[1]),'javascript':int(javascript[1]),'total':int(python[1])+int(javascript[1]),'failures':0},
        'syntheticVerification':checks,'regressions':{'individualBacktest':individual,'originalJointExactKeys':joint_keys,
            'expandedResearchExactKeys':c_keys,'expandedScoresCoverageAndComparisonByteIdentical':True,'noModelRefitting':True,
            'optimizerExactWithSamplingOnAndOff':True,'unchangedProductionFrozenAndExistingTestSources':len(unchanged),
            'existingForecastPayloadsTimestampsAndPrimaryFlagsUnchanged':len(initial),'existingBetJournalPayloadsUnchanged':len(bets_before)},
        'liveCollection':api['prospectiveComparison']['collection'],'liveCoverage':api['prospectiveComparison']['coverage'],
        'schemaChange':'Additive pilot_commits table; v2 contexts/forecasts only for new post-activation captures; old payloads untouched.',
        'settlement':api['settlementService'],'productionChanged':False,'sourceHashes':{p:sha(ROOT/p) for p in ('shadow_pilot.py','shadow_pilot_evaluation.py','shadow_forecasts.py','shadow_service.py','shadow_evaluation.py','shadow_diagnostics.py','web/shadow-validation.html','web/shadow-validation.js','tests/test_shadow_pilot.py','verify_shadow_pilot.py')},
        'limitations':['No accuracy or betting profitability conclusion from the empty/small prospective sample.','Strict shared-player/game/date grouping may suppress intervals for a whole season.','All collection still requires normal pregame Parlay Lab generation while the local server runs.']}
    write(OUT/'verification.json',result)
    print(json.dumps({'status':result['status'],'tests':result['tests'],'preservedForecasts':len(initial),'livePilot':result['liveCollection']}))

if __name__=='__main__':main()
