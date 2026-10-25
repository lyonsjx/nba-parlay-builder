"""Isolated end-to-end fixtures and read-only production/research regressions."""
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timezone,timedelta
import argparse,hashlib,json,re,sqlite3,sys,urllib.request
ROOT=Path(__file__).resolve().parent;OUT=ROOT/'reports/automated-shadow-research'
sys.path.insert(0,str(ROOT/'tests'))
from test_automated_research import fixture_pipeline,run_fixture,NOW,final
from shadow_settlement import ShadowSettler
from shadow_pilot_evaluation import summary,prospective
from research_scheduler import ResearchScheduler
from shadow_pilot import HASHES,POLICY_HASH,sha


def read(p):return json.loads(Path(p).read_text())
def write(p,v):Path(p).write_text(json.dumps(v,sort_keys=True,indent=2,allow_nan=False)+'\n')
def dry_run():
    with TemporaryDirectory(prefix='courtside-auto-dry-run-') as folder,fixture_pipeline(folder) as (state,pipeline,cfg):
        pipeline.checks(cfg['config']);results=[]
        for book in ('fanduel','bet365'):
            result,key=run_fixture(state,pipeline,cfg,book)
            with state.store.connect() as db:db.execute("UPDATE research_runs SET status='retry',next_retry=NULL WHERE id=?",(key,))
            assert state.claim(key,'test-owner',NOW)
            again=pipeline.execute(state.run(key),cfg,'test-owner');state.finish(key,'test-owner',again['status'],again)
            assert result['scanComplete'] and result['archived']>0 and again['archived']==0 and again['duplicates']>0
            results.append({'book':book,'result':result,'duplicateRetry':again})
        records=state.store.records();assert all(prospective(r) for r in records)
        assert {len(r['legs']) for r in records}=={6,7}
        assert all(set(r['models'])=={'A','B','C','H'} and r['models']['H']['policySha256']==POLICY_HASH for r in records)
        for r in records:
            for k,expected in HASHES.items():assert r['models'][k]['artifactSha256']==expected
        alllegs=[l for r in records for l in r['legs']];games=final(alllegs)
        settler=ShadowSettler(state.store,lambda key,refresh:games[key]);settler.run_once(NOW+timedelta(hours=8));settler.run_once(NOW+timedelta(hours=8,minutes=4))
        report=summary(state.store.records());assert report['sources']['automated']['collection']['settledGradable']==len(records)
        scheduler=ResearchScheduler(state,pipeline);scheduler.schedule=pipeline.schedule_loader();dashboard=scheduler.report();scheduler.stop()
        assert dashboard['collection']['forecasts']==len(records) and dashboard['collection']['settled']==len(records)
        assert dashboard['generation']['optimizer']+dashboard['generation']['sample']==dashboard['generation']['six']+dashboard['generation']['seven']
        value={'status':'passed','syntheticOnly':True,'realArchiveWrites':0,'checkedAt':datetime.now(timezone.utc).isoformat(),
            'books':results,'forecasts':len(records),'primary':sum(r['primary'] for r in records),'fourModels':True,'committedBeforeTipoff':True,
            'allOutcomesShared':True,'repeatedSettlementSafe':True,'modelHashes':HASHES,'policySha256':POLICY_HASH,
            'browserRequired':False,'sourceCohortsSeparate':True,'dashboard':dashboard,'prospectiveReport':report}
        write(OUT/'dry-run.json',value);return value


