"""Selected-game Lab with bounded cached-input interactive execution.

No model, wager, forecast or research-policy writes. Existing automatic tables
hold versioned runs/cache entries; no migration or new scheduler is needed.
"""
import copy,json,math,re,subprocess,time,uuid
from automatic_parlay import AutomaticParlay,DEFAULTS,config,encode,digest,engine,CORE,ROOT
from parlay_service import board_verified,observation_time
from recommendations import model_context
from research_markets import eligible
from matchups import tonight_date
from betlog import instant
from sgp_validation import validate_ticket
from pregame_intelligence import blocked as availability_blocked

VERSION='selected-game-frontier-v1'
EXTRA={'minimumReturn':100,'higherPayoutMinProbability':10}
DECISION_FIELDS=('id','book','gameId','playerId','team','metric','threshold','american','decimal','startsAt','gameStatus','priceStale','offerUnavailable','recommendation','dataQuality')
def settings_config(data):
 if not isinstance(data,dict) or set(data)-set(DEFAULTS)-set(EXTRA):raise ValueError('Unknown strategy setting')
 c={**config({k:v for k,v in data.items() if k in DEFAULTS}),**EXTRA,**{k:v for k,v in data.items() if k in EXTRA}}
 # The selected-game budget is per game, rather than divided across the slate.
 if 'maxRuntimeMs' not in data:c['maxRuntimeMs']=2500
 for k,lo,hi in [('minimumReturn',.01,1e7),('higherPayoutMinProbability',0,100)]:
  if isinstance(c[k],bool) or not isinstance(c[k],(int,float)) or not math.isfinite(c[k]) or not lo<=c[k]<=hi:raise ValueError('Invalid '+k)
 return c

