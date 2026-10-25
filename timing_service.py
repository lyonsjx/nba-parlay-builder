"""Bounded descriptive timing cache. No production inference or settlement writes."""
import json,re,sqlite3,threading,time,collections
from pathlib import Path
from contextlib import closing
from datetime import datetime
from zoneinfo import ZoneInfo
from courtside_replay import digest,FIELDS
from milestone_timing import reconstruct,describe,sweat_score,ticket_comfort,GRID,VERSION
PREFIX='milestone-timing:v2:'
KEEP=('gameId','date','playerId','name','team','metric','threshold','finalStatistic','finalHit','actualElapsedGameMinutes','firstCompletionPeriod','firstCompletionClock','completionIntervalMinutes','dataQuality','timingEligible','exactTiming','checkpointOutcomes','thresholdMargin','overtime')
def input_identity(evidence,official):
 # Retrieval bookkeeping is not a correction. Changed official totals are.
 event_hash=evidence.get('hash') or digest({k:v for k,v in evidence.items() if k!='fetchedAt'})
 totals={pid:{field:p.get('statistics',{}).get(field) for field in FIELDS.values()} for pid,p in official.get('players',{}).items()}
 official_snapshot={'id':official.get('id'),'status':official.get('status'),'totals':totals}
 official_hash=digest(official_snapshot)
 return {'eventSourceHash':event_hash,'officialSourceHash':official_hash,'officialSnapshot':official_snapshot,'sourceHash':digest({'event':event_hash,'official':official_hash})}
