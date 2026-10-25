"""Outcome-blind, read-only research inventory for the selected-game Lab audit."""
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone
import argparse, hashlib, json, sqlite3, subprocess
from recommendations import posterior_parameters
from replay_core import validate_case, digest

ROOT = Path(__file__).resolve().parent
VERSION = 'recommendation-quality-audit-v1'
SOURCES = ('web/lab-frontier.mjs','web/automatic-optimizer.mjs','web/candidate-pool.mjs',
           'web/sgp-compatibility.mjs','web/sgp-pricing.mjs','web/lab-pricing.mjs',
           'web/points-math.mjs','web/ticket-funding.mjs','web/interactive-evidence.mjs',
           'selected_game_lab.py','selected_game_worker.py','automatic_parlay.py',
           'recommendations.py','parlay_service.py','shadow_pilot.py')

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def readonly(path):
    db=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    db.row_factory=sqlite3.Row
    def guard(action,table,column,*_):
        return sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_READ and (table in ('final_games','settlement_events','bet_events','bets','forecasts','mh_contracts') or column in ('settlement','outcome','state')) else sqlite3.SQLITE_OK
    db.set_authorizer(guard)
    return db

def arithmetic(rows):
    failures=[];tested=0;support=Counter()
    for row in rows:
        r=row['recommendation'];cur=r.get('current',{});old=r.get('prior',{})
        if not all(k in s for s in (cur,old) for k in ('hits','n')):
            support['missingCounts']+=1;continue
        a,b,strength=posterior_parameters(cur['hits'],cur['n'],old['hits'],old['n'],r['roleChanged'])
        tested+=1
        if abs(a/(a+b)*100-r['estimatedHit'])>1e-8 or strength!=r['priorGames'] or cur['n']+strength!=r['effectiveGames']:failures.append(row['id'])
        support['roleChanged']+=bool(r.get('roleChanged'));support['effectiveBelow10']+=r.get('effectiveGames',0)<10
        support['below80']+=r['estimatedHit']<80;support['negativeMeanEdge']+=r.get('edge',0)<0
    return {'tested':tested,'failures':failures,'descriptiveCounts':dict(support),'scope':'Arithmetic from archived sufficient statistics, not independent verification of historical NBA games or team identities.'}

