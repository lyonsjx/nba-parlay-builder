"""Research-only, chronological strategy simulation; production never imports it."""
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime, timezone
from contextlib import contextmanager
import argparse, hashlib, json, math, os, re, shutil, sqlite3, statistics, subprocess, tempfile, time
from replay_core import (RESERVED_FROM, assert_generation_input, contract, day, digest,
                         encode, instant, number, overlap_groups, paired_comparison,
                         grouped_interval, scores, validate_case, validate_row)

ROOT=Path(__file__).resolve().parent
VERSION='strategy-simulation-v1'
CORE_FIELDS={'PTS':'points','REB':'reboundsTotal','AST':'assists','FG3M':'threePointersMade'}

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

@contextmanager
def connect(path,labels=False):
    db=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro&immutable=1',uri=True);db.row_factory=sqlite3.Row
    def guard(action,table,column,*_):
        if action!=sqlite3.SQLITE_READ:return sqlite3.SQLITE_OK
        if table in ('bets','bet_events','settlement_events') or column in ('settlement','state'):return sqlite3.SQLITE_DENY
        if table=='final_games' and column=='payload' and not labels:return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    db.set_authorizer(guard)
    try:yield db
    finally:db.close()

def audit(snapshot,out):
    snapshot=Path(snapshot);out=Path(out);out.mkdir(parents=True,exist_ok=True)
    receipt=json.loads((snapshot/'OFFHOST-VERIFIED.json').read_text());assert receipt['status']=='VERIFIED'
    inputs={}
    for name in ('shadow_forecasts.sqlite3','exact_shadow.sqlite3','sgp_pricing_research.sqlite3'):
        path=snapshot/name;value=sha(path)
        if value!=receipt['databases'][name]['sha256']:raise ValueError('Snapshot hash mismatch: '+name)
        with connect(path) as db:integrity=[r[0] for r in db.execute('PRAGMA integrity_check')]
        if integrity!=['ok']:raise ValueError('Database integrity failure: '+name)
        inputs[name]={'sha256':value,'bytes':path.stat().st_size,'integrity':'ok'}
    earliest={};rejected=Counter();contexts=[];all_valid=0
    with connect(snapshot/'shadow_forecasts.sqlite3') as db:
        for row in db.execute('select id,created_at,payload from contexts order by created_at,id'):
            c=json.loads(row['payload']);groups=defaultdict(list);bad=Counter()
            for key,r in c.get('rows',{}).items():
                try:reasons=validate_row(r,row['created_at'],c['slate'],c['book'],str(r.get('gameId')),c.get('features',{}).get(key,{}))
                except (TypeError,ValueError,KeyError):reasons=['invalid-context']
                if reasons:bad.update(reasons);continue
                clean={k:r.get(k) for k in ('id','book','gameId','gameLabel','playerId','name','team','metric','threshold','american','decimal','startsAt','checkedAt','updatedAt','gameStatus','priceStale','offerUnavailable','recommendation')}
                assert_generation_input(clean);groups[r['gameId']].append(clean)
            rejected.update(bad);all_valid+=sum(len(v) for v in groups.values())
            contexts.append({'id':row['id'],'createdAt':row['created_at'],'slate':c.get('slate'),'book':c.get('book'),'archivedRows':len(c.get('rows',{})),'validatedRows':sum(len(v) for v in groups.values()),'rejected':dict(bad)})
            for game,rows in groups.items():
                case={'id':digest([row['id'],game,c['book']]),'contextId':row['id'],'book':c['book'],'gameId':game,'slate':c['slate'],'informationCutoff':row['created_at'],'rows':sorted(rows,key=contract),'sourceGraph':{'originalHashes':c.get('codeHashes',{}),'originalInvocationReproducible':False},'marketCoverage':{'archivedRows':sum(r.get('gameId')==game for r in c['rows'].values()),'validatedRows':len(rows),'categories':[v for v in c.get('coverage',[]) if v.get('gameId')==game],'providerCompleteness':'unknown'},'historicalAvailability':'Not retained; no later availability reports added','evaluationReserved':c['slate']>=RESERVED_FROM}
                try:validate_case(case)
                except ValueError:rejected['invalid-case']+=1;continue
                case['inputHash']=digest(case);key=(c['slate'],c['book'],game)
                if key not in earliest:earliest[key]=case
    cases=[earliest[k] for k in sorted(earliest)]
    finals={}
    for name in ('shadow_forecasts.sqlite3','exact_shadow.sqlite3'):
        with connect(snapshot/name) as db:
            finals[name]=[dict(r) for r in db.execute('select game_id,checked_at from final_games order by game_id')]
    protected=json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'];protected={**protected,**{f:sha(ROOT/f) for f in ('web/lab-frontier.mjs','web/automatic-optimizer.mjs','web/candidate-pool.mjs','web/sgp-compatibility.mjs','selected_game_lab.py','replay_core.py','replay_audit.py','replay_research.py','replay_policies.mjs')}}
    if any(sha(ROOT/f)!=h for f,h in protected.items()):raise ValueError('Protected source drift')
    result={'version':VERSION,'generation':receipt['generation'],'snapshotCreatedAt':receipt['createdAt'],'offhostVerifiedAt':receipt['verifiedAt'],'inputs':inputs,'crossDatabaseAtomic':False,'contexts':contexts,'rejectedRowsByReason':dict(rejected),'allValidatedRowsAcrossContexts':all_valid,'eligibleCases':len(cases),'caseDateCounts':dict(Counter(c['slate'] for c in cases)),'uniqueGames':len({c['gameId'] for c in cases}),'caseRows':sum(len(c['rows']) for c in cases),'reservedCases':sum(c['evaluationReserved'] for c in cases),'nonReservedCases':sum(not c['evaluationReserved'] for c in cases),'finalCacheInventory':finals,'outcomePayloadsRead':False,'oldSeasons':'Historical 2024–25/2025–26 player-game and synthetic research archives do not contain actual contemporaneous sportsbook market pools; no odds reconstructed.','selection':'First valid context per book/game/slate, no outcome-based ranking or sampling','protectedHashes':protected}
    (out/'cases.json').write_text(json.dumps(cases,indent=2)+'\n');(out/'eligibility-audit.json').write_text(json.dumps(result,indent=2)+'\n')
    return cases,result

