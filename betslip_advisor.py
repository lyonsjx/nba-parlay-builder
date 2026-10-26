"""Bounded interactive advisor; only its own append-only interaction journal is written.

Discovery delegates unchanged ParlayService, feeds, cache validators and contracts.
No on_ready shadow callback, model fitting, settlement or scheduler changes.
"""
from pathlib import Path
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
import copy,hashlib,json,math,re,sqlite3,subprocess,threading,time,uuid,shutil,os
from parlay_service import ParlayService,board_verified,observation_time
from betlog import instant
from recommendations import model_context
from pregame_intelligence import blocked as availability_blocked
from research_markets import eligible
from sgp_validation import contract
from points import quote_is_fresh,BOOKS
ROOT=Path(__file__).resolve().parent
CORE=('PTS','REB','AST','FG3M')
METRICS=(*CORE,'PRA','PR','PA','RA','STL','BLK','TOV')
def utc():return datetime.now(timezone.utc)
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(v):return hashlib.sha256(canonical(v).encode()).hexdigest()
def advisor_board_verified(board,game,day,season,kind,book,metric,now):
    # UI season/type describe the historical grid, not the forecast. Reuse a
    # different display context only when the board AND every row attest to
    # the current forecast context. Keep the shared price/identity guards.
    if board and (board.get('season')!=season or board.get('seasonType')!=kind):
        expected=model_context(day,game)
        contexts=[board.get('model') or {},*(r.get('recommendation') or {} for r in board.get('rows',[]))]
        if any(any(context.get(key)!=value for key,value in expected.items()) for context in contexts):return False
        season=board.get('season');kind=board.get('seasonType')
    return board_verified(board,game,day,season,kind,book,metric,now)
def discovery_only(payload,node):
    # ParlayService's collection lifecycle is reused, but no ticket is generated
    # or captured in either shadow cohort during an advisor market scan.
    return {'primary':None,'alternatives':[],'objectives':{},'diagnostics':{'eligible':0,'compatibleGroups':0},'search':{'maxCompatibleGroups':0,'certification':'unknown','provenOptimal':False},'gameId':payload['gameId'],'status':'discovery-only'}
def run_engine(payload,node):
    raw=canonical(payload)
    if len(raw.encode())>16*1024*1024:raise ValueError('Advisor market snapshot exceeds memory limit')
    # OS wrappers constrain only this child. Avoid preexec_fn in a threaded app.
    command=([shutil.which('nice'),'-n','15'] if shutil.which('nice') else [])
    if hasattr(os,'sched_getaffinity') and shutil.which('taskset'):command += [shutil.which('taskset'),'-c',str(min(os.sched_getaffinity(0)))]
    if shutil.which('prlimit'):command += [shutil.which('prlimit'),'--cpu=10:11','--']
    p=subprocess.run(command+[node,'--max-old-space-size=192',str(ROOT/'advisor_optimizer.mjs')],input=raw,text=True,capture_output=True,cwd=ROOT,timeout=13)
    if p.returncode:raise RuntimeError('Advisor analysis failed: '+p.stderr[:300])
    if len(p.stdout)>12*1024*1024:raise RuntimeError('Advisor result exceeds memory limit')
    return json.loads(p.stdout)

def validate_request(data):
    if not isinstance(data,dict) or set(data)-{'slip','settings','requestId'}:raise ValueError('Invalid advisor request')
    if data.get('requestId') is not None and (not isinstance(data['requestId'],str) or not re.fullmatch(r'[0-9a-f-]{36}',data['requestId'])):raise ValueError('Invalid advisor request identity')
    slip=data.get('slip');s=data.get('settings',{})
    if not isinstance(slip,dict) or set(slip)-{'legs','quoted','quoteMeta','quoteNeedsCheck'} or not isinstance(s,dict) or set(s)-{'stake','returnGoal','boost','funding','bonusStakeReturned','minHit','materialPP','locked','mode','legCount'}:raise ValueError('Invalid advisor snapshot or preferences')
    legs=slip.get('legs')
    if not isinstance(legs,list) or not 1<=len(legs)<=8:raise ValueError('Choose one to eight selections before analyzing')
    for l in legs:
        if not isinstance(l,dict) or l.get('book') not in BOOKS or not re.fullmatch(r'\d{10}',str(l.get('gameId',''))) or not re.fullmatch(r'\d+',str(l.get('playerId',''))) or l.get('metric') not in METRICS or type(l.get('threshold')) is not int or not 1<=l['threshold']<=200:raise ValueError('Invalid original milestone contract')
    if len({l['book'] for l in legs})!=1:raise ValueError('Analyze one sportsbook at a time')
    if len({l['gameId'] for l in legs})!=1:raise ValueError('An SGP must contain selections from one game')
    if len({contract(l) for l in legs})!=len(legs):raise ValueError('Remove duplicate contracts before analyzing')
    for k,default,lo,hi in [('stake',25,.01,10000),('returnGoal',200,.01,1e7),('boost',0,0,10000),('minHit',70,0,100),('materialPP',1,0,100)]:
        v=s.get(k,default)
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError('Invalid '+k)
    if s.get('funding','cash') not in ('cash','bonus') or type(s.get('bonusStakeReturned',False)) is not bool or s.get('mode','analyze') not in ('analyze','unlocked','rebuild'):raise ValueError('Invalid advisor mode or funding terms')
    n=s.get('legCount',len(legs))
    if type(n) is not int or not 1<=n<=8:raise ValueError('Choose one to eight legs')
    if not isinstance(s.get('locked',[]),list) or len(s.get('locked',[]))>8 or any(not isinstance(k,str) or len(k)>256 for k in s.get('locked',[])):raise ValueError('Invalid locks')
    # Node validates the canonical lock identities and all funding math too.
    canonical(data)
    return copy.deepcopy(data)