def inventory(snapshot,out,cases_path):
    out.mkdir(parents=True,exist_ok=True)
    receipt=json.loads((snapshot/'OFFHOST-VERIFIED.json').read_text());assert receipt['status']=='VERIFIED'
    verified={}
    for name in ('automatic_parlay.sqlite3','market_coverage.sqlite3','sgp_pricing_research.sqlite3','sgp_compatibility.sqlite3'):
        path=snapshot/name;h=sha(path)
        if h!=receipt['databases'][name]['sha256']:raise ValueError('Snapshot hash mismatch: '+name)
        with readonly(path) as db:integrity=[r[0] for r in db.execute('PRAGMA integrity_check')]
        if integrity!=['ok']:raise ValueError('Snapshot integrity failure: '+name)
        verified[name]={'sha256':h,'bytes':path.stat().st_size,'integrity':integrity[0]}
    cases=json.loads(cases_path.read_text())
    for case in cases:
        validate_case(case)
        if case['inputHash']!=digest({k:v for k,v in case.items() if k!='inputHash'}):raise ValueError('Archived case hash mismatch')
    runs=[]
    with readonly(snapshot/'automatic_parlay.sqlite3') as db:
        for row in db.execute('select id,book,slate,payload from runs order by rowid'):
            p=json.loads(row['payload']);runs.append({'id':row['id'],'book':row['book'],'slate':row['slate'],'version':p.get('version'),'gameId':p.get('gameId'),'games':len(p.get('games',[]))})
    coverage=[]
    with readonly(snapshot/'market_coverage.sqlite3') as db:
        for case in cases:
            at=datetime.fromisoformat(case['informationCutoff']).timestamp();profiles=[]
            for metric in ('PTS','REB','AST','FG3M'):
                r=db.execute('select recorded_at,profile from snapshots where book=? and game_id=? and metric=? and recorded_at<=? order by recorded_at desc limit 1',(case['book'],case['gameId'],metric,at)).fetchone()
                if not r:profiles.append({'metric':metric,'status':'no-earlier-profile'});continue
                p=json.loads(r['profile']);profiles.append({'metric':metric,'recordedAt':r['recorded_at'],'ageAtDecisionSeconds':at-r['recorded_at'],'status':p.get('status'),'counts':p.get('counts'),'reasons':p.get('reasons'),'providerCompletenessVerified':p.get('providerCompletenessVerified')})
            coverage.append({'id':case['id'],'profiles':profiles,'archivedCoverage':case['marketCoverage'],'metrics':dict(Counter(r['metric'] for r in case['rows'])),'players':len({r['playerId'] for r in case['rows']}),'arithmetic':arithmetic(case['rows'])})
    quotes=[];issues=Counter()
    with readonly(snapshot/'sgp_pricing_research.sqlite3') as db:
        for row in db.execute('select o.payload,s.active,s.comparable,s.eligible,s.duplicate_of,s.conflict from pricing_observations o join pricing_samples s on s.id=o.id order by o.observed_at,o.id'):
            p=json.loads(row['payload']);issues.update(p.get('issues',[]))
            q={k:p.get(k) for k in ('id','book','gameId','gameDate','observedAt','actualPreBoostDecimal','individualProduct','ratio','legCount','pricingComparable','trainingEligible','verificationStatus','issues','sourceType','ticketId','terms','compatibilityStatus','features')}
            q.update({k:row[k] for k in ('active','comparable','eligible','duplicate_of','conflict')})
            tips=[l.get('startsAt') for l in p.get('legs',[])]
            try:q['pregameAtObservation']=bool(tips) and all(datetime.fromisoformat(t.replace('Z','+00:00'))>datetime.fromisoformat(p['observedAt'].replace('Z','+00:00')) for t in tips)
            except (AttributeError,TypeError,ValueError,KeyError):q['pregameAtObservation']=None
            if q['active'] and q['comparable']:
                independent=p['individualProduct'];actual=p['actualPreBoostDecimal']
                q['ratioRecomputed']=actual/independent
                q['hypothetical25Return']=25*independent;q['quoted25Return']=25*actual
                q['cashReturnDifference25']=25*(actual-independent)
                q['ratioChecks']=abs(q['ratioRecomputed']-p['ratio'])<1e-10
            quotes.append(q)
    with readonly(snapshot/'sgp_compatibility.sqlite3') as db:observation_count=db.execute('select count(*) from observations').fetchone()[0]
    model=json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles']
    preservation={f:sha(ROOT/f) for f in dict.fromkeys([*SOURCES,*model])}
    if any(preservation[f]!=h for f,h in model.items()):raise ValueError('Frozen source drift')
    result={'version':VERSION,'generatedAt':datetime.now(timezone.utc).isoformat(),'machine':'Black-Box','gitHead':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),'snapshot':{'generation':receipt['generation'],'createdAt':receipt['createdAt'],'verifiedAt':receipt['verifiedAt'],'databases':verified,'crossDatabaseAtomic':False},'input':{'path':str(cases_path),'sha256':sha(cases_path),'cases':len(cases),'dateGroups':len({c['slate'] for c in cases}),'rows':sum(len(c['rows']) for c in cases)},'historicalRuns':runs,'coverage':coverage,'compatibilityObservations':observation_count,'quoteIssueCounts':dict(issues),'quotes':quotes,'preservationHashes':preservation,'outcomesRead':False,'outcomeEvaluation':'Withheld: current prospective period remains reserved. No outcome queries or efficacy tests.'}
    (out/'inventory.json').write_text(json.dumps(result,indent=2)+'\n')
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--snapshot',type=Path,required=True);parser.add_argument('--cases',type=Path,default=ROOT/'reports/recommendation-replay/cases.json');parser.add_argument('--output',type=Path,default=ROOT/'reports/recommendation-quality-audit');args=parser.parse_args()
    r=inventory(args.snapshot,args.output,args.cases)
    print(json.dumps({'rows':r['input']['rows'],'cases':r['input']['cases'],'quoteComparisons':sum(q['active'] and q['comparable'] for q in r['quotes']),'bayesianFailures':sum(len(c['arithmetic']['failures']) for c in r['coverage'])}))
