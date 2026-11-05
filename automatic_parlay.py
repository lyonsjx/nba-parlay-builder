"""Read-only market consumer. Executed exclusively by existing idle maintenance.
Writes only automatic_parlay.sqlite3; never captures forecasts or edits slips/bets.
"""
from pathlib import Path
from datetime import datetime,timezone
from contextlib import contextmanager
import copy,hashlib,json,math,os,shutil,sqlite3,subprocess,threading,time,uuid
import select
from betlog import instant
from matchups import tonight_date
from research_markets import eligible
from parlay_service import observation_time,node_optimize
from player_identity import identity_cache_current
from pregame_intelligence import blocked as availability_blocked
from sgp_validation import validate_ticket
from sgp_pricing_intelligence import quick_quote,safe_context

VERSION='soft-target-supported-bounds-v1'
ROOT=Path(__file__).resolve().parent
CORE=('PTS','REB','AST','FG3M')
DEFAULTS={'stake':25,'returnGoal':200,'preferredHit':80,'minLegs':3,'maxLegs':8,'hardMinHit':None,'targetStrength':.75,'maxRuntimeMs':5000,'funding':'cash','bonusStakeReturned':False,'lockedLegs':[],'promotionId':None}
def utc():return datetime.now(timezone.utc)
def encode(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(v):return hashlib.sha256(encode(v).encode()).hexdigest()
def config(data):
 if not isinstance(data,dict) or set(data)-set(DEFAULTS):raise ValueError('Unknown strategy setting')
 c={**copy.deepcopy(DEFAULTS),**copy.deepcopy(data)}
 for k,lo,hi in [('stake',.01,10000),('returnGoal',.01,1e7),('preferredHit',1,100),('targetStrength',0,2),('maxRuntimeMs',100,30000)]:
  if isinstance(c[k],bool) or not isinstance(c[k],(float,int)) or not math.isfinite(c[k]) or not lo<=c[k]<=hi:raise ValueError('Invalid '+k)
 for k in ('minLegs','maxLegs'):
  if type(c[k]) is not int or not 3<=c[k]<=8:raise ValueError('Choose 3–8 legs')
 if c['minLegs']>c['maxLegs']:raise ValueError('Minimum legs exceeds maximum')
 if c['hardMinHit'] is not None and (isinstance(c['hardMinHit'],bool) or not isinstance(c['hardMinHit'],(int,float)) or not 0<=c['hardMinHit']<=100):raise ValueError('Invalid explicit probability floor')
 if c['funding'] not in ('cash','bonus') or type(c['bonusStakeReturned']) is not bool:raise ValueError('Invalid funding')
 if not isinstance(c['lockedLegs'],list) or len(c['lockedLegs'])>c['maxLegs']:raise ValueError('Too many locked selections')
 locks=[]
 for l in c['lockedLegs']:
  import re
  if not isinstance(l,dict) or l.get('book') not in ('fanduel','bet365') or not re.fullmatch(r'\d{10}',str(l.get('gameId',''))) or not re.fullmatch(r'\d+',str(l.get('playerId',''))) or l.get('metric') not in CORE or type(l.get('threshold')) is not int or not 0<l['threshold']<=200:raise ValueError('Invalid locked selection')
  locks.append({k:l[k] for k in ('book','gameId','playerId','metric','threshold')})
 if len({l['gameId'] for l in locks})>1 or len({(l['playerId'],l['metric']) for l in locks})!=len(locks):raise ValueError('Locks must be compatible selections from one game')
 c['lockedLegs']=locks
 if c['promotionId'] is not None:
  try:c['promotionId']=str(uuid.UUID(c['promotionId']))
  except (ValueError,TypeError,AttributeError):raise ValueError('Invalid configured promotion')
 return c

def engine(rows,settings,node,remaining):
 raw=encode({'rows':rows,'settings':settings})
 if len(raw.encode())>16*1024*1024:raise RuntimeError('Market input exceeds 16MiB')
 cmd=([shutil.which('nice'),'-n','19'] if shutil.which('nice') else [])
 if hasattr(os,'sched_getaffinity') and shutil.which('taskset'):cmd += [shutil.which('taskset'),'-c',str(min(os.sched_getaffinity(0)))]
 if shutil.which('prlimit'):cmd += [shutil.which('prlimit'),'--cpu=31:32','--']
 p=subprocess.run(cmd+[node,'--max-old-space-size=192',str(ROOT/'automatic_optimizer.mjs')],input=raw,capture_output=True,text=True,cwd=ROOT,timeout=max(.05,remaining))
 if p.returncode:raise RuntimeError('Automatic optimizer failed: '+p.stderr[:250])
 if len(p.stdout)>16*1024*1024:raise RuntimeError('Optimizer output too large')
 return json.loads(p.stdout)

def batch_engine(games,node,remaining,progress,guard):
 """One bounded process per changed slate; reuse Node/module/JIT startup."""
 raw=encode({'operation':'slate','games':games,'maxRuntimeMs':max(1,int((remaining-.2)*1000))}).encode()
 if len(raw)>16*1024*1024:raise RuntimeError('Slate snapshot exceeds 16MiB')
 cmd=([shutil.which('nice'),'-n','19'] if shutil.which('nice') else [])
 if hasattr(os,'sched_getaffinity') and shutil.which('taskset'):cmd += [shutil.which('taskset'),'-c',str(min(os.sched_getaffinity(0)))]
 if shutil.which('prlimit'):cmd += [shutil.which('prlimit'),'--cpu=31:32','--']
 deadline=time.monotonic()+remaining;results={};buffer=b'';total=0
 with subprocess.Popen(cmd+[node,'--max-old-space-size=192',str(ROOT/'automatic_optimizer.mjs')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=ROOT) as p:
  try:
   p.stdin.write(raw);p.stdin.close()
   while p.poll() is None or select.select([p.stdout],[],[],0)[0]:
    reason=guard()
    if reason:raise BlockingIOError(reason)
    left=deadline-time.monotonic()
    if left<=0:break
    ready=select.select([p.stdout],[],[],min(.1,left))[0]
    if not ready:continue
    chunk=os.read(p.stdout.fileno(),65536)
    if not chunk:break
    buffer+=chunk;total+=len(chunk)
    if total>16*1024*1024:raise RuntimeError('Slate output exceeds 16MiB')
    while b'\n' in buffer:
     line,buffer=buffer.split(b'\n',1);event=json.loads(line)
     if event['type']=='progress':progress(event)
     elif event['type']=='game':results[event['key']]=event['result']
   if p.poll() is None:p.terminate()
   p.wait(timeout=1)
   if p.returncode not in (0,-15):raise RuntimeError('Slate worker failed: '+p.stderr.read(250).decode(errors='replace'))
  finally:
   if p.poll() is None:p.kill();p.wait(timeout=1)
 return results

class AutomaticParlay:
 def __init__(self,parlay,path,schedule,compatibility,boost=None,guard=lambda:None,clock=utc,solver=engine):
  self.parlay=parlay;self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.schedule=schedule;self.compatibility=compatibility;self.boost=boost;self.guard=guard;self.clock=clock;self.solver=solver;self.lock=threading.RLock();self.next_tick=0;self.progress={};self.active=False;self.last_error=None
  with self.db() as db:db.executescript('''PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS strategy(book TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS control(id INTEGER PRIMARY KEY CHECK(id=1),book TEXT NOT NULL);
INSERT OR IGNORE INTO control VALUES(1,'fanduel');
CREATE TABLE IF NOT EXISTS game_cache(key TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,book TEXT NOT NULL,slate TEXT NOT NULL,input_hash TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS latest(book TEXT PRIMARY KEY,run_id TEXT NOT NULL);
PRAGMA user_version=1;''')
 @contextmanager
 def db(self):
  db=sqlite3.connect(self.path,timeout=2);db.execute('PRAGMA busy_timeout=2000')
  try:
   with db:yield db
  finally:db.close()
 def settings(self,book):
  self.check_book(book)
  with self.db() as db:r=db.execute('SELECT payload FROM strategy WHERE book=?',(book,)).fetchone()
  return config(json.loads(r[0]) if r else {})
 @staticmethod
 def check_book(book):
  if book not in ('fanduel','bet365'):raise ValueError('Choose one sportsbook')
 def select(self,book):
  self.check_book(book)
  with self.db() as db:changed=db.execute('UPDATE control SET book=? WHERE id=1 AND book!=?',(book,book)).rowcount
  if changed:self.next_tick=0
  return {'book':book,'status':'queued-for-existing-scheduler'}
 def save(self,book,data):
  self.check_book(book);c=config(data)
  if any(l['book']!=book for l in c['lockedLegs']):raise ValueError('Locks belong to a different sportsbook')
  if c['promotionId']:self.promotion(book,c)
  with self.db() as db:
   raw=encode(c);old=db.execute('SELECT payload FROM strategy WHERE book=?',(book,)).fetchone()
   if not old or old[0]!=raw:db.execute('INSERT OR REPLACE INTO strategy VALUES(?,?)',(book,raw))
  self.next_tick=0
  return {'book':book,'settings':c,'status':'queued-for-existing-scheduler'}
 def promotion(self,book,c):
  if not c['promotionId']:return None
  if not self.boost:raise ValueError('Configured promotions unavailable')
  p=self.boost.get(c['promotionId'])
  if p['book']!=book or p['status']!='available' or not p['confirmed'] or c['stake']>p['maxStake'] or c['funding']!='cash':raise ValueError('Promotion unavailable or stake/funding ineligible')
  if not max(c['minLegs'],p['minLegs'])<=min(c['maxLegs'],p['maxLegs']):raise ValueError('No allowed leg count qualifies for this promotion')
  return p
 def due(self):return time.monotonic()>=self.next_tick
 def snapshot(self,schedule,book,c,game_id=None):
  now=self.clock();scoped=getattr(self.parlay,'scoped_prior',None)
  priors=scoped(schedule['date'],book,game_id) if game_id is not None and scoped else self.parlay.prior(schedule['date'],book)
  # Consume shared cached boards only. This service never requests provider data.
  with self.parlay.lock:
   for k,b in self.parlay.cache.items():
    if k[0]==schedule['date'] and k[1]==book and (game_id is None or k[2]==game_id):priors.setdefault((k[2],k[3]),[]).append(copy.deepcopy(b))
  if self.boost:
   for b in self.boost.boards(schedule['date'],book):
    if game_id is None or b['game']['id']==game_id:priors.setdefault((b['game']['id'],b['metric']),[]).append(b)
  out=[]
  for g in schedule['games']:
   if game_id is not None and g['id']!=game_id:continue
   if not eligible(g,now):continue
   if c['lockedLegs'] and g['id']!=c['lockedLegs'][0]['gameId']:continue
   rows=[];coverage=[]
   for metric in CORE:
    choices=priors.get((g['id'],metric),[]);b=max(choices,key=lambda b:observation_time(b,now)) if choices else None
    valid=bool(b and b.get('book')==book and b.get('metric')==metric and b.get('date')==schedule['date'] and b.get('game',{}).get('startsAt')==g['startsAt'] and identity_cache_current(b))
    if book=='fanduel' and valid:
     from fanline_feed import enabled
     if enabled() and b.get('sourceProvider')!='fanlinewire':valid=False
    offered=b.get('rows',[]) if valid and b.get('status') in ('ready','loading') else []
    # Research season controls only displayed history. A UI board may use last
    # season while carrying the same current-slate Bayesian estimate.
    offered=[r for r in offered if b.get('season')==schedule['season'] or r.get('recommendation',{}).get('currentSeason')==schedule['season']]
    offered=[r for r in offered if r.get('recommendation',{}).get('currentSeason',schedule['season'])==schedule['season']]
    coverage.append({'metric':metric,'status':b.get('status') if valid else 'unavailable','rows':len(offered),'providerCompleteness':'unknown'})
    rows += [getattr(self.parlay,'context',lambda row,game:row)({**r,'gameStatus':g['status'],'startsAt':g['startsAt']},g) for r in offered if r.get('book')==book and r.get('gameId')==g['id'] and r.get('metric')==metric]
   evidence=self.parlay.evidence(book,g['id'])
   stable=[]
   for r in rows:
    stamp=r.get('checkedAt') or r.get('updatedAt')
    try:fresh=-120<=(now-instant(stamp)).total_seconds()<=900 and not r.get('priceStale') and not r.get('offerUnavailable')
    except (ValueError,TypeError):fresh=False
    stable.append({**{k:r.get(k) for k in ('id','book','gameId','playerId','metric','threshold','american','decimal','startsAt','gameStatus','priceStale','offerUnavailable')},'recommendation':{k:r.get('recommendation',{}).get(k) for k in ('status','eligible','estimatedHit','current','prior','priorGames','effectiveGames')},'current':fresh,'availabilityBlocked':availability_blocked(r,now)})
   # Input order, transport timestamps and unrelated UI state cannot cause a search.
   fingerprint=digest({'version':VERSION,'rows':sorted(stable,key=encode),'coverage':coverage,'evidence':evidence,'activeEvidence':[e.get('id') for e in evidence if -120<=(now-instant(e['observedAt'])).total_seconds()<=900],'settings':c,'book':book,'game':g['id']})
   out.append({'game':g,'rows':rows,'coverage':coverage,'evidence':evidence,'fingerprint':fingerprint,'marketSnapshot':digest(rows)})
  return out
 def maintain(self):
  if self.active:return
  reason=self.guard()
  if reason:self.next_tick=time.monotonic()+30;return
  self.active=True;start=time.monotonic();self.last_error=None
  try:
   with self.db() as db:book=db.execute('SELECT book FROM control WHERE id=1').fetchone()[0]
   c=self.settings(book);schedule=copy.deepcopy(self.schedule())
   if not schedule or schedule.get('stale') or schedule.get('date')!=tonight_date(self.clock()) or (self.clock()-instant(schedule['fetchedAt'])).total_seconds()>360:raise RuntimeError('Waiting for the existing scheduler’s fresh NBA schedule')
   promo=self.promotion(book,c)
   if promo and schedule['date'] not in promo['dates']:raise ValueError('Promotion does not cover this game date')
   pools=self.snapshot(schedule,book,c);fingerprint=digest({'pools':[p['fingerprint'] for p in pools],'config':c,'promo':promo,'slate':schedule['date']})
   with self.db() as db:
    old=db.execute('SELECT r.payload FROM latest l JOIN runs r ON r.id=l.run_id WHERE l.book=?',(book,)).fetchone()
   previous=json.loads(old[0]) if old else None
   if previous and previous['inputHash']==fingerprint and [g['marketSnapshot'] for g in previous['games']]==[p['marketSnapshot'] for p in pools]:
    self.progress={'status':'idle','book':book,'gamesDiscovered':len(pools),'gamesCompleted':len(pools),'unchanged':True};return
   results=[];deadline=start+c['maxRuntimeMs']/1000;batch={};cached_games={};queued=[]
   for pool in pools:
    key=digest({'pool':pool['fingerprint'],'promotion':promo})
    with self.db() as db:saved=db.execute('SELECT payload FROM game_cache WHERE key=?',(key,)).fetchone()
    if saved:cached_games[key]=json.loads(saved[0])
    else:queued.append({'key':key,'rows':pool['rows'],'settings':{**c,'book':book,'gameId':pool['game']['id'],'now':self.clock().timestamp()*1000,'evidence':pool['evidence'],'boost':promo['boostPercent'] if promo else 0,'promotionVerified':bool(promo),'promotion':promo}})
   if self.solver is engine and queued and deadline-time.monotonic()>.2:
    def progress(event):self.progress={'status':'searching','book':book,'gamesDiscovered':len(pools),'gamesCompleted':len(cached_games)+event['completed'],'currentGame':event['gameId'],'legCounts':[c['minLegs'],c['maxLegs']],'elapsedMs':(time.monotonic()-start)*1000,'etaSeconds':None}
    batch=batch_engine(queued,self.parlay.node(),deadline-time.monotonic(),progress,self.guard)
   for index,pool in enumerate(pools):
    self.progress={'status':'searching','book':book,'gamesDiscovered':len(pools),'gamesCompleted':index,'currentGame':pool['game']['id'],'legCounts':[c['minLegs'],c['maxLegs']],'startedAt':self.clock().isoformat(),'elapsedMs':(time.monotonic()-start)*1000,'etaSeconds':None}
    if self.guard():raise BlockingIOError('Yielded to higher-priority collection or settlement')
    key=digest({'pool':pool['fingerprint'],'promotion':promo})
    cached=cached_games.get(key)
    reused=bool(cached);remaining=deadline-time.monotonic()
    if cached:r=cached
    elif key in batch:
     r=batch[key];r['optimizedAt']=self.clock().isoformat()
     for t in [r.get('primary'),*r.get('alternatives',[])]:
      if t:validate_ticket(t,{**c,'book':book,'legCount':len(t['legs'])},pool['game']['id'],pool['rows'])
     with self.db() as db:db.execute('INSERT OR IGNORE INTO game_cache VALUES(?,?)',(key,encode(r)))
    elif self.solver is not engine and remaining>.15:
     settings={**c,'book':book,'gameId':pool['game']['id'],'now':self.clock().timestamp()*1000,'evidence':pool['evidence'],'maxRuntimeMs':max(1,int(min(1,remaining/max(1,len(pools)-index))*.8*1000)),'boost':promo['boostPercent'] if promo else 0,'promotionVerified':bool(promo),'promotion':promo}
     try:
      r=self.solver(pool['rows'],settings,self.parlay.node(),remaining)
      r['optimizedAt']=self.clock().isoformat()
      for t in [r.get('primary'),*r.get('alternatives',[])]:
       if t:validate_ticket(t,{**settings,'legCount':len(t['legs'])},pool['game']['id'],pool['rows'])
      with self.db() as db:db.execute('INSERT OR IGNORE INTO game_cache VALUES(?,?)',(key,encode(r)))
     except (subprocess.TimeoutExpired,RuntimeError,ValueError) as e:r={'status':'data-unavailable','primary':None,'alternatives':[],'error':str(e)[:200],'search':{'proven':False,'timedOut':True}}
    else:r={'status':'timed-out','primary':None,'alternatives':[],'search':{'proven':False,'timedOut':True}}
    # Reattest unchanged prices with the current snapshot without reoptimizing.
    mapping={l['id']:l for l in pool['rows']}
    for t in [r.get('primary'),*r.get('alternatives',[])]:
     if t:t['legs']=[mapping.get(l['id'],l) for l in t['legs']]
    r.setdefault('roles',{'target':(r.get('bestTarget') or {}).get('id'),'probability':(r.get('highestProbability') or {}).get('id')});r.pop('byLegCount',None);r.pop('settings',None);r.pop('bestTarget',None);r.pop('highestProbability',None)
    results.append({'gameId':pool['game']['id'],'game':pool['game'],'result':r,'coverage':pool['coverage'],'coverageComplete':False,'evidenceIds':sorted(e['id'] for e in pool['evidence']),'marketSnapshot':pool['marketSnapshot'],'reused':reused,'poolKey':key})
   winner=next(iter(sorted((g['result']['primary'] for g in results if g['result'].get('primary')),key=lambda t:(-t['logScore'] if t['logScore'] is not None else math.inf,-t['evidenceQuality'],t['unverifiedConcerns'],t['returned'],t['id']))),None)
   now=self.clock();run={'id':str(uuid.uuid4()),'version':VERSION,'book':book,'slate':schedule['date'],'settings':c,'promotion':promo,'inputHash':fingerprint,'completedAt':now.isoformat(),'elapsedMs':(time.monotonic()-start)*1000,'primary':winner,'games':results,'status':'completed' if winner else 'no-valid-ticket' if all(g['result']['search']['proven'] for g in results) else 'data-unavailable','coverage':'Provider completeness unknown. Results are limited to received current offers.','searchProven':bool(results) and all(g['result']['search']['proven'] for g in results),'progress':{**self.progress,'status':'complete','gamesCompleted':len(results),'currentGame':None}}
   # Publish one complete run atomically. Never publish an unfinished incumbent.
   with self.db() as db:
    db.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(run['id'],book,schedule['date'],fingerprint,encode(run)));db.execute('INSERT OR REPLACE INTO latest VALUES(?,?)',(book,run['id']))
   self.progress=run['progress']
  except BlockingIOError as e:self.progress={**self.progress,'status':'waiting-for-collection','message':str(e)}
  except Exception as e:self.last_error=str(e)[:250];self.progress={**self.progress,'status':'data-unavailable','message':self.last_error}
  finally:self.active=False;self.next_tick=time.monotonic()+30
 def report(self,book):
  self.check_book(book)
  with self.db() as db:r=db.execute('SELECT r.payload FROM latest l JOIN runs r ON r.id=l.run_id WHERE l.book=?',(book,)).fetchone()
  run=json.loads(r[0]) if r else None;c=self.settings(book);now=self.clock();stale=[]
  if run:
   if run['settings']!=c:stale.append('Strategy changed; waiting for scheduled recomputation')
   if run['slate']!=tonight_date(now):stale.append('Previous slate')
   for g in run['games']:
    if sorted(e['id'] for e in self.parlay.evidence(book,g['gameId']))!=g.get('evidenceIds',[]):stale.append('Compatibility observations changed; waiting for scheduled recomputation')
    for l in [l for t in [g['result'].get('primary'),*g['result'].get('alternatives',[])] if t for l in t['legs']]:
     if availability_blocked(getattr(self.parlay,'context',lambda row:row)(l),now):stale.append('Confirmed unavailable player; waiting for scheduled recomputation')
     try:
      if instant(l['startsAt'])<=now or (now-instant(l.get('checkedAt') or l.get('updatedAt'))).total_seconds()>900:stale.append('A game started or market prices need refreshing');break
     except (ValueError,TypeError):stale.append('Market freshness unavailable');break
   if run.get('promotion'):
    try:
     if self.promotion(book,c)!=run['promotion']:stale.append('Promotion terms changed')
    except (KeyError,ValueError):stale.append('Promotion no longer available')
  promotions=[{'id':p['id'],'label':p['label'],'boostPercent':p['boostPercent']} for p in self.boost.list() if p['book']==book and p['status']=='available'] if self.boost else []
  return {'book':book,'settings':c,'run':run,'stale':bool(stale),'staleReasons':sorted(set(stale)),'progress':copy.deepcopy(self.progress) if self.progress.get('book')==book else {'status':'waiting-for-existing-scheduler','book':book},'error':self.last_error,'promotions':promotions,'readOnly':True}
 def generated(self,id,ticket_id):
  with self.db() as db:r=db.execute('SELECT payload FROM runs WHERE id=?',(id,)).fetchone()
  if not r:raise ValueError('Saved automatic run not found')
  run=json.loads(r[0]);tickets=[t for g in run['games'] for t in [g['result'].get('primary'),*g['result'].get('alternatives',[])] if t];t=next((t for t in tickets if t['id']==ticket_id),None)
  if not t:raise ValueError('Ticket is not in this completed run')
  c={**run['settings'],'book':run['book'],'boost':run['promotion']['boostPercent'] if run.get('promotion') else 0,'gameId':t['legs'][0]['gameId'],'gameMode':'same-game','legCount':len(t['legs']),'optimizerVersion':VERSION,'promotionVersion':run.get('promotion',{}).get('version') if run.get('promotion') else None}
  if any(availability_blocked(getattr(self.parlay,'context',lambda row:row)(l),self.clock()) for l in t['legs']):raise ValueError('A player is now confirmed Out; wait for refreshed picks')
  validate_ticket(t,c,c['gameId']);return t,c
 def verify(self,id,ticket_id):
  t,c=self.generated(id,ticket_id)
  if any(c[k]!=self.settings(c['book'])[k] for k in DEFAULTS):raise ValueError('Strategy changed; wait for recomputation')
  s=self.schedule();now=self.clock();g=next((g for g in s.get('games',[]) if g['id']==c['gameId'] and eligible(g,now)),None)
  if not g or s.get('date')!=tonight_date(now) or s.get('stale') or (now-instant(s['fetchedAt'])).total_seconds()>360:raise ValueError('A fresh pregame schedule is required before copying')
  pools=self.snapshot(s,c['book'],c,game_id=g['id']);pool=next((p for p in pools if p['game']['id']==g['id']),None)
  if not pool:raise ValueError('Current market unavailable')
  current={l['id']:l for l in pool['rows']};legs=[]
  for l in t['legs']:
   row=current.get(l['id']);stamp=(row or {}).get('checkedAt') or (row or {}).get('updatedAt')
   if not row or row.get('american')!=l.get('american') or row.get('decimal')!=l.get('decimal') or row.get('recommendation',{}).get('estimatedHit')!=l['recommendation']['estimatedHit'] or row.get('offerUnavailable') or row.get('priceStale') or not row.get('recommendation',{}).get('eligible') or not -120<=(now-instant(stamp)).total_seconds()<=900:raise ValueError('This ticket changed or aged; wait for the refreshed automatic results')
   legs.append(row)
  assessment=node_optimize({'operation':'compatibility','legs':legs,'book':c['book'],'evidence':pool['evidence'],'now':now.timestamp()*1000,'maxRuntimeMs':1000},self.parlay.node())
  if assessment['blocked']:raise ValueError('New sportsbook feedback or logical redundancy blocks this ticket')
  if c['promotionId']:
   promo=self.promotion(c['book'],c)
   if promo['version']!=c['promotionVersion']:raise ValueError('Promotion terms changed; wait for recomputation')
   if s['date'] not in promo['dates'] or not promo['minLegs']<=len(legs)<=promo['maxLegs'] or any(l['metric'] not in promo['markets'] for l in legs):raise ValueError('This ticket no longer meets the promotion terms')
   request=encode({'operation':'checked-quote','evidence':pool['evidence'],'legs':legs,'settings':c,'now':now.timestamp()*1000})
   p=subprocess.run([self.parlay.node(),'--max-old-space-size=64',str(ROOT/'automatic_optimizer.mjs')],input=request,text=True,capture_output=True,timeout=3,check=True)
   quoted=json.loads(p.stdout)
   if not quoted['check']['valid'] or quoted['compatibility']['blocked']:raise ValueError('Save a checked exact-ticket quote before copying a configured boosted ticket')
   decimal=quoted['check']['decimal']
   if decimal+1e-10<promo['minOdds'] or promo['maxOdds'] is not None and decimal>promo['maxOdds']+1e-10:raise ValueError('The actual exact-ticket price does not meet this promotion’s odds terms')
   c.update(actualQuote=str(quoted['quote']['american']),actualQuoteMeta=quoted['quote'],bonusCap=promo['bonusCap'],promotionVersion=promo['version'])
  return {'legs':legs,'settings':c,'compatibility':assessment,'optimizerVersion':VERSION}

class IdleMaintenance:
 """Composes existing maintenance, without creating a scheduler or worker."""
 def __init__(self,previous,automatic):self.previous=previous;self.automatic=automatic
 def due(self):return bool(self.previous and self.previous.due()) or self.automatic.due()
 def maintain(self):
  if self.previous and self.previous.due():self.previous.maintain()
  if self.automatic.due():self.automatic.maintain()
