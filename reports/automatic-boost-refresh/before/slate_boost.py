"""Automatic, bounded boost allocation. Reads shared feeds; writes only boost DB.

No shadow callback, bet insertion, dependency model, scheduler or baseline edits.
"""
from datetime import datetime,timezone
from pathlib import Path
import copy,json,os,shutil,subprocess,threading,time
from boost_store import BoostStore,CORE,digest,utc
from parlay_service import board_verified,observation_time
from research_markets import eligible
from recommendations import model_context
from points import quote_is_fresh
from betlog import instant
from sgp_feedback import ticket_id
ROOT=Path(__file__).resolve().parent

def run_engine(payload,node):
    raw=json.dumps(payload,allow_nan=False)
    if len(raw)>16*1024*1024:raise ValueError('Boost snapshot too large')
    cmd=([shutil.which('nice'),'-n','15'] if shutil.which('nice') else [])
    if hasattr(os,'sched_getaffinity') and shutil.which('taskset'):cmd += [shutil.which('taskset'),'-c',str(min(os.sched_getaffinity(0)))]
    if shutil.which('prlimit'):cmd += [shutil.which('prlimit'),'--cpu=4:5','--']
    p=subprocess.run(cmd+[node,'--max-old-space-size=192',str(ROOT/'slate_boost_optimizer.mjs')],input=raw,capture_output=True,text=True,cwd=ROOT,timeout=7)
    if p.returncode:raise RuntimeError('Boost evaluation failed: '+p.stderr[:300])
    if len(p.stdout)>16*1024*1024:raise RuntimeError('Boost result too large')
    return json.loads(p.stdout)

def ranking(e):
    t=e['ticket'];return (-t['independentProbability'],-t['evidenceQuality'],len(t['compatibility']['flags']),-t['boostedReturn'],e['gameId'],t['id'])