class TimingService:
 def __init__(self,root,replay):
  self.root=Path(root);self.replay=replay;self.path=self.root/'data/postgame_diagnostics.sqlite3';self.lock=threading.Lock();self.memo={};self.history=None;self.seed=None;self.health={'status':'unknown','stage':'not-run'}
 def get(self,key):
  if self.seed is None:
   seed=self.root/'web/timing-assets/recorded.json'
   self.seed=json.loads(seed.read_text()).get('games',{}) if seed.exists() and seed.stat().st_size<2000000 else {}
  if not self.path.exists():return self.seed.get(key,{})
  with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=.5)) as db:
   row=db.execute('SELECT payload FROM pg_meta WHERE key=?',(PREFIX+key,)).fetchone()
  return json.loads(row[0]) if row else self.seed.get(key,{})
 def put(self,gid,value):
  with closing(sqlite3.connect(self.path,timeout=.5)) as db,db:
   # New derived namespace in an existing backed-up table. Immutable correction vintages.
   db.execute('INSERT OR IGNORE INTO pg_meta VALUES(?,?)',(PREFIX+gid+':'+value['sourceHash'],json.dumps(value,allow_nan=False)))
   db.execute('INSERT INTO pg_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload',(PREFIX+gid,json.dumps(value,allow_nan=False)))
 def derive(self,gid):
  evidence=self.replay.store.get(gid)
  if not evidence.get('box'):return {'status':'unavailable','reason':'Historical NBA box/event evidence unavailable.'}
  final=self.replay.final(gid)
  if final.get('status')!=3 or final.get('id')!=gid:return {'status':'unknown','reason':'Official final result is unverified.'}
  game=evidence['box']['boxScoreTraditional'];date=str(game.get('gameTimeLocal') or '')[:10]
  # Official recorded startsAt is the date authority when provider time is omitted.
  legs=[l for t in self.replay.tickets() for l in t.get('legs',[]) if l.get('gameId')==gid]
  if legs:
   date=datetime.fromisoformat(legs[0]['startsAt'].replace('Z','+00:00')).astimezone(ZoneInfo('America/Toronto')).date().isoformat()
  if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',date):return {'status':'unknown','reason':'Historical game date unverified.'}
  rows=reconstruct({'gameId':gid,'date':date},evidence)
  for r in rows:
   official=final.get('players',{}).get(r['playerId'],{}).get('statistics',{}).get(FIELDS[r['metric']])
   if official is None or official!=r['finalStatistic']:
    r.update(finalHit=None,exactTiming=False,timingEligible=False,dataQuality='official-reconciliation-review',actualElapsedGameMinutes=None,completionIntervalMinutes=None,checkpointOutcomes=[None]*7,thresholdMargin=None)
  value={'version':VERSION,**input_identity(evidence,final),'sourceAt':evidence.get('fetchedAt'),'date':date,
   'rows':[{k:r.get(k) for k in KEEP} for r in rows]}
  self.put(gid,value)
  with self.lock:self.memo.clear()
  played=[r for r in rows if r['participation']=='played'];exact=sum(r['exactTiming'] for r in played)
  age=self.replay.clock()-(__import__('live_tracker').epoch(value.get('sourceAt')) or 0)
  status='healthy' if played and exact==len(played) and age<=86400 else 'degraded' if any(r['timingEligible'] for r in rows) else 'unavailable'
  return {'status':status,'sourceAt':value.get('sourceAt'),'stale':age>86400,'dataQualityCounts':dict(collections.Counter(r['dataQuality'] for r in rows))}
 def collect(self):
  """One queued game per maintenance tick; reuse Replay's single provider stream."""
  directory=self.replay.directory()['tickets'];unique={r['gameId']:r for r in directory}
  for gid,r in sorted(unique.items(),key=lambda x:x[1]['date'] or '',reverse=True)[:100]:
   prior=self.get(gid);raw=self.replay.store.get(gid)
   age=self.replay.clock()-(__import__('live_tracker').epoch(raw.get('fetchedAt')) or 0)
   failure=self.replay.clock()-(__import__('live_tracker').epoch(raw.get('failureAt')) or -1e12)
   needs_raw=not raw.get('box') or age>=86400
   if failure<21600 and needs_raw:continue
   if not needs_raw and not prior.get('ticketOnly') and prior.get('sourceHash')==input_identity(raw,self.replay.final(gid))['sourceHash']:continue
   with self.replay.lock:
    if self.replay.pending:return {'status':'deferred','reason':'Shared replay worker busy.'}
    self.replay.pending.add(gid)
   def job(game=gid,fetch=needs_raw):
    try:
     if fetch:self.replay.load(game)
     outcome=self.derive(game)
     self.health={**(outcome or {'status':'unknown'}),'stage':'timing-cache','lastGame':game,'lastCompletedAt':__import__('live_tracker').stamp(self.replay.clock())}
    except Exception as error:
     self.health={'status':'unavailable','stage':'timing-cache','errorType':type(error).__name__,'gameId':game}
    finally:
     with self.replay.lock:self.replay.pending.discard(game)
   self.replay.pool.submit(job)
   return {'status':'queued','gameId':gid,'providerFetch':needs_raw,'maxGames':1}
  return {'status':'current','games':len(unique)}
 def source_rows(self,player):
  # Read bounded aggregates, never PBP reconstruction on a page request.
  with self.lock:
   if self.history is None:
    p=self.root/'web/timing-assets/history.json'
    self.history=json.loads(p.read_text()) if p.exists() and p.stat().st_size<12000000 else {'games':[]}
  rows=[]
  for g in self.history['games']:
   for p in g['players']:
    if p['id']!=player:continue
    for metric,v in p['stats'].items():
     for threshold,t in v['times']:
      hit=int(v['final']>=threshold)
      rows.append({'gameId':g['id'],'date':g['date'],'playerId':p['id'],'name':p['name'],'team':p['team'],'metric':metric,'threshold':threshold,'finalStatistic':v['final'],'finalHit':hit,'actualElapsedGameMinutes':t,'exactTiming':True,'timingEligible':True,'thresholdMargin':v['final']-threshold,'checkpointOutcomes':[int(t is not None and t<=c) for c in (12,24,36,43,46,47,48)],'dataQuality':'healthy-event'})
  gids={t['gameId'] for t in self.replay.directory()['tickets']}
  for gid in sorted(gids)[-100:]:
   g=self.get(gid)
   if not g.get('ticketOnly'):rows.extend(g.get('rows',[]))
  return list({(r['gameId'],r['playerId'],r['metric'],r['threshold']):r for r in rows}.values())
 def report(self,player='',metric='PTS',cutoff='',ticket=''):
  if ticket:
   t=next((t for t in self.replay.tickets() if t['id']==ticket),None)
   if not t:raise ValueError('Recorded ticket not found.')
   gids={l['gameId'] for l in t['legs']}
   if len(gids)!=1:raise ValueError('One same-game ticket is required.')
   d=self.get(next(iter(gids)))
   return {'version':VERSION,'ticketComfort':ticket_comfort(t['legs'],d.get('rows',[])),'sourceAt':d.get('sourceAt'),'readOnlyWagers':True,'collection':self.health}
  if not re.fullmatch(r'\d{1,10}',player) or metric not in GRID or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',cutoff):raise ValueError('Verified player, category and cutoff date required.')
  key=(player,metric,cutoff)
  with self.lock:
   if key in self.memo:return self.memo[key]
  rows=[r for r in self.source_rows(player) if r['playerId']==player and r['metric']==metric and r['date']<cutoff]
  profiles=[]
  for target in GRID[metric]:
   selected=sorted([r for r in rows if r['threshold']==target],key=lambda r:r['date'])[-20:]
   d=describe(selected);margins=d.pop('margins')
   profiles.append({'threshold':target,**d,'sweat':sweat_score(selected),'margins':margins,'completionTimes':[r['actualElapsedGameMinutes'] for r in selected if r['exactTiming'] and r['finalHit']==1]})
  value={'version':VERSION,'playerId':player,'metric':metric,'cutoff':cutoff,'profiles':profiles,'historicalOnly':True,'samplePolicy':'Up to 20 sampled verified earlier appearances, not necessarily consecutive games. Historical pilot is not complete-season coverage.','probabilityModelActive':False,'collection':self.health}
  with self.lock:
   if len(self.memo)>128:self.memo.clear()
   self.memo[key]=value
  return value