def sandbox(path):
    path=Path(path);seen=set();queue=['strategy_policies.mjs','reports/strategy-simulation/runner.mjs']
    while queue:
        name=queue.pop()
        if name in seen:continue
        seen.add(name);raw=(ROOT/name).read_text();dest=path/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(raw)
        for rel in re.findall(r'''(?:from\s*|import\s*)['"](\.[^'"]+\.m?js)['"]''',raw):
            queue.append(str((ROOT/name).parent.joinpath(rel).resolve().relative_to(ROOT)))
    return {f:sha(ROOT/f) for f in sorted(seen)}

def generate(cases,out):
    out=Path(out)
    if (out/'selections.json').exists():raise ValueError('Selection results already exist; reproduce in a fresh directory')
    records=[];start=time.monotonic()
    with tempfile.TemporaryDirectory(prefix='courtside-strategy-inputs-') as temporary:
        temp=Path(temporary).resolve();sources=sandbox(temp)
        lock={'version':VERSION,'protocolSha256':sha(out/'protocol.json'),'inputSha256':sha(out/'cases.json'),'sourceHashes':sources,'generationInputHasOutcomes':False,'networkOrWritesAllowed':False,'nodeVersion':subprocess.check_output(['node','--version'],text=True).strip(),'startedAt':datetime.now(timezone.utc).isoformat()}
        (out/'generation-lock.json').write_text(json.dumps(lock,indent=2)+'\n')
        env={k:v for k,v in os.environ.items() if 'KEY' not in k and not k.startswith('COURTSIDE_')};env['UV_THREADPOOL_SIZE']='1'
        for c in cases:
            validate_case(c)
            if c['inputHash']!=digest({k:v for k,v in c.items() if k!='inputHash'}):raise ValueError('Case input hash changed')
            raw=encode(c)
            if len(raw.encode())>16*1024*1024:raise ValueError('Case exceeds 16MiB; do not truncate candidate pool')
            cmd=['node','--permission','--allow-fs-read='+str(temp),'--max-old-space-size=512',str(temp/'reports/strategy-simulation/runner.mjs')]
            p=subprocess.run(cmd,input=raw,capture_output=True,text=True,cwd=temp,env=env,timeout=60)
            if p.returncode:raise RuntimeError('Isolated strategy worker failed: '+p.stderr[:700])
            records.extend(json.loads(p.stdout));print('Selected',c['slate'],c['book'],c['gameId'],len(c['rows']),'contracts',flush=True)
    (out/'selections.json').write_text(json.dumps(records,indent=2)+'\n')
    (out/'generation-receipt.json').write_text(json.dumps({'lockedSelectionSha256':sha(out/'selections.json'),'inputSha256':sha(out/'cases.json'),'protocolSha256':sha(out/'protocol.json'),'wallSeconds':time.monotonic()-start,'records':len(records),'machine':'Black-Box','sourceHashes':sources,'outcomesRead':False},indent=2)+'\n')
    return records