class SlateBoostService:
    def __init__(self,parlay,path,guard=lambda:None,clock=utc,engine=run_engine,autostart=False):
        self.parlay=parlay;self.store=BoostStore(path,clock);self.guard=guard;self.clock=clock;self.engine=engine
        self.lock=threading.RLock();self.engine_lock=threading.Lock();self.wake=threading.Event();self.stop=threading.Event();self.active=False;self.health={'status':'idle','error':None};self.retry={};self.last_attempt={}
        self.thread=None
        if autostart:
            self.thread=threading.Thread(target=self.loop,daemon=True,name='slate-boost');self.thread.start()
    def close(self):
        self.stop.set();self.wake.set()
        if self.thread:self.thread.join(timeout=2)
    def invoke(self,payload):
        if not self.engine_lock.acquire(blocking=False):raise BlockingIOError("A boost search is finishing; retry shortly")
        try:
            reason=self.guard()
            if reason:raise BlockingIOError(reason)
            return self.engine(payload,self.parlay.node())
        finally:self.engine_lock.release()
    def loop(self):
        # Startup waits for the existing scheduler to acquire its own lease.
        while not self.stop.is_set():
            try:self.tick()
            except Exception as e:self.health={'status':'retry','error':str(e)[:250]}
            self.wake.wait(30);self.wake.clear()
    def save(self,data):
        p=self.store.save(data);self.wake.set();return p
    def use(self,data):
        p=self.store.use(data['promotionId'],data['version'],data['requestId']);self.wake.set();return p
    def priors(self,day,book):
        values=self.parlay.prior(day,book)
        with self.parlay.lock:cached=copy.deepcopy(self.parlay.cache)
        for k,b in cached.items():
            if k[0]==day and k[1]==book:values.setdefault((k[2],k[3]),[]).append(b)
        for b in self.store.boards(day,book):values.setdefault((b['game']['id'],b['metric']),[]).append(b)
        return values
    def snapshot(self,schedule,book,refresh=False,deadline=None):
        day=schedule['date'];season=schedule['season'];now=self.clock();priors=self.priors(day,book);out=[]
        for g in schedule['games']:
            if not eligible(g,now):continue
            ctx=model_context(day,g);boards=[];coverage=[];rows=[]
            for metric in CORE:
                choices=priors.get((g['id'],metric),[]);b=max(choices,key=lambda b:observation_time(b,now)) if choices else None
                key=(day,book,g['id'],metric);verified=board_verified(b,g,day,season,ctx['seasonType'],book,metric,self.clock())
                # Single collector, shared feed locks/cooldowns; only missing or
                # stale snapshots refresh. Never refresh merely on page load.
                if not verified and refresh and time.monotonic()-self.retry.get(key,-1e10)>300 and (deadline is None or time.monotonic()<deadline) and not self.guard():
                    self.retry[key]=time.monotonic()
                    cancel=lambda:self.stop.is_set() or bool(self.guard()) or (deadline is not None and time.monotonic()>deadline)
                    previous=b
                    try:b,detail=self.parlay.scanner(g,metric,day,season,ctx['seasonType'],book,{'marketWorkers':1,'marketTimeoutSeconds':20,'minimumLeadSeconds':0},cancel)
                    except Exception:b=previous
                    if previous and (not b or observation_time(previous,self.clock())>observation_time(b,self.clock())):b=previous
                    if b:self.store.board(day,book,g['id'],metric,b)
                    verified=board_verified(b,g,day,season,ctx['seasonType'],book,metric,self.clock())
                coverage.append({'metric':metric,'status':('ready' if b.get('rows') else 'empty') if verified else 'unavailable','pricesAt':b.get('pricesAt') if b else None,'emptyConfirmed':bool(b and b.get('emptyConfirmed'))})
                if b:boards.append(b)
                # Only verified boards reach the exact solver. Unloaded/stale
                # categories remain explicit gaps, never confirmed empty.
                if verified:
                    for r in b.get('rows',[]):
                        if r.get('book')==book and r.get('gameId')==g['id'] and r.get('metric')==metric and r.get('team') in (g['away']['abbreviation'],g['home']['abbreviation']):rows.append({**r,'startsAt':g['startsAt'],'gameStatus':g['status']})
            out.append({'gameId':g['id'],'game':g,'gameLabel':g['away']['abbreviation']+' @ '+g['home']['abbreviation'],'candidates':rows,'coverage':coverage,'coverageComplete':all(c['status'] in ('ready','empty') for c in coverage),'compatibilityEvidence':self.parlay.evidence(book,g['id'])})
        return out
    def tick(self):
        self.store.expire();promos=[p for p in self.store.list() if p['status']=='available']
        if not promos:self.health={'status':'idle','error':None};return
        reason=self.guard()
        if reason:self.health={'status':'waiting','error':None,'note':reason};return
        with self.lock:
            if self.active:return
            self.active=True
        try:
            schedule=self.parlay.current_schedule();deadline=time.monotonic()+90;total_budget=20000
            for book in ('fanduel','bet365'):
                ps=[p for p in promos if p['book']==book and schedule['date'] in p['dates']]
                if not ps:continue
                if self.guard():break
                snapshots=self.snapshot(schedule,book,refresh=True,deadline=deadline)
                for p in ps:
                    if self.guard() or time.monotonic()>deadline:break
                    if self.store.get(p['id'])['version']!=p['version']:continue
                    # Include all relevant input prices, support, compatibility,
                    # schedule and promo terms. Ignore collection bookkeeping.
                    fingerprint=digest({'version':'slate-boost-exact-adapter-v1','promotion':p,'games':snapshots})
                    old=self.store.latest(p['id'])
                    if old and old['inputHash']==fingerprint:
                        # Timeouts may retry every five minutes, never each poll.
                        if old.get('searchComplete') or time.monotonic()-self.last_attempt.get(p['id'],-1e10)<300:continue
                    self.last_attempt[p['id']]=time.monotonic();entries=[]
                    allowance=max(100,min(2000,total_budget//max(1,len(snapshots)*len(promos))))
                    for snap in snapshots:
                        if self.guard() or time.monotonic()>deadline:break
                        try:r=self.invoke({'promotion':p,**{k:snap[k] for k in ('candidates','gameId','coverageComplete','compatibilityEvidence')},'maxRuntimeMs':allowance,'now':self.clock().timestamp()*1000})
                        except (RuntimeError,subprocess.TimeoutExpired) as e:r={'gameId':snap['gameId'],'ticket':None,'status':'needs-refresh','search':{'completion':'worker-limit','provenOptimal':False},'error':str(e)[:200]}
                        r.update(game=snap['game'],gameLabel=snap['gameLabel'],coverage=snap['coverage'],coverageComplete=snap['coverageComplete'],compatibilityHash=digest(snap['compatibilityEvidence']));entries.append(r)
                    # Recheck schedule and snapshot conditions after all work.
                    post=self.parlay.current_schedule();valid={g['id']:g for g in post['games'] if eligible(g,self.clock())};latest=self.priors(schedule['date'],book)
                    for e in entries:
                        if e['gameId'] not in valid or valid[e['gameId']]['startsAt']!=e['game']['startsAt'] or post['date']!=schedule['date'] or not self.ticket_current(e,latest,p):
                            e.update(ticket=None,status='needs-refresh');e['search']['provenOptimal']=False
                    ranked=sorted([e for e in entries if e.get('ticket')],key=ranking)
                    for i,e in enumerate(ranked):e['rank']=i+1
                    complete=len(entries)==len(snapshots) and not(set(valid)-{v['gameId'] for v in snapshots}) and all(e.get('coverageComplete') for e in entries)
                    exhausted=len(entries)==len(snapshots) and all(e['search']['completion']=='exhausted' for e in entries)
                    result={'slateDate':schedule['date'],'entries':entries,'leaderGameId':ranked[0]['gameId'] if ranked else None,'status':'provisional' if ranked else 'no-candidate' if complete and exhausted else 'needs-refresh','message':'Highest independence hit estimate meeting the boosted target.' if ranked else 'No qualifying boost opportunity found.','coverageComplete':complete,'searchComplete':exhausted,'slateOptimalWithinHypotheticalPrices':bool(ranked) and complete and exhausted,'rankingBasis':'Hypothetical multiplied individual prices; actual exact-ticket SGP prices across the slate are unverified.','modelId':'independence-baseline-v1','evaluationVersion':'slate-boost-evaluation-v1'}
                    if self.store.get(p['id'])['version']==p['version']:self.store.record(p,fingerprint,result)
            self.health={'status':'idle','error':None,'checkedAt':self.clock().isoformat()}
        finally:
            with self.lock:self.active=False
    def ticket_current(self,e,priors,p):
        t=e.get('ticket')
        if not t:return True
        if digest(self.parlay.evidence(p['book'],e['gameId']))!=e['compatibilityHash']:return False
        for l in t['legs']:
            if l['gameId']!=e['gameId'] or l['book']!=p['book'] or not quote_is_fresh(l.get('checkedAt') or l.get('updatedAt'),self.clock()):return False
            choices=priors.get((e['gameId'],l['metric']),[])
            if not choices:return False
            b=max(choices,key=lambda b:observation_time(b,self.clock()))
            if not board_verified(b,e['game'],b.get('date'),b.get('season'),b.get('seasonType'),p['book'],l['metric'],self.clock()):return False
            r=next((r for r in b.get('rows',[]) if ticket_id([r])==ticket_id([l])),None)
            if not r or any(r.get(k)!=l.get(k) for k in ('american','decimal')) or r.get('recommendation')!=l.get('recommendation') or r.get('offerUnavailable') or r.get('priceStale'):return False
        return True
    def report(self):
        # Read persisted answers only; no sportsbook/NBA/Node work on page load.
        promos=self.store.list();results=[]
        for p in promos:
            e=self.store.latest(p['id'])
            if not e:continue
            if p['status']!='available' or e['promotionVersion']!=p['version']:e={**e,'leaderGameId':None,'status':p['status'] if p['status']!='available' else 'needs-refresh'}
            else:
                # Cache readers join existing provider snapshots only. Schedule
                # refresh is owned by background, never a per-page computation.
                priors=self.priors(e['slateDate'],p['book']);entries=copy.deepcopy(e['entries'])
                for v in entries:
                    if v.get('ticket') and (not eligible(v['game'],self.clock()) or not self.ticket_current(v,priors,p)):v.update(status='needs-refresh',ticket=None)
                leader=next((v for v in entries if v['gameId']==e['leaderGameId'] and v.get('ticket')),None)
                if not leader:e={**e,'entries':entries,'leaderGameId':None,'status':'needs-refresh' if e['leaderGameId'] else e['status']}
            leader=next((v for v in e['entries'] if v['gameId']==e.get('leaderGameId') and v.get('ticket')),None)
            if leader:
                qs=self.store.quotes(e['id']);q=qs[0] if qs else None
                if q and q['quote'].get('promotionVersion')==p['version'] and -120<=(self.clock()-instant(q['quote']['observedAt'])).total_seconds()<=900:
                    e=copy.deepcopy(e);e['actualQuote']=q;e['ticketQuoteStatus']='quote-verified' if q['assessment'].get('valid') else 'unverified'
                    if q['assessment'].get('valid') and not q['assessment'].get('eligible'):e.update(leaderGameId=None,status='no-candidate',message='No qualifying boost opportunity found. The actual ticket quote misses the promotion odds or return target.')
                elif q:e={**e,'ticketQuoteStatus':'stale','actualQuote':q}
            results.append(e)
        return {'promotions':promos,'evaluations':results,'health':{**self.health,'active':self.active},'automatic':True}
    def verify(self,evaluation_id):
        if self.active:raise BlockingIOError('Background boost evaluation is finishing; retry shortly')
        e=self.store.evaluation(evaluation_id);p=self.store.get(e['promotionId'])
        if p['status']!='available' or p['version']!=e['promotionVersion']:raise ValueError('Promotion changed or is no longer available')
        v=next((v for v in e['entries'] if v['gameId']==e['leaderGameId'] and v.get('ticket')),None)
        if not v:raise ValueError('No current boost candidate')
        schedule=self.parlay.current_schedule();g=next((g for g in schedule['games'] if g['id']==v['gameId']),None)
        if not g or not eligible(g,self.clock()) or g['startsAt']!=v['game']['startsAt'] or schedule['date']!=e['slateDate']:raise ValueError('Game started or schedule changed')
        if not self.ticket_current(v,self.priors(e['slateDate'],p['book']),p):self.wake.set();raise ValueError('Prices, evidence or compatibility changed. Wait for refreshed boost evaluation.')
        compat=self.invoke({'operation':'compatibility','legs':v['ticket']['legs'],'book':p['book'],'evidence':self.parlay.evidence(p['book'],g['id']),'now':self.clock().timestamp()*1000})
        if compat['blocked']:raise ValueError('The exact ticket is now incompatible')
        return {'promotion':p,'entry':v,'evaluationId':e['id']}
    def save_quote(self,data):
        if data.get('allLegsAccepted') is not True:raise ValueError('Confirm the sportsbook accepted this complete ticket')
        v=self.verify(data['evaluationId']);q=self.invoke({'operation':'quote',**v,'american':data['american'],'now':self.clock().timestamp()*1000})
        self.store.quote(v['evaluationId'],q);self.wake.set();return q
    def quote_status(self,id):
        v=self.verify(id);quotes=self.store.quotes(id)
        if not quotes:return {'valid':False,'reason':'No actual exact-ticket quote recorded'}
        q=quotes[0]['quote'];return self.invoke({'operation':'quote-check',**v,'quote':q,'now':self.clock().timestamp()*1000})
