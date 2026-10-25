"""Read-only archive inventory and pregame-only engineering input export."""
from pathlib import Path,PurePosixPath
from collections import Counter,defaultdict
import argparse,hashlib,json,re,sqlite3,tarfile,resource,time
from replay_core import *
ROOT=Path(__file__).resolve().parent
DBS=('shadow_forecasts.sqlite3','exact_shadow.sqlite3','forecasts.sqlite3','market_coverage.sqlite3','automatic_parlay.sqlite3','sgp_compatibility.sqlite3')
BANNED_TABLES={'final_games','settlement_events','bet_events','mh_contracts','mh_game_checks'}
def readonly(path):
 db=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro&immutable=1',uri=True);db.row_factory=sqlite3.Row
 def guard(action,table,column,*args):
  return sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_READ and (table in BANNED_TABLES or column in ('settlement','state')) else sqlite3.SQLITE_OK
 db.set_authorizer(guard);return db

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def module_catalog():
 catalog={};origins=defaultdict(list)
 def put(name,raw,origin):
  h=hashlib.sha256(raw).hexdigest();catalog[(name,h)]=raw;origins[name+'@'+h].append(origin)
 for p in sorted((ROOT/'web').glob('*')):
  if p.suffix in ('.js','.mjs'):put(str(p.relative_to(ROOT)),p.read_bytes(),'current-reviewed-source')
 # Retained source packages only, no data/input/evidence bundles or extraction.
 for p in sorted((ROOT/'reports').rglob('*')):
  if p.suffix not in ('.gz','.tgz') or not any(x in p.name for x in ('source','release','stage')) or any(x in p.name for x in ('input','cache','history')) or p.stat().st_size>64*1024*1024:continue
  try:
   with tarfile.open(p) as tar:
    for member in tar:
     if not member.isfile() or member.size>512*1024:continue
     name=member.name
     if 'web/' not in name or not name.endswith(('.mjs','.js')):continue
     name='web/'+name.split('web/',1)[1]
     if '..' in PurePosixPath(name).parts:continue
     put(name,tar.extractfile(member).read(),str(p.relative_to(ROOT)))
  except (tarfile.TarError,OSError):continue
 return catalog,dict(origins)

def code_graph(hashes,catalog,entry='web/parlay-optimizer.mjs'):
 visited={};missing=[];queue=[entry]
 while queue:
  f=queue.pop()
  if f in visited:continue
  expected=hashes.get(f)
  if expected is None:missing.append('unversioned_dependency:'+f);visited[f]=None;continue
  raw=catalog.get((f,expected));visited[f]=expected
  if raw is None:missing.append('version_bytes_unavailable:'+f);continue
  imports=re.findall(r'''(?:from\s*|import\s*)['"](\.[^'"]+\.m?js)['"]''',raw.decode())
  for name in imports:
   path=str(PurePosixPath(f).parent/name)
   parts=[]
   for p in path.split('/'):
    if p=='.':continue
    if p=='..':parts.pop()
    else:parts.append(p)
   queue.append('/'.join(parts))
 return {'entry':entry,'complete':not missing,'files':visited,'gaps':sorted(set(missing))}