def authorization(path=None):
    if path is None:return None
    value=json.loads(Path(path).read_text())
    if value.get('scope')!='strategy-simulation-only' or value.get('permission')!='outcome-evaluation-only' or value.get('authority')!='explicit-user-request' or not value.get('evidence'):raise ValueError('Explicit evaluation-only user authorization required')
    a=value['from'];b=value['through'];datetime.fromisoformat(a);datetime.fromisoformat(b)
    if a>b or a<'2026-07-01' or b>'2026-10-24':raise ValueError('Unknown outcome-release scope; implement a separately reviewed version')
    return {**value,'sha256':sha(path)}

def evaluation_allowed(record,permission=None):
    try:
        cutoff=instant(record['informationCutoff'])
        if any(instant(l['startsAt'])<=cutoff or l['gameId']!=record['gameId'] or l['book']!=record['book'] for l in record.get('selected',[])):return False
        dates=[record['slate'],day(record['informationCutoff']),*[day(l['startsAt']) for l in record.get('selected',[])]]
        return all(d<RESERVED_FROM or permission and permission['from']<=d<=permission['through'] for d in dates)
    except (ValueError,KeyError,TypeError):return False

def grade(record,games,permission=None):
    # This check precedes even one lookup into the label mapping.
    if not evaluation_allowed(record,permission):return {'outcomeStatus':'withheld-reserved-period','completeTicketOutcome':None,'legsHit':None}
    if not record.get('selected'):return {'outcomeStatus':'no-ticket','completeTicketOutcome':None,'legsHit':None}
    hits=[];reasons=[]
    for leg in record['selected']:
        game=games.get(leg['gameId'])
        if not game or game.get('id')!=leg['gameId'] or game.get('status')!=3 or game.get('_conflict'):
            reasons.append('missing-conflicting-or-incomplete-final');continue
        player=game.get('players',{}).get(str(leg['playerId']))
        if not player or player.get('played') is not True:
            reasons.append('missing-player-or-DNP');continue
        v=player.get('statistics',{}).get(CORE_FIELDS.get(leg['metric']))
        if not number(v) or v<0 or int(v)!=v:reasons.append('invalid-final-statistic');continue
        hits.append(int(v>=leg['threshold']))
    if reasons:return {'outcomeStatus':'ungradable','completeTicketOutcome':None,'legsHit':None,'gradingReasons':dict(Counter(reasons)),'partialGradedLegs':len(hits)}
    return {'outcomeStatus':'graded','completeTicketOutcome':int(all(hits)),'legsHit':sum(hits),'gradingBasis':'NBA final-box counts, conditional on appearance; not bookmaker cash settlement'}

def final_games(snapshot,records,permission=None):
    allowed={r['gameId'] for r in records if r.get('selected') and evaluation_allowed(r,permission)}
    games={};provenance=[]
    if not allowed:return games,provenance
    for name in ('shadow_forecasts.sqlite3','exact_shadow.sqlite3'):
        with connect(Path(snapshot)/name,labels=True) as db:
            for gid in sorted(allowed):
                row=db.execute('select checked_at,payload from final_games where game_id=?',(gid,)).fetchone()
                if not row:continue
                g=json.loads(row['payload']);fingerprint=digest({'id':g.get('id'),'status':g.get('status'),'players':{k:{'played':v.get('played'),'statistics':{f:v.get('statistics',{}).get(f) for f in CORE_FIELDS.values()}} for k,v in g.get('players',{}).items()}})
                if gid in games and games[gid].get('_fingerprint')!=fingerprint:games[gid]['_conflict']=True
                elif gid not in games:games[gid]={**g,'_fingerprint':fingerprint}
                provenance.append({'gameId':gid,'source':name+':final_games','checkedAt':row['checked_at'],'payloadSha256':hashlib.sha256(row['payload'].encode()).hexdigest(),'statisticFingerprint':fingerprint,'conflicting':games[gid].get('_conflict',False)})
    return games,provenance

