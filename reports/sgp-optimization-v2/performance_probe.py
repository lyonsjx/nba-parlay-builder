"""Native-market replay in a temporary DB. No production mutations or feed calls."""
from pathlib import Path
import sys,copy,json,shutil,tempfile,time,statistics,os
from datetime import datetime,timezone
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[1];sys.path.insert(0,str(ROOT));sys.path.append('/home/lyonsjx/apps/courtside')
from automatic_parlay import AutomaticParlay,engine
from parlay_service import ParlayService
from sgp_feedback import CompatibilityStore
records=json.loads((HERE/'markets.json').read_text());out=[];node=os.environ['BENCH_NODE']
for book in ('fanduel','bet365'):
 rec=[d for d in records if d['book']==book];now=datetime.fromtimestamp(max(datetime.fromisoformat(r.get('checkedAt',r.get('updatedAt')).replace('Z','+00:00')).timestamp() for d in rec for r in d['board'].get('rows',[]) if r.get('checkedAt') or r.get('updatedAt')),timezone.utc)
 games={d['gameId']:d['board']['game'] for d in rec};day=next(d['board']['date'] for d in rec);season=rec[0]['board']['season'];schedule={'date':day,'season':season,'fetchedAt':now.isoformat(),'games':list(games.values())};prior={(d['gameId'],d['metric']):[d['board']] for d in rec};calls=[]
 with tempfile.TemporaryDirectory(prefix='sgp-v2-perf-') as tmp:
  compat=CompatibilityStore(Path(tmp)/'compat.db',clock=lambda:now)
  def forbidden(*a):raise AssertionError('No provider call allowed')
  parlay=ParlayService(lambda:schedule,forbidden,lambda *a:copy.deepcopy(prior),lambda:node,evidence_loader=compat.list)
  def measured(rows,c,n,remaining):
   start=time.monotonic();r=engine(rows,c,n,remaining);calls.append({'gameId':c['gameId'],'candidates':len(rows),'wallMs':1000*(time.monotonic()-start),'status':r['status'],'search':r['search'],'legs':r['primary']['legCount'] if r['primary'] else None});return r
  auto=AutomaticParlay(parlay,Path(tmp)/'automatic.db',lambda:schedule,compat,clock=lambda:now);auto.select(book);start=time.monotonic();auto.maintain();slate=1000*(time.monotonic()-start);r=auto.report(book);calls=[{'gameId':g['gameId'],'candidates':g['result'].get('diagnostics',{}).get('received'),'searchMs':g['result']['search'].get('elapsedMs'),'status':g['result']['status'],'search':g['result']['search'],'legs':len(g['result']['primary']['legs']) if g['result'].get('primary') else None} for g in r['run']['games']];count=len(calls)
  start=time.monotonic();auto.maintain();unchanged=1000*(time.monotonic()-start);assert len(calls)==count
  lat=[]
  for _ in range(100):
   start=time.monotonic();raw=json.dumps(auto.report(book));lat.append(1000*(time.monotonic()-start))
  out.append({'book':book,'origin':'hox retained native-market replay; as-of latest checked timestamp per sportsbook; temporary schedule/DB harness','replayAt':now.isoformat(),'games':len(r['run']['games']) if r['run'] else 0,'slateWallMs':slate,'unchangedMaintenanceMs':unchanged,'cachedSerializationMedianMs':statistics.median(lat),'cachedSerializationP95Ms':sorted(lat)[94],'responseBytes':len(raw.encode()),'searchCalls':calls,'error':auto.last_error,'state':r['run']['status'] if r['run'] else None})
(HERE/'performance-results.json').write_text(json.dumps({'host':os.uname().nodename,'resourceRegime':'Application-equivalent normal-priority Python orchestration; one nice-19 Node slate worker with single CPU affinity and 192MiB heap; default 5s deadline; collectors not stopped','results':out},indent=2));print(json.dumps(out))