class SelectedGameLab(AutomaticParlay):
 def __init__(self,*a,dispatch=None,cache_only=False,**kw):
  super().__init__(*a,**kw);self.selection=None;self.revision=0;self.future=None;self.dispatch=dispatch;self.refresh_after={};self.view_cache={};self.cache_only=cache_only;self.queued_at=None;self.wait_limit=45
 def settings(self,book):
  self.check_book(book)
  with self.db() as db:r=db.execute('SELECT payload FROM strategy WHERE book=?',(book,)).fetchone()
  return settings_config(json.loads(r[0]) if r else {})
 def save(self,book,data):
  self.check_book(book);c=settings_config(data)
  if any(l['book']!=book for l in c['lockedLegs']):raise ValueError('Locks belong to a different sportsbook')
  if c['promotionId']:self.promotion(book,c)
  with self.db() as db:db.execute('INSERT OR REPLACE INTO strategy VALUES(?,?)',(book,encode(c)))
  with self.lock:self.revision+=1;self.view_cache.clear()
  self.wake();return {'book':book,'settings':c,'status':'queued'}
 def wake(self):
  self.next_tick=0
  with self.lock:
   # Changed scopes get their own deadline while the old worker exits.
   if self.progress.get('revision')!=self.revision:
    self.queued_at=time.monotonic()
    if self.selection:self.progress={'status':'queued','book':self.selection[0],'gameId':self.selection[1],'revision':self.revision,'requestId':str(uuid.uuid4()),'queuedAt':self.clock().isoformat(),'message':'Waiting for the bounded interactive worker.'}
   if self.dispatch and not self.active and (self.future is None or self.future.done()):
    self.queued_at=time.monotonic()
    self.future=self.dispatch(self.maintain)
 def select(self,book,game=None):
  self.check_book(book)
  if not isinstance(game,str) or not re.fullmatch(r'\d{10}',game):raise ValueError('Select a matchup from Tonight’s Games')
  with self.lock:
   if self.selection!=(book,game):self.selection=(book,game);self.revision+=1
   self.last_error=None
  self.wake();return {'book':book,'gameId':game,'status':'queued'}
 @staticmethod
 def view_key(book,game):return 'selected:'+VERSION+':'+book+':'+str(game)
 def selected_pool(self,schedule,book,c,game):
  subset={**schedule,'games':[g for g in schedule['games'] if g['id']==game]}
  pools=self.snapshot(subset,book,c)
  if not pools:raise ValueError('This matchup is no longer open for pregame recommendations')
  pool=pools[0]
  # Quote-only acceptance updates pricing immediately, not selection inputs.
  # Negative pair/ticket evidence and exact acceptance exceptions still re-search.
  now=self.clock();active=[]
  for e in pool['evidence']:
   try:
    if -120<=(now-instant(e['observedAt'])).total_seconds()<=900:active.append(e)
   except (ValueError,TypeError,KeyError):continue
  constraints=active if any(e.get('status')!='accepted' or e.get('addedKey') and e.get('baseQuote') for e in active) else []
  stable=[]
  for row in pool['rows']:
   try:fresh=-120<=(now-instant(row.get('checkedAt') or row.get('updatedAt'))).total_seconds()<=900
   except (ValueError,TypeError):fresh=False
   stable.append({**{k:row.get(k) for k in DECISION_FIELDS},'current':fresh,'availabilityBlocked':availability_blocked(row,now)})
  pool['fingerprint']=digest({'version':VERSION,'game':game,'rows':sorted(stable,key=encode),'coverage':pool['coverage'],'constraints':constraints})
  pool['marketSnapshot']=digest(sorted([{'id':r['id'],'checkedAt':r.get('checkedAt'),'updatedAt':r.get('updatedAt')} for r in pool['rows']],key=encode))
  return pool
 def refresh_markets(self,schedule,book,c,game,cancel):
  pool=self.selected_pool(schedule,book,c,game);g=pool['game'];kind=model_context(schedule['date'],g)['seasonType']
  # Existing shared scanners respect feed locks, quotas, cooldowns and provider
  # backoff. One attempt per missing category per minute, never resurrect older.
  for metric in CORE:
   if cancel():raise BlockingIOError('Selection changed or higher-priority work is due')
   key=(schedule['date'],book,game,metric,schedule['season'],kind)
   choices=list(self.parlay.prior(schedule['date'],book).get((game,metric),[]))
   with self.parlay.lock:
    if self.parlay.cache.get(key):choices.append(self.parlay.cache[key])
   if self.boost:choices += [b for b in self.boost.boards(schedule['date'],book) if b.get('game',{}).get('id')==game and b.get('metric')==metric]
   b=max(choices,key=lambda b:observation_time(b,self.clock())) if choices else None
   if board_verified(b,g,schedule['date'],schedule['season'],kind,book,metric,self.clock()):continue
   if time.monotonic()<self.refresh_after.get(key,0):continue
   self.refresh_after[key]=time.monotonic()+60
   self.progress.update(status='loading-markets',market=metric,marketsCompleted=CORE.index(metric),elapsedMs=(time.monotonic()-self.started)*1000)
   try:
    fresh,_=self.parlay.scanner(g,metric,schedule['date'],schedule['season'],kind,book,{'automatic':True,'marketWorkers':1,'marketTimeoutSeconds':15,'minimumLeadSeconds':0},cancel)
    if fresh and not cancel():
     with self.parlay.lock:
      old=self.parlay.cache.get(key)
      if not old or observation_time(fresh,self.clock())>=observation_time(old,self.clock()):self.parlay.cache[key]=copy.deepcopy(fresh)
   except (OSError,RuntimeError,ValueError):pass # Other valid categories survive.
  return self.selected_pool(schedule,book,c,game)
 def maintain(self):
  with self.lock:
   if self.active or not self.selection:return
   reason=self.guard()
   if reason:
    self.progress={'status':'deferred','book':self.selection[0],'gameId':self.selection[1],'message':reason,'terminal':True};self.next_tick=time.monotonic()+30;return
   if self.progress.get('status')=='queued' and self.queued_at is not None and time.monotonic()-self.queued_at>self.wait_limit:
    self.progress={'status':'timed-out','book':self.selection[0],'gameId':self.selection[1],'message':'The interactive worker did not start within 45 seconds. Your selections are unchanged.','terminal':True};self.next_tick=time.monotonic()+30;return
   self.active=True;selection=self.selection;revision=self.revision
  self.started=time.monotonic();book,game=selection;self.last_error=None
  self.progress={'status':'loading-markets','book':book,'gameId':game,'revision':revision,'elapsedMs':0,'etaSeconds':None,'queueWaitMs':max(0,(self.started-(self.queued_at or self.started))*1000) if self.progress.get('status')=='queued' else 0,'requestId':self.progress.get('requestId',str(uuid.uuid4()))}
  cancel=lambda:self.selection!=selection or self.revision!=revision or time.monotonic()-self.started>self.wait_limit or bool(self.guard())
  try:
   schedule=copy.deepcopy(self.schedule());now=self.clock();c=self.settings(book)
   if not schedule or schedule.get('stale') or schedule.get('date')!=tonight_date(now) or not -120<=(now-instant(schedule['fetchedAt'])).total_seconds()<=360:raise RuntimeError('The app is refreshing tonight’s schedule')
   if any(l['gameId']!=game for l in c['lockedLegs']):raise ValueError('Saved locks belong to another game. Clear them in Strategy settings.')
   promo=self.promotion(book,c)
   if promo and schedule['date'] not in promo['dates']:raise ValueError('Promotion does not cover this date')
   pool=self.selected_pool(schedule,book,c,game) if self.cache_only else self.refresh_markets(schedule,book,c,game,cancel)
   if cancel():raise BlockingIOError('Selection changed or higher-priority work is due')
   fingerprint=digest({'version':VERSION,'pool':pool['fingerprint'],'settings':c,'promotion':promo})
   cache_key='frontier:'+fingerprint
   with self.db() as db:saved=db.execute('SELECT payload FROM game_cache WHERE key=?',(cache_key,)).fetchone()
   settings={**c,'book':book,'gameId':game,'now':self.clock().timestamp()*1000,'evidence':pool['evidence'],'boost':promo['boostPercent'] if promo else 0,'promotionVerified':bool(promo),'promotion':promo}
   self.progress.update(status='searching',legCounts=[c['minLegs'],c['maxLegs']],elapsedMs=(time.monotonic()-self.started)*1000)
   if saved:
    result=json.loads(saved[0]);current_rows={r['id']:r for r in pool['rows']}
    # A matching decision fingerprint can carry newer price observations and
    # availability context. Rebind only unchanged contracts to those actual
    # source rows, then apply the same full-snapshot validator as fresh solves.
    for ticket in [result.get('primary'),*result.get('alternatives',[])]:
     if not ticket:continue
     refreshed=[]
     for leg in ticket['legs']:
      row=current_rows.get(leg['id'])
      if row is None or any(row.get(k)!=leg.get(k) for k in DECISION_FIELDS):raise ValueError('Cached SGP differs from its discovered market snapshot')
      refreshed.append(row)
     ticket['legs']=refreshed
   else:
    # Same nice/taskset/192-MiB limits as the existing automatic optimizer.
    import selected_game_worker
    remaining=min(c['maxRuntimeMs']/1000+12,max(.05,self.wait_limit-(time.monotonic()-self.started)-1))
    result=selected_game_worker.solve(pool['rows'],settings,self.parlay.node(),remaining,cancel)
   for t in [result.get('primary'),*result.get('alternatives',[])]:
    if t:validate_ticket(t,{**settings,'legCount':len(t['legs'])},game,pool['rows'])
   if cancel():raise BlockingIOError('Selection changed; old results discarded')
   latest=copy.deepcopy(self.schedule())
   if latest.get('date')!=schedule['date'] or not any(g['id']==game and g['startsAt']==pool['game']['startsAt'] and eligible(g,self.clock()) for g in latest.get('games',[])):raise BlockingIOError('Matchup started or moved during analysis')
   current=self.selected_pool(latest,book,c,game)
   if current['fingerprint']!=pool['fingerprint']:raise BlockingIOError('Markets changed during analysis; rechecking')
   mapping={r['id']:r for r in current['rows']}
   for t in [result.get('primary'),*result.get('alternatives',[])]:
    if t:t['legs']=[mapping[l['id']] for l in t['legs']]
   run={'id':str(uuid.uuid4()),'version':VERSION,'book':book,'gameId':game,'slate':schedule['date'],'settings':c,'promotion':promo,'inputHash':fingerprint,'completedAt':self.clock().isoformat(),'elapsedMs':(time.monotonic()-self.started)*1000,'primary':result.get('primary'),'games':[{'gameId':game,'game':pool['game'],'result':result,'coverage':pool['coverage'],'coverageComplete':False,'evidenceIds':sorted(e['id'] for e in pool['evidence']),'marketSnapshot':current['marketSnapshot'],'reused':bool(saved)}],'status':result['status'],'searchProven':result['search']['proven']}
   with self.lock:
    if cancel():raise BlockingIOError('Selection changed; old results discarded')
    with self.db() as db:
     db.execute('INSERT OR IGNORE INTO game_cache VALUES(?,?)',(cache_key,encode(result)))
     old=db.execute('SELECT payload FROM game_cache WHERE key=?',(self.view_key(book,game),)).fetchone()
     prior=json.loads(old[0]) if old else None
     # No append-only run write when inputs/price timestamps did not change.
     if prior and prior['inputHash']==fingerprint and prior['games'][0]['marketSnapshot']==current['marketSnapshot']:run=prior
     else:
      db.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(run['id'],book,schedule['date'],fingerprint,encode(run)))
      db.execute('INSERT OR REPLACE INTO game_cache VALUES(?,?)',(self.view_key(book,game),encode(run)))
    self.view_cache[(book,game)]=run
    while len(self.view_cache)>16:self.view_cache.pop(next(iter(self.view_cache)))
   limited=bool(result['search'].get('timedOut'))
   outcome='ready' if result.get('primary') else 'search-limited' if limited else 'incomplete-markets' if any(v['status'] not in ('ready','empty') for v in pool['coverage']) else 'no-candidate'
   message=('Best available recommendations; the search time limit was reached.' if limited else 'Recommendations ready.') if outcome=='ready' else 'Search time limit reached before finding a qualifying ticket. This does not establish that no ticket exists.' if outcome=='search-limited' else 'Available markets do not support a qualifying ticket; missing or stale categories are listed below.' if outcome=='incomplete-markets' else 'No compatible ticket meets these preferences in the available markets.'
   self.progress.update(status='complete',outcome=outcome,terminal=True,message=message,elapsedMs=(time.monotonic()-self.started)*1000,cached=bool(saved))
  except BlockingIOError as e:self.progress.update(status='timed-out' if time.monotonic()-self.started>=self.wait_limit else 'deferred',message=str(e),terminal=True)
  except (TimeoutError,subprocess.TimeoutExpired) as e:self.last_error=str(e)[:220];self.progress.update(status='timed-out',message=self.last_error or 'The bounded optimizer timed out.',terminal=True)
  except Exception as e:self.last_error=str(e)[:220];self.progress.update(status='failed',message=self.last_error,errorType=type(e).__name__,terminal=True)
  finally:
   with self.lock:
    self.active=False;changed=self.selection!=selection or self.revision!=revision
    self.next_tick=time.monotonic()+(0 if changed else 30)
    # Dispatch under the same lock as select/wake: a simultaneous new selection
    # cannot enqueue a second identical worker while this one is exiting.
    if changed and self.dispatch:self.future=self.dispatch(self.maintain)
 def report(self,book,game=None):
  self.check_book(book);c=self.settings(book);run=None;stale=[]
  if game:
   if not re.fullmatch(r'\d{10}',game):raise ValueError('Invalid selected game')
   run=self.view_cache.get((book,game))
   if run is None:
    with self.db() as db:r=db.execute('SELECT payload FROM game_cache WHERE key=?',(self.view_key(book,game),)).fetchone()
    run=json.loads(r[0]) if r else None
   if run:
    if run['settings']!=c:stale.append('Preferences changed; recalculating')
    if run['slate']!=tonight_date(self.clock()):stale.append('Previous date; updating markets')
    try:
     pool=self.selected_pool(copy.deepcopy(self.schedule()),book,c,game)
     if digest({'version':VERSION,'pool':pool['fingerprint'],'settings':c,'promotion':self.promotion(book,c)})!=run['inputHash']:stale.append('Market or availability inputs changed; updating')
    except (ValueError,RuntimeError,KeyError):stale.append('Pregame inputs unavailable or game started')
  evidence=self.parlay.evidence(book,game) if game else []
  promotions=[{'id':p['id'],'label':p['label'],'boostPercent':p['boostPercent']} for p in self.boost.list() if p['book']==book and p['status']=='available'] if self.boost else []
  progress=copy.deepcopy(self.progress) if self.progress.get('book')==book and self.progress.get('gameId')==game else {'status':'queued' if game else 'select-game'}
  if progress.get('status')=='queued' and self.queued_at is not None and time.monotonic()-self.queued_at>self.wait_limit:
   progress.update(status='timed-out',message='The interactive queue exceeded its 45-second limit. No ticket was changed.',terminal=True)
  # Stale choices cannot be actionable; the frontend also invalidates its scope.
  display=copy.deepcopy(run)
  if display and not stale:
   mapping={r['id']:r for r in pool['rows']}
   for t in [display.get('primary'),display['games'][0]['result'].get('primary'),*display['games'][0]['result'].get('alternatives',[])]:
    if t:t['legs']=[mapping.get(l['id'],l) for l in t['legs']]
  return {'book':book,'gameId':game,'settings':c,'run':display,'stale':bool(stale),'staleReasons':stale,'progress':progress,'error':self.last_error if self.selection==(book,game) else None,'promotions':promotions,'evidence':evidence,'readOnly':True}
 def generated(self,id,ticket_id):
  t,c=super().generated(id,ticket_id);c['optimizerVersion']=VERSION
  return t,c
 def verify(self,id,ticket_id):
  t,c=self.generated(id,ticket_id)
  if any(c[k]!=self.settings(c['book'])[k] for k in EXTRA):raise ValueError('Strategy changed; wait for recomputation')
  return super().verify(id,ticket_id)