def exact_quote(record,quotes):
    if not record.get('selected'):return None
    keys=lambda legs:sorted((str(l['gameId']),str(l['playerId']),l['metric'],l['threshold']) for l in legs)
    found=[];cut=instant(record['informationCutoff'])
    for q in quotes:
        if not q.get('pricingComparable') or q.get('book')!=record['book'] or keys(q.get('legs',[]))!=keys(record['selected']):continue
        terms=q.get('terms',{})
        if terms.get('funding')!='cash' or terms.get('stake')!=record['stake'] or terms.get('boost')!=record['boost']:continue
        try:
            at=instant(q['observedAt']);decimal=q['actualPreBoostDecimal']
            if at>cut or (cut-at).total_seconds()>900 or any(at>=instant(l['startsAt']) for l in record['selected']) or not number(decimal) or decimal<=1:continue
            prices={contract(l):(l.get('american'),l.get('decimal')) for l in q['legs']}
            if any(prices[contract(l)]!=(l.get('american'),l.get('decimal')) for l in record['selected']):continue
        except (ValueError,KeyError,TypeError):continue
        found.append({'id':q['id'],'observedAt':q['observedAt'],'decimal':decimal,'quotedReturn':record['stake']*decimal,'source':'Exact user-confirmed quote reference; execution and cash settlement not independently verified','executionVerified':False})
    return max(found,key=lambda q:q['observedAt']) if found else None

def drawdown(rows,basis='hypotheticalPayout'):
    selected=[r for r in rows if r.get('selected')];exposure=defaultdict(float)
    for r in selected:exposure[r['slate']]+=r['stake']
    base={'basis':'End-of-slate research scenario using '+basis,'virtualStake':sum(exposure.values()),'maximumSlateExposure':max(exposure.values(),default=0),'slateExposure':dict(sorted(exposure.items())),'actualWagers':False,'maximumPossibleScenarioLoss':sum(exposure.values()),'selectedTickets':len(selected),'unknownOutcomes':sum(r.get('completeTicketOutcome') not in (0,1) for r in selected),'series':[],'net':None,'maximumDrawdown':None,'dailyNetSD':None}
    if not selected:return {**base,'status':'no-tickets'}
    if base['unknownOutcomes'] or any(not number(r.get(basis)) for r in selected):return {**base,'status':'unavailable-incomplete-outcomes-or-prices'}
    daily=defaultdict(float)
    for r in selected:daily[r['slate']]+=(r[basis] if r['completeTicketOutcome'] else 0)-r['stake']
    cumulative=peak=dd=0.
    for d,net in sorted(daily.items()):
        cumulative+=net;peak=max(peak,cumulative);dd=max(dd,peak-cumulative);base['series'].append({'date':d,'net':net,'cumulative':cumulative,'drawdown':peak-cumulative})
    return {**base,'status':'hypothetical-scenario-only','net':cumulative,'maximumDrawdown':dd,'dailyNetSD':statistics.stdev(daily.values()) if len(daily)>1 else None,'intradayDrawdown':'Not inferred: no reliable within-slate result sequence or bankroll path'}

