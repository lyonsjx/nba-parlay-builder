"""Read-only current-market QA. Hypothetical test terms, never an available offer.
No sportsbook refresh, stored promotion, quote, forecast or wager is created.
"""
from pathlib import Path
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
import sys,json,sqlite3,tempfile,urllib.request,time
ROOT=Path('/home/lyonsjx/apps/courtside');sys.path.insert(0,str(ROOT))
from slate_boost import SlateBoostService,run_engine
from parlay_service import ParlayService
from research_markets import eligible
from boost_store import CORE
now=datetime.now(timezone.utc);day=now.astimezone(ZoneInfo('America/Toronto')).date().isoformat()
def api(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=15) as r:return json.load(r)
h=api('/api/shadow/research')
if h.get('activeJob') or h.get('error') or not h.get('leaseOwned') or (datetime.fromisoformat(h['nextWindow'])-now).total_seconds()<180:raise SystemExit('Research guard: retry QA after collection')
node=h['config']['config']['nodePath']
# Join the same shared schedule refresh endpoint; no independent NBA feed.
schedule=api('/api/tonight')
for _ in range(30):
 if not schedule.get('refreshing'):break
 time.sleep(1);schedule=api('/api/tonight')
if schedule.get('stale') or schedule['date']!=day:raise SystemExit('Fresh shared schedule unavailable')
def prior(day,book):
 with sqlite3.connect((ROOT/'data/shadow_forecasts.sqlite3').as_uri()+'?mode=ro',uri=True) as db:rows=db.execute('SELECT s.payload FROM research_scans s JOIN research_runs r ON r.id=s.run_id WHERE r.slate=? AND s.book=? ORDER BY s.checked_at DESC LIMIT 512',(day,book)).fetchall()
 out={}
 for raw in rows:
  detail=json.loads(raw[0]);b=detail.get('board')
  if b:out.setdefault((detail['gameId'],detail['metric']),[]).append(b)
 return out
def evidence(book,gid):
 with sqlite3.connect((ROOT/'data/sgp_compatibility.sqlite3').as_uri()+'?mode=ro',uri=True) as db:return [json.loads(r[0]) for r in db.execute('SELECT payload FROM observations WHERE book=? AND game_id=? ORDER BY observed_at DESC LIMIT 1000',(book,gid))]
def scanner(*a):raise RuntimeError('Read-only QA cannot call a sportsbook adapter')
service=ParlayService(lambda:schedule,scanner,prior,lambda:node,evidence_loader=evidence)
report={'checkedAt':now.isoformat(),'mode':'Current cached market replay with hypothetical QA promotion terms; no promotion availability asserted','productionPromotionsCreated':0,'productionWrites':0,'sportsbookRequests':0,'schedule':'Existing private API/shared cache','books':[]}
with tempfile.TemporaryDirectory(prefix='courtside-boost-replay-') as folder:
 boost=SlateBoostService(service,Path(folder)/'boost.sqlite3')
 for book in ('fanduel','bet365'):
  snapshots=boost.snapshot(schedule,book,refresh=False);entries=[]
  p={'id':'qa-never-available','version':0,'book':book,'stake':25,'maxStake':25,'returnGoal':200,'boostPercent':50,'bonusCap':None,'minOdds':1.01,'maxOdds':None,'minLegs':6,'maxLegs':8,'legCounts':[6,7],'minHit':80,'markets':list(CORE)}
  for s in snapshots:
   # Recheck scheduler before each bounded process; scheduled collection wins.
   state=api('/api/shadow/research')
   if state.get('activeJob') or (datetime.fromisoformat(state['nextWindow'])-datetime.now(timezone.utc)).total_seconds()<180:break
   r=run_engine({'promotion':p,**{k:s[k] for k in ('candidates','gameId','coverageComplete','compatibilityEvidence')},'maxRuntimeMs':500,'now':datetime.now(timezone.utc).timestamp()*1000},node)
   t=r.get('ticket');entries.append({'gameId':s['gameId'],'game':s['gameLabel'],'coverage':s['coverage'],'rows':len(s['candidates']),'status':r['status'],'search':r['search'],'ticket':None if not t else {'id':t['id'],'legs':len(t['legs']),'singleGame':len({l['gameId'] for l in t['legs']})==1,'minHit':t['minIndividualHit'],'jointProbability':t['independentProbability'],'unboostedReturn':t['unboostedReturn'],'boostedReturn':t['boostedReturn'],'compatibility':t['compatibility']['status']}})
  report['books'].append({'book':book,'remainingGames':len(snapshots),'evaluatedGames':len(entries),'entries':entries})
print(json.dumps(report))