class AdvisorService:
    def __init__(self,parlay,path,clock=utc,engine=run_engine,guard=lambda:None,cache_only=False):
        self.parlay=parlay;self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.clock=clock;self.engine=engine;self.guard=guard
        self.lock=threading.RLock();self.jobs={};self.active=None;self.cache_only=cache_only;self.wait_limit=45
        self.discovery=ParlayService(parlay.schedule,parlay.scanner,parlay.prior,parlay.node,optimizer=discovery_only,clock=clock,scan_timeout=parlay.scan_timeout,discovery_timeout=parlay.discovery_timeout,evidence_loader=parlay.evidence)
        with self.connect() as db:
            db.executescript('CREATE TABLE IF NOT EXISTS advisor_analyses(id TEXT PRIMARY KEY,created_at TEXT NOT NULL,snapshot_hash TEXT NOT NULL,payload TEXT NOT NULL);CREATE TABLE IF NOT EXISTS advisor_interactions(id TEXT PRIMARY KEY,analysis_id TEXT NOT NULL,created_at TEXT NOT NULL,action TEXT NOT NULL,proposal_id TEXT,payload TEXT NOT NULL);')
    def connect(self):
        db=sqlite3.connect(self.path,timeout=2);db.execute('PRAGMA busy_timeout=2000');return db
    def public(self,j):return copy.deepcopy({k:v for k,v in j.items() if k not in ('snapshot','cancel','created','discoveryId')})
    def get(self,id):
        with self.lock:
            if id not in self.jobs:raise KeyError('Advisor analysis expired; analyze again')
            job=self.jobs[id]
            if job['status']=='loading' and time.monotonic()-job['created']>self.wait_limit:
                job['cancel'].set();job.update(status='error',phase='timed-out',error='Advisor analysis exceeded its 45-second limit. The slip is unchanged.')
            value=self.public(self.jobs[id])
            r=value.get('result') or {}
            if not r.get('readOnly'):
                for key in ('proposals','smallerImprovements'):
                    if key in r:r[key]=[p for p in r[key] if not any(availability_blocked(self.parlay.context(l),self.clock()) for l in p['ticket']['legs'])]
            return value
    def submit(self,data):
        snapshot=validate_request(data)
        with self.lock:
            if self.active or self.parlay.active:raise BlockingIOError('Another interactive search is running; wait or cancel it first')
            for k in list(self.jobs):
                if time.monotonic()-self.jobs[k]['created']>900:del self.jobs[k]
            while len(self.jobs)>=8:del self.jobs[next(iter(self.jobs))]
            id=snapshot.get('requestId') or str(uuid.uuid4())
            if id in self.jobs:raise ValueError('Advisor request identity already used; analyze again')
            j={'id':id,'status':'loading','phase':'validating','snapshotHash':digest(snapshot),'snapshot':snapshot,'created':time.monotonic(),'cancel':threading.Event()}
            self.jobs[id]=j;self.active=id
            threading.Thread(target=self.run,args=(j,),daemon=True,name='betslip-advisor').start()
            return self.public(j)
    def update(self,j,**values):
        with self.lock:j.update(values)
    def cancel(self,id):
        with self.lock:
            j=self.jobs[id];j['cancel'].set()
            if j.get('discoveryId'):self.discovery.cancel(j['discoveryId'])
        self.feedback(id,None,'no-change')
        return {'cancelled':True}
    def prior_boards(self,day,book):
        values=self.parlay.prior(day,book)
        with self.parlay.lock:
            cached=copy.deepcopy(self.parlay.cache)
        for key,b in cached.items():
            if key[0]==day and key[1]==book:values.setdefault((key[2],key[3]),[]).append(b)
        return values
    def run(self,j):
        try:
            snap=j['snapshot'];legs=snap['slip']['legs'];gid=legs[0]['gameId'];book=legs[0]['book'];now=self.clock()
            schedule_fresh=True
            try:schedule=self.parlay.current_schedule()
            except RuntimeError:schedule={'games':[]};schedule_fresh=False
            game=next((g for g in schedule['games'] if g['id']==gid),None)
            # For a game absent from today's schedule, find an authoritative
            # archived board; never trust client timing or client probabilities.
            if not game:
                schedule_fresh=False
                day=instant(legs[0]['startsAt']).astimezone(ZoneInfo('America/Toronto')).date().isoformat()
                prior=self.prior_boards(day,book)
                saved=[b for (g,m),bs in prior.items() if g==gid for b in bs if b.get('game',{}).get('id')==gid]
                game=next((b['game'] for b in sorted(saved,key=lambda b:observation_time(b,now),reverse=True)),None)
                if not game:raise ValueError('No authoritative schedule or archived pregame evidence is available for this game')
            starts=instant(game['startsAt']);day=starts.astimezone(ZoneInfo('America/Toronto')).date().isoformat();read_only=not schedule_fresh or not eligible(game,now)
            kind=model_context(day,game)['seasonType'];season=model_context(day,game)['currentSeason'];boards=[];coverage=[]
            if not read_only and self.cache_only:
                reason=self.guard()
                if reason:raise BlockingIOError(reason)
                self.update(j,phase='reading cached player markets')
                prior=self.prior_boards(day,book)
                for metric in CORE:
                    choices=prior.get((gid,metric),[]);b=max(choices,key=lambda b:observation_time(b,now)) if choices else None
                    valid=advisor_board_verified(b,game,day,season,kind,book,metric,self.clock())
                    coverage.append({'gameId':gid,'metric':metric,'status':('ready' if b.get('rows') else 'empty') if valid else 'unavailable','pricesAt':b.get('pricesAt') if b else None})
                    if valid:boards.append(b)
            elif not read_only:
                reason=self.guard()
                if reason:raise BlockingIOError(reason)
                self.update(j,phase='discovering all four categories')
                # Join already-collected current boards first, including the
                # scheduler and the existing interactive service cache.
                self.discovery.prior=self.prior_boards
                dj=self.discovery.submit({'book':book,'gameId':gid,'legCount':1,'minHit':0,'minDecimal':1,'positiveEdge':False,'maxRuntimeMs':100})
                j['discoveryId']=dj['id']
                while dj['status']=='loading':
                    if time.monotonic()-j['created']>self.wait_limit:self.discovery.cancel(dj['id']);raise TimeoutError('Advisor market discovery exceeded its time limit')
                    if j['cancel'].wait(.2):self.discovery.cancel(dj['id']);raise RuntimeError('Cancelled')
                    dj=self.discovery.get(dj['id']);self.update(j,coverage=dj.get('coverage',[]),progress=dj.get('progress'))
                if dj['status']!='ready':
                    if not eligible(game,self.clock()):read_only=True
                    else:raise RuntimeError(dj.get('error','Market discovery unavailable'))
                else:
                    with self.discovery.lock:boards=copy.deepcopy(self.discovery.jobs[dj['id']].get('boards',[]))
                    coverage=dj.get('coverage',[])
            priors=self.prior_boards(day,book)
            if read_only:
                # Archived evidence must have actually been observed before tip.
                # A post-tip board with an old upstream price is not an archive.
                for metric in (*CORE,*{l['metric'] for l in legs if l['metric'] not in CORE}):
                    valid=[]
                    for b in priors.get((gid,metric),[]):
                        if b.get('book')!=book or b.get('metric')!=metric or b.get('game',{}).get('startsAt')!=game['startsAt'] or b.get('status')!='ready':continue
                        try:
                            if not 0<float(b.get('finishedAt'))<starts.timestamp() or instant(b['pricesAt'])>=starts:continue
                        except (ValueError,TypeError,KeyError):continue
                        valid.append(b)
                    b=max(valid,key=lambda b:observation_time(b,now)) if valid else None
                    if b:boards.append(b)
                    if metric in CORE:coverage.append({'gameId':gid,'metric':metric,'status':'archived' if b else 'unavailable','pricesAt':b.get('pricesAt') if b else None})
            else:
                # Additional original stats are assessed using their existing
                # loader. They never expand replacement discovery beyond CORE.
                for metric in {l['metric'] for l in legs if l['metric'] not in CORE}:
                    reason=self.guard()
                    if reason:raise BlockingIOError(reason)
                    choices=priors.get((gid,metric),[]);b=max(choices,key=lambda b:observation_time(b,self.clock())) if choices else None
                    if not advisor_board_verified(b,game,day,season,kind,book,metric,self.clock()):
                        if self.cache_only:b=None
                        else:b,_=self.parlay.scanner(game,metric,day,season,kind,book,{'marketWorkers':1,'marketTimeoutSeconds':30,'minimumLeadSeconds':0},j['cancel'].is_set)
                    if b:boards.append(b)
            rows=[]
            for b in boards:
                blocked=b.get('status')!='ready' or bool(b.get('warning'))
                for row in b.get('rows',[]):
                    if row.get('book')!=book or row.get('gameId')!=gid or row.get('metric')!=b.get('metric') or row.get('team') not in (game['away']['abbreviation'],game['home']['abbreviation']):continue
                    if read_only:
                        m=row.get('recommendation',{})
                        try:valid=instant(row.get('checkedAt') or row['updatedAt'])<starts and m.get('version')=='season-blend-v1' and m.get('asOfDate','9999')<=day
                        except (ValueError,TypeError,KeyError):valid=False
                        if not valid:continue
                    rows.append({**row,'startsAt':game['startsAt'],'gameStatus':1 if read_only else game['status'],'priceStale':bool(blocked or row.get('priceStale'))} if read_only else self.parlay.context({**row,'startsAt':game['startsAt'],'gameStatus':game['status'],'priceStale':bool(blocked or row.get('priceStale'))},game))
            # Recheck the authoritative slate after discovery, never convert a
            # now-started optimization into an actionable pregame recommendation.
            if not read_only:
                fresh=self.parlay.current_schedule();g=next((g for g in fresh['games'] if g['id']==gid),None)
                if not g or g['startsAt']!=game['startsAt'] or not eligible(g,self.clock()):raise ValueError('The game started or its schedule changed during analysis; analyze again for archived evidence')
                reason=self.guard()
                if reason:raise BlockingIOError(reason)
            if j['cancel'].is_set():raise RuntimeError('Cancelled')
            self.update(j,phase='evaluating original and substitutions')
            evidence=self.parlay.evidence(book,gid)
            result=self.engine({'slip':snap['slip'],'settings':snap['settings'],'candidates':rows,'coverage':coverage,'evidence':evidence,'readOnly':read_only,'now':self.clock().timestamp()*1000},self.parlay.node())
            result['compatibilityEvidenceHash']=digest(evidence)
            if not read_only:
                for key in ('proposals','smallerImprovements'):
                    result[key]=[p for p in result.get(key,[]) if not any(availability_blocked(self.parlay.context(l),self.clock()) for l in p['ticket']['legs'])]
            if not read_only:
                try:
                    post=self.parlay.current_schedule();post_game=next((g for g in post['games'] if g['id']==gid),None)
                    actionable=post_game and post_game['startsAt']==game['startsAt'] and eligible(post_game,self.clock()) and digest(self.parlay.evidence(book,gid))==digest(evidence)
                except RuntimeError:actionable=False
                if not actionable:result.update(readOnly=True,proposals=[],smallerImprovements=[],message='Pregame state changed during analysis. Read-only pregame snapshot; analyze again before considering changes.')
            if j['cancel'].is_set():raise RuntimeError('Cancelled')
            result['snapshotHash']=j['snapshotHash'];result['analysisId']=j['id']
            with self.connect() as db:db.execute('INSERT INTO advisor_analyses VALUES(?,?,?,?)',(j['id'],self.clock().isoformat(),j['snapshotHash'],canonical({'snapshot':snap,'result':result})))
            self.update(j,status='ready',phase='complete',result=result)
        except Exception as error:
            # Preserve the earlier timeout explanation when a worker exits late.
            if j.get('phase')!='timed-out':self.update(j,status='cancelled' if j['cancel'].is_set() else 'error',phase='complete',error=str(error)[:400])
        finally:
            with self.lock:
                if self.active==j['id']:self.active=None
    def feedback(self,id,proposal_id,action):
        if action not in ('accepted','rejected','no-change'):raise ValueError('Invalid advisor response')
        with self.lock:j=self.jobs.get(id)
        if not j:raise KeyError('Advisor analysis expired')
        result=j.get('result',{});proposals=[*result.get('proposals',[]),*result.get('smallerImprovements',[])];p=next((p for p in proposals if p['id']==proposal_id),None)
        if proposal_id and not p:raise ValueError('Unknown advisor proposal')
        if action=='accepted' and (not p or j.get('verifiedProposal')!=proposal_id or time.monotonic()-j.get('verifiedAt',0)>30):raise ValueError('Revalidate this proposal before recording acceptance')
        event={'originalIdentity':result.get('original',{}).get('identity'),'suggestedIdentity':proposal_id,'originalProbability':result.get('original',{}).get('probability'),'replacementProbability':p['ticket']['probability'] if p else None,'originalHypotheticalPayout':result.get('original',{}).get('hypotheticalReturn'),'replacementHypotheticalPayout':p['ticket']['hypotheticalReturn'] if p else None,'modelVersion':result.get('modelVersion'),'coverage':result.get('coverage',[]),'interpretation':'User preference feedback; not proof of outcome improvement and not training data.'}
        with self.connect() as db:db.execute('INSERT INTO advisor_interactions VALUES(?,?,?,?,?,?)',(str(uuid.uuid4()),id,self.clock().isoformat(),action,proposal_id,canonical(event)))
        return {'recorded':True}
    def verify(self,id,proposal_id,snapshot):
        current=validate_request(snapshot)
        with self.lock:j=self.jobs.get(id)
        if not j or j.get('status')!='ready' or digest(current)!=j['snapshotHash']:raise ValueError('The slip or preferences changed; analyze again before applying')
        r=j['result']
        if r['readOnly'] or (self.clock()-instant(r['analyzedAt'])).total_seconds()>180:raise ValueError('Analysis expired or is read-only; analyze again')
        proposal=next((p for p in [*r['proposals'],*r['smallerImprovements']] if p['id']==proposal_id),None)
        if not proposal:raise ValueError('Proposal does not belong to this analysis')
        legs=proposal['ticket']['legs'];gid=r['scope']['gameId'];book=r['scope']['book'];schedule=self.parlay.current_schedule();game=next((g for g in schedule['games'] if g['id']==gid),None)
        if any(availability_blocked(self.parlay.context(l),self.clock()) for l in legs):raise ValueError('A player is now confirmed Out; analyze again')
        if not game or not eligible(game,self.clock()) or any(l['startsAt']!=game['startsAt'] for l in legs):raise ValueError('The game started or changed; analyze again')
        if len(legs)!=r['settings']['legCount'] or any(l['gameId']!=gid or l['book']!=book for l in legs):raise ValueError('Invalid proposal scope')
        priors=self.prior_boards(schedule['date'],book)
        with self.discovery.lock:
            for k,b in self.discovery.cache.items():
                if k[0]==schedule['date'] and k[1]==book:priors.setdefault((k[2],k[3]),[]).append(copy.deepcopy(b))
        for leg in legs:
            if leg.get('priceStale') or leg.get('offerUnavailable') or not quote_is_fresh(leg.get('checkedAt') or leg.get('updatedAt'),self.clock()):raise ValueError('A price is stale or unavailable; analyze again')
            choices=priors.get((gid,leg['metric']),[])
            b=max(choices,key=lambda b:observation_time(b,self.clock())) if choices else None
            if not advisor_board_verified(b,game,schedule['date'],schedule['season'],model_context(schedule['date'],game)['seasonType'],book,leg['metric'],self.clock()):raise ValueError('Market availability cannot be verified; analyze again')
            newest=next((l for l in b.get('rows',[]) if contract(l)==contract(leg)),None)
            if not newest or any(newest.get(k)!=leg.get(k) for k in ('american','decimal','recommendation')) or bool(newest.get('offerUnavailable')) or bool(newest.get('priceStale')):raise ValueError('Market prices or probabilities changed; analyze again')
        from parlay_service import node_optimize
        evidence=self.parlay.evidence(book,gid)
        if digest(evidence)!=r['compatibilityEvidenceHash']:raise ValueError('Compatibility evidence changed; analyze again')
        assessment=node_optimize({'operation':'compatibility','legs':legs,'book':book,'evidence':evidence,'now':self.clock().timestamp()*1000,'maxRuntimeMs':1000},self.parlay.node())
        if assessment['blocked']:raise ValueError('Compatibility changed; analyze again')
        self.update(j,verifiedProposal=proposal_id,verifiedAt=time.monotonic())
        return {'verified':True,'legs':legs,'settings':r['settings'],'snapshotHash':j['snapshotHash'],'compatibility':assessment,'clearExactQuote':True}