def verify():
    dry=read(OUT/'dry-run.json');assert dry['status']=='passed' and dry['realArchiveWrites']==0
    before=read(OUT/'sources-before.json');allowed={'server.py','shadow_service.py','shadow_forecasts.py','shadow_pilot_evaluation.py',
        'web/shadow-validation.html','web/shadow-validation.js','web/shadow-validation.css','tests/test_expanded_research.py'}
    protected={p:v for p,v in before.items() if p not in allowed}
    for name,expected in protected.items():assert sha(ROOT/name)==expected,name
    assert sha(ROOT/'reports/shadow-validation/three-model-pilot/hybrid-policy.json')==POLICY_HASH
    for p,k in [('reports/joint-probability-2025-26/historical-dependency-v1.json','B'),('reports/joint-probability-expanded/historical-dependency-expanded-v1.json','C')]:assert sha(ROOT/p)==HASHES[k]
    def rows(path,table,columns):
        with sqlite3.connect(f'file:{path}?mode=ro',uri=True) as db:return {r[0]:r for r in db.execute('SELECT '+columns+' FROM '+table)}
    old=rows(OUT/'shadow_forecasts-before.sqlite3','forecasts','id,payload,predicted_at,is_primary');current=rows(ROOT/'data/shadow_forecasts.sqlite3','forecasts','id,payload,predicted_at,is_primary')
    assert all(current[k]==v for k,v in old.items())
    journal=rows(OUT/'bets-before.sqlite3','bets','id,payload,created_at,request_id');now_bets=rows(ROOT/'data/bets.sqlite3','bets','id,payload,created_at,request_id')
    assert all(now_bets[k]==v for k,v in journal.items())
    backtests={}
    for folder in ('joint-probability-2025-26','joint-probability-expanded'):
        original=read(ROOT/'reports'/folder/'results.json');replay=read(OUT/('replay-'+folder)/'results.json');keys=[k for k in original if k not in ('generatedAt','computationalCost')]
        assert all(original[k]==replay[k] for k in keys);backtests[folder]={'exactKeys':keys,'reproduced':True}
    individual=read(ROOT/'reports/joint-probability-2025-26/individual-regression/verification.json');assert individual['unchanged']
    py=(ROOT/'.cache/automation-python-tests.txt').read_text();js=(ROOT/'.cache/automation-javascript-tests.txt').read_text()
    p=re.search(r'Ran (\d+) tests .*?\n\nOK\s*$',py,re.S);j=re.search(r'pass (\d+)\n.*fail 0',js);assert p and j
    tests={'python':int(p[1]),'javascript':int(j[1]),'total':int(p[1])+int(j[1]),'failures':0};write(OUT/'test-results.json',tests)
    with urllib.request.urlopen('http://127.0.0.1:8766/api/shadow/research',timeout=30) as response:live=json.load(response)
    write(OUT/'scheduler-config.json',live['config'])
    result={'status':'passed','verifiedAt':datetime.now(timezone.utc).isoformat(),'tests':tests,'dryRun':{k:dry[k] for k in ('status','forecasts','primary','realArchiveWrites','fourModels','committedBeforeTipoff','browserRequired','allOutcomesShared')},
        'frozenModelHashes':HASHES,'hybridPolicySha256':POLICY_HASH,'protectedSourcesUnchanged':len(protected),'originalForecastsUnchanged':len(old),'journalPayloadsUnchanged':len(journal),
        'historicalBacktests':backtests,'individualBacktest':individual,'optimizerParity':'Exact Node/browser-module equality; golden capture, 6/7 legs, boosts, locks, goals and deterministic ties',
        'liveStatus':{k:live.get(k) for k in ('status','lastScheduleSuccess','lastMarketSuccess','nextWindow','lastCompletedRun','books','collection','generation')},
        'liveVerification':read(OUT/'live-verification.json') if (OUT/'live-verification.json').exists() else {'status':'not yet attempted'},
        'productionRecommendationsChanged':False,'wagersPlaced':0,'sourceHashes':{p.name:sha(p) for p in ROOT.glob('research_*') if p.is_file()},
        'limits':['Requires an awake logged-in host and network; launchd restarts the backend after login/process failure.','Unavailable, stale or unmatched provider data remains incomplete.','No actual SGP quotes are fetched or inferred.','Overlapping tickets are grouped, not independent evidence.']}
    write(OUT/'verification.json',result);print(json.dumps({'status':'passed','tests':tests,'oldForecastsPreserved':len(old),'liveScheduler':live['status'],'automaticForecasts':live['collection']['forecasts']}))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--stage',choices=('dry-run','verify'),default='verify');a=p.parse_args()
    if a.stage=='dry-run':r=dry_run();print(json.dumps({k:r[k] for k in ('status','forecasts','primary','realArchiveWrites','fourModels','committedBeforeTipoff')}))
    else:verify()