def audit(folder,out):
 started=time.monotonic();folder=Path(folder).resolve();out=Path(out);out.mkdir(parents=True,exist_ok=True)
 receipt=json.loads((folder/'OFFHOST-VERIFIED.json').read_text());assert receipt['status']=='VERIFIED'
 protocol=json.loads((out/'protocol.json').read_text());assert protocol['reservation']['from']==RESERVED_FROM
 inputs={}
 for name in DBS:
  p=folder/name;want=receipt['databases'][name]['sha256'];got=sha(p)
  if got!=want:raise ValueError('Verified snapshot hash mismatch: '+name)
  inputs[name]={'path':str(p),'sha256':got,'bytes':p.stat().st_size,'integrity':receipt['databases'][name]['integrity']}
 catalog,origins=module_catalog();inventory={'version':VERSION,'reservationFrom':RESERVED_FROM,'sourceGeneration':receipt['generation'],'sourceCreatedAt':receipt['createdAt'],'tables':{},'dateCoverage':{},'originalDecisions':[],'contexts':[],'quoteCount':0,'outcomesRead':False,'protectedOutcomeQueries':0};cases=[];contexts={}
 with readonly(folder/'shadow_forecasts.sqlite3') as db:
  configs={r['id']:json.loads(r['payload']) for r in db.execute('SELECT id,payload FROM research_configs')};runs={r['id']:dict(r) for r in db.execute('SELECT id,config_id,created_at,started_at,finished_at,request FROM research_runs')}
  for r in db.execute('SELECT id,created_at,payload FROM contexts ORDER BY created_at,id'):
   c=json.loads(r['payload']);hashes=c.get('codeHashes',{});graph=code_graph(hashes,catalog);book=c.get('book');slate=c.get('slate');ctx={'id':r['id'],'createdAt':r['created_at'],'slate':slate,'book':book,'sourceHashes':hashes,'graph':graph,'collection':c.get('collection',{}),'coverage':c.get('coverage',[]),'recordedRows':len(c.get('rows',{}))};inventory['contexts'].append(ctx)
   run=runs.get(ctx['collection'].get('runId'));cfg=configs.get(run['config_id']) if run else None
   ctx['configRecovered']=cfg is not None;ctx['settings']=cfg
   rows_by_game=defaultdict(list);rejected=Counter()
   for key,row in c.get('rows',{}).items():
    try:reasons=validate_row(row,r['created_at'],slate,book,str(row.get('gameId')),c.get('features',{}).get(key,{}))
    except (TypeError,ValueError):reasons=['invalid_context']
    if reasons:rejected.update(reasons)
    else:
     clean={k:row.get(k) for k in ('id','book','gameId','gameLabel','playerId','name','team','opponent','metric','threshold','american','decimal','breakEven','startsAt','checkedAt','updatedAt','gameStatus','priceStale','offerUnavailable','recommendation')};assert_generation_input(clean);rows_by_game[row['gameId']].append(clean)
   ctx['rejectedRowsByReason']=dict(rejected);ctx['validatedRows']=sum(map(len,rows_by_game.values()));ctx['validGames']=list(rows_by_game);contexts[r['id']]=ctx
   for gid,rows in rows_by_game.items():
    coverage=[x for x in ctx['coverage'] if x.get('gameId')==gid];case={'id':digest([r['id'],gid,book]),'contextId':r['id'],'book':book,'gameId':gid,'slate':slate,'informationCutoff':r['created_at'],'rows':sorted(rows,key=contract),'sourceGraph':graph,'marketCoverage':{'archivedRows':sum(x.get('gameId')==gid for x in c['rows'].values()),'validatedRows':len(rows),'categories':coverage,'providerCompleteness':'unknown; ready is a loaded-category status, not full sportsbook coverage'},'roleAvailabilityCoverage':'Not retained in this normalized context; no current reports added','originalSettings':{k:cfg[k] for k in ('poolLimit','beamWidth','minHit','minDecimal','stake','returnGoal','boost')} if cfg else None,'inputSource':'immutable pregame context; archived probabilities and prices used without recomputation','evaluationReserved':not scoring_allowed(slate)};case['inputHash']=digest(case);validate_case(case);cases.append(case)
  for r in db.execute('SELECT id,predicted_at,eligible,payload FROM forecasts ORDER BY predicted_at,id'):
   p=json.loads(r['payload']);ctx=contexts.get(p.get('contextId'));legs=p.get('legs',[]);same=len({l.get('gameId') for l in legs})==1;settings=p.get('settings',{});settings_complete=all(k in settings for k in ('minHit','minDecimal','poolLimit','beamWidth')) or bool(ctx and ctx['configRecovered']);commit=db.execute('SELECT committed_at,earliest_tipoff,eligible FROM pilot_commits WHERE forecast_id=?',(r['id'],)).fetchone();pretip=bool(commit and commit['eligible'] and instant(commit['committed_at'])<instant(commit['earliest_tipoff']));clock_exact=bool(p.get('optimizerInvokedAt'));scope_exact=bool((p.get('diversityStructure') or '').startswith('same-game:'))
   cat=decision_classification(has_pool=bool(ctx and ctx['recordedRows']),has_prices=bool(legs) and all(l.get('american') is not None and l.get('decimal') is not None for l in legs),has_model=bool(legs) and all(l.get('recommendation') for l in legs),has_cutoff=bool(ctx),code_complete=bool(ctx and ctx['graph']['complete']),settings_complete=settings_complete,clock_exact=clock_exact,output_saved=bool(legs),pretip_commit=pretip,scope_exact=scope_exact and same)
   gaps=[]
   if not ctx:gaps.append('candidate_pool_missing')
   if ctx and not ctx['graph']['complete']:gaps+=ctx['graph']['gaps']
   if not settings_complete:gaps.append('original_search_settings_missing')
   if not clock_exact:gaps.append('optimizer_input_clock_not_archived')
   if not scope_exact:gaps.append('original_search_scope_not_exactly_recorded')
   if not same:gaps.append('archived_ticket_is_not_same_game')
   if not pretip:gaps.append('durable_pretip_receipt_missing')
   inventory['originalDecisions'].append({'id':r['id'],'source':'shadow','slate':p['slate'],'predictedAt':r['predicted_at'],'contextId':p.get('contextId'),'classification':cat,'gaps':sorted(set(gaps)),'sameGame':same,'legCount':len(legs),'selectedIdentity':identity(legs),'storedEligible':bool(r['eligible']),'reserved':not scoring_allowed(p['slate']),'sourceGraphComplete':bool(ctx and ctx['graph']['complete'])})
  quotes=[]
  for r in db.execute('SELECT id,book,created_at,payload FROM quotes'):
   q=json.loads(r['payload']);quotes.append({'id':r['id'],'book':r['book'],'observedAt':r['created_at'],'contracts':q.get('contracts',[]),'american':q.get('american'),'decimal':q.get('decimal'),'stake':q.get('stake'),'boost':q.get('boost'),'source':q.get('source'),'providerVerified':False})
  inventory['quoteCount']=len(quotes)
  inventory['samplingMemberships']=[list(r) for r in db.execute('SELECT group_name,count(*) FROM memberships GROUP BY group_name')]
  inventory['settlementInventory']={'shadowFinalGames':receipt['databases']['shadow_forecasts.sqlite3']['tables'].get('final_games'),'shadowSettlementEvents':receipt['databases']['shadow_forecasts.sqlite3']['tables'].get('settlement_events'),'exactFinalGames':receipt['databases']['exact_shadow.sqlite3']['tables'].get('final_games'),'wagers':receipt['databases']['bets.sqlite3']['tables'].get('bets'),'policy':'Counts from verified backup receipt only; no protected outcome, settlement or payment payload queried.'}
  for table,col in [('contexts','created_at'),('forecasts','predicted_at'),('research_scans','checked_at')]:inventory['tables']['shadow:'+table]=db.execute('SELECT count(*) FROM '+table).fetchone()[0];inventory['dateCoverage']['shadow:'+table]=[list(r) for r in db.execute('SELECT substr('+col+',1,10),count(*) FROM '+table+' GROUP BY 1 ORDER BY 1')]
 with readonly(folder/'exact_shadow.sqlite3') as db:
  for r in db.execute('SELECT id,predicted_at,payload FROM forecasts'):
   p=json.loads(r['payload']);inventory['originalDecisions'].append({'id':r['id'],'source':'exact','slate':p['slate'],'classification':'unreplayable','gaps':['selected_legs_only_candidate_pool_not_archived','input_clock_not_archived','complete_source_graph_not_archived'],'sameGame':len({l['gameId'] for l in p['legs']})==1,'legCount':len(p['legs']),'reserved':not scoring_allowed(p['slate'])})
 with readonly(folder/'automatic_parlay.sqlite3') as db:
  for r in db.execute('SELECT id,slate,input_hash,payload FROM runs'):
   p=json.loads(r['payload']);inventory['originalDecisions'].append({'id':r['id'],'source':'automatic-run','slate':r['slate'],'classification':'unreplayable','gaps':['input_hash_without_full_input_payload','complete_source_graph_not_archived','input_clock_not_archived'],'reserved':not scoring_allowed(r['slate']),'recordedInputHash':r['input_hash'],'version':p.get('version')})
 with readonly(folder/'forecasts.sqlite3') as db:
  inventory['individualForecasts']={'count':db.execute('SELECT count(*) FROM forecasts').fetchone()[0],'dates':[list(r) for r in db.execute('SELECT substr(recorded_at,1,10),count(*) FROM forecasts GROUP BY 1')],'limitation':'Individual forecasts do not preserve a complete decision input pool, scope or execution settings; no nearest-time join performed.'}
 with readonly(folder/'market_coverage.sqlite3') as db:
  inventory['nativeMarkets']={'snapshots':db.execute('SELECT count(*) FROM snapshots').fetchone()[0],'dates':[list(r) for r in db.execute("SELECT date(recorded_at,'unixepoch'),count(*) FROM snapshots GROUP BY 1")],'limitation':'Native source prices retained; no full decision-aligned probability/eligibility/code graph. Never substituted with later prices.'}
 with readonly(folder/'sgp_compatibility.sqlite3') as db:inventory['compatibilityObservations']=db.execute('SELECT count(*) FROM observations').fetchone()[0]
 # Earliest valid observed context per book/game/slate, then bounded hash sample.
 earliest={}
 for c in sorted(cases,key=lambda c:(c['informationCutoff'],c['id'])):earliest.setdefault((c['book'],c['gameId'],c['slate']),c)
 selected=sorted(earliest.values(),key=lambda c:digest([c['book'],c['gameId'],c['slate'],c['id']]))[:protocol['parameters']['maxCases']]
 inventory['summary']={'contexts':len(contexts),'sourceGraphCompleteContexts':sum(c['graph']['complete'] for c in contexts.values()),'classifications':dict(Counter(r['classification'] for r in inventory['originalDecisions'])),'decisionDates':sorted({r['slate'] for r in inventory['originalDecisions']}),'scorableOriginalDecisions':sum(scoring_allowed(r['slate']) for r in inventory['originalDecisions']),'contextGameSnapshots':len(cases),'earliestBookGameDates':len(earliest),'engineeringCases':len(selected),'engineeringDates':sorted({c['slate'] for c in selected}),'engineeringReserved':sum(c['evaluationReserved'] for c in selected),'holdoutPerformance':'withheld; entire live season remains reserved','historicalSyntheticTickets':'2024-25/2025-26 synthetic research tickets lack actual sportsbook markets and prices; not historical recommendation replays'}
 inventory['resources']={'seconds':time.monotonic()-started,'peakRSSBytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'machine':'Black-Box','concurrency':1}
 for name,value in [('eligibility-audit.json',inventory),('cases.json',selected),('quotes.json',quotes),('source-catalog.json',origins),('input-manifest.json',{'generation':receipt['generation'],'createdAt':receipt['createdAt'],'databases':inputs,'crossDatabaseJoin':'Only immutable foreign-key/context relationships within shadow DB used for cases; other DBs audited separately. No cross-database snapshot simultaneity assumed.','protocolSha256':sha(out/'protocol.json')})]:
  (out/name).write_text(json.dumps(value,indent=2)+'\n')
 print(json.dumps(inventory['summary'],indent=2))
 return inventory
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--snapshot',required=True);p.add_argument('--output',required=True);a=p.parse_args();audit(a.snapshot,a.output)