def summarize(records):
    policies=[];by=defaultdict(list)
    for r in records:by[r['policyId']].append(r)
    for key,rows in by.items():
        chosen=[r for r in rows if r.get('selected')];graded=[r for r in chosen if r.get('completeTicketOutcome') in (0,1)]
        prices=[{**r,'quotedPayout':r.get('actualQuote',{}).get('quotedReturn') if r.get('actualQuote') else None} for r in rows]
        interval=grouped_interval(graded,[r['completeTicketOutcome'] for r in graded])
        labels=overlap_groups(graded);strict=grouped_interval([{**r,'slate':'component-'+str(g)} for r,g in zip(graded,labels)],[r['completeTicketOutcome'] for r in graded]);strict['method']='Connected date/game/player component bootstrap sensitivity'
        average=lambda field:statistics.mean(r[field] for r in chosen) if chosen else None
        policies.append({'policyId':key,'inputCases':len(rows),'selectedTickets':len(chosen),'noTicket':len(rows)-len(chosen),'meanLegs':average('legCount'),'meanEstimatedProbability':average('estimatedProbability'),'meanHypotheticalReturn':average('hypotheticalPayout'),'meanQuotedReturn':statistics.mean(r['actualQuote']['quotedReturn'] for r in rows if r.get('actualQuote')) if any(r.get('actualQuote') for r in rows) else None,'matchingQuotes':sum(bool(r.get('actualQuote')) for r in rows),'thresholdSearchCompleted':sum(r['thresholdSearchProven'] for r in rows),'statuses':dict(Counter(r['outcomeStatus'] for r in rows)),'accuracy':scores(rows),'hitRateInterval':interval,'strictOverlapInterval':strict,'conditionalOutcomeVariance':statistics.variance(r['completeTicketOutcome'] for r in graded) if len(graded)>1 else None,'hypotheticalDrawdown':drawdown(rows),'quotedDrawdown':drawdown(prices,'quotedPayout')})
    comparisons=[paired_comparison(records,'flex-balanced',p['policyId']) for p in policies if p['policyId']!='flex-balanced']
    baseline={r['caseId']:r for r in by.get('flex-balanced',[])};pregame=[]
    for key,rows in by.items():
        if key=='flex-balanced':continue
        pairs=[(baseline[r['caseId']],r) for r in rows if r['caseId'] in baseline and r.get('selected') and baseline[r['caseId']].get('selected')]
        a=[x for x,y in pairs]
        pregame.append({'policyId':key,'pairedSelectedCases':len(pairs),'probabilityDifference':grouped_interval(a,[y['estimatedProbability']-x['estimatedProbability'] for x,y in pairs]),'hypotheticalReturnDifference':grouped_interval(a,[y['hypotheticalPayout']-x['hypotheticalPayout'] for x,y in pairs]),'interpretation':'Differences in archived model assumptions, not observed forecast accuracy or sportsbook value'})
    chronological=[]
    for label,predicate in [('early-input-audit',lambda d:d<='2026-10-22'),('development-description',lambda d:d=='2026-10-23'),('later-description',lambda d:d>='2026-10-24')]:
        group=[r for r in records if predicate(r['slate'])]
        chronological.append({'period':label,'dates':sorted({r['slate'] for r in group}),'accuracyByPolicy':{p:scores([r for r in group if r['policyId']==p]) for p in by},'warning':'Fixed policies, no tuning; previously inspected dates, not independent validation'})
    return {'version':VERSION,'policies':policies,'pairedComparisons':comparisons,'pregamePairedComparisons':pregame,'chronological':chronological,'scoredTickets':sum(r.get('completeTicketOutcome') in (0,1) for r in records),'dates':sorted({r['slate'] for r in records}),'independentValidation':False,'profitabilityEstablished':False,'productionChanges':False,'stakeChanges':False,'wagersPlaced':0}

def evaluate(snapshot,out,permission=None):
    out=Path(out);receipt=json.loads((out/'generation-receipt.json').read_text())
    audit=json.loads((out/'eligibility-audit.json').read_text())
    if any(sha(Path(snapshot)/name)!=meta['sha256'] for name,meta in audit['inputs'].items()):raise ValueError('Research snapshot changed after inventory')
    if sha(out/'selections.json')!=receipt['lockedSelectionSha256']:raise ValueError('Selection record changed after generation')
    if sha(out/'cases.json')!=receipt['inputSha256'] or sha(out/'protocol.json')!=receipt['protocolSha256']:raise ValueError('Inputs/protocol changed after selection')
    if any(sha(ROOT/f)!=h for f,h in receipt['sourceHashes'].items()):raise ValueError('Selection source changed after generation')
    records=json.loads((out/'selections.json').read_text());games,provenance=final_games(snapshot,records,permission)
    with connect(Path(snapshot)/'sgp_pricing_research.sqlite3') as db:
        quotes=[json.loads(r[0]) for r in db.execute('select o.payload from pricing_observations o join pricing_samples s on s.id=o.id where s.active=1 and s.comparable=1')]
    for r in records:r.update(grade(r,games,permission));r['actualQuote']=exact_quote(r,quotes)
    result=summarize(records);result.update({'outcomeAuthorization':permission,'outcomePayloadsRead':len(provenance),'outcomeProvenance':provenance,'rawSelectionSha256':receipt['lockedSelectionSha256'],'evaluationMeaning':'Descriptive retrospective comparison only; no policy fitting or promotion. Current-season scoring is withheld unless explicitly authorized.'})
    (out/'evaluated-records.json').write_text(json.dumps(records,indent=2)+'\n');(out/'comparison-results.json').write_text(json.dumps(result,indent=2)+'\n')
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=('audit','generate','evaluate'));p.add_argument('--snapshot',type=Path);p.add_argument('--output',type=Path,default=ROOT/'reports/strategy-simulation');p.add_argument('--outcome-authorization',type=Path);a=p.parse_args()
    if a.stage=='audit':
        cases,result=audit(a.snapshot,a.output);print('Eligible',len(cases),'cases, dates',result['caseDateCounts'])
    elif a.stage=='generate':generate(json.loads((a.output/'cases.json').read_text()),a.output)
    else:
        result=evaluate(a.snapshot,a.output,authorization(a.outcome_authorization));print('Scored',result['scoredTickets'],'tickets, outcome payloads',result['outcomePayloadsRead'])
