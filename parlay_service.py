"""Private interactive discovery jobs with an optional isolated forward comparison."""
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from pathlib import Path
import copy,hashlib,json,math,re,subprocess,threading,time,uuid,shutil
from betlog import instant
from matchups import tonight_date
from points import BOOKS,quote_is_fresh
from recommendations import model_context
from pregame_intelligence import blocked as availability_blocked
from research_markets import eligible
from sgp_validation import validate_ticket,result_tickets

CORE=('PTS','REB','AST','FG3M')
ROOT=Path(__file__).resolve().parent
DEFAULTS={'book':'fanduel','strategy':'standard','funding':'cash','bonusStakeReturned':False,'gameMode':'same-game','gameId':'','stake':25,'returnGoal':200,'legCount':6,'minHit':70,'minDecimal':1.2,'boost':0,
 'positiveEdge':True,'metrics':list(CORE),'lockedLegs':[],'poolLimit':0,'maxRuntimeMs':10000,'completeness':'verified'}
def utc():return datetime.now(timezone.utc)
def observation_time(board,now):
    if board.get('status')=='loading':return now.timestamp()
    values=[board.get('finishedAt') or 0]
    try:values.append(instant(board.get('pricesAt')).timestamp())
    except (ValueError,TypeError):pass
    return max(values)

def validate(data):
    if not isinstance(data,dict) or set(data)-set(DEFAULTS):raise ValueError('Unknown optimization configuration field')
    c=copy.deepcopy(DEFAULTS)
    if data.get('strategy')=='moonshot':c.update(funding='bonus',stake=5,returnGoal=500,minHit=20,minDecimal=1.5,positiveEdge=False)
    c.update(data)
    if c['strategy'] not in ('standard','moonshot') or c['funding'] not in ('cash','bonus') or type(c['bonusStakeReturned']) is not bool:raise ValueError('Invalid strategy or funding terms')
    if c['funding']=='cash':c['bonusStakeReturned']=False
    if c['book'] not in BOOKS:raise ValueError('Choose FanDuel or bet365')
    if c['gameMode'] not in ('same-game','best-tonight'):raise ValueError('Production Parlay Lab supports Specific matchup or Best SGP Tonight only')
    if not isinstance(c['gameId'],str) or (c['gameId'] and not re.fullmatch(r'\d{10}',c['gameId'])):raise ValueError('Invalid selected matchup')
    if c['gameMode']=='same-game' and not c['gameId']:raise ValueError('Select a matchup from tonight’s schedule before generating a same-game parlay')
    if c['gameMode']=='best-tonight':c['gameId']=''
    for key,lo,hi in [('stake',.01,10000),('returnGoal',.01,1e7),('minHit',0,100),('minDecimal',1,100),('boost',0,10000)]:
        v=c[key]
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError('Invalid '+key)
    if c['funding']=='cash' and c['returnGoal']<=c['stake']:raise ValueError('Minimum total return must exceed stake')
    for key,lo,hi in [('legCount',1,8),('poolLimit',0,2000),('maxRuntimeMs',100,10000)]:
        if type(c[key]) is not int or not lo<=c[key]<=hi:raise ValueError('Invalid '+key)
    if type(c['positiveEdge']) is not bool or c['completeness'] not in ('verified','full'):raise ValueError('Invalid eligibility or coverage policy')
    if not isinstance(c['metrics'],list) or not c['metrics'] or len(c['metrics'])>4 or any(m not in CORE for m in c['metrics']) or len(set(c['metrics']))!=len(c['metrics']):raise ValueError('Choose supported statistical categories')
    c['metrics']=[m for m in CORE if m in c['metrics']]
    if not isinstance(c['lockedLegs'],list) or len(c['lockedLegs'])>c['legCount']:raise ValueError('Locked selections exceed exact leg count')
    locks=[]
    for leg in c['lockedLegs']:
        if not isinstance(leg,dict) or leg.get('book')!=c['book'] or not re.fullmatch(r'\d{10}',str(leg.get('gameId',''))) or not re.fullmatch(r'\d+',str(leg.get('playerId',''))) or leg.get('metric') not in c['metrics'] or type(leg.get('threshold')) is not int or not 0<leg['threshold']<=200:raise ValueError('Invalid locked contract identity')
        locks.append({k:leg[k] for k in ('book','gameId','playerId','metric','threshold')})
    c['lockedLegs']=locks
    if len({l['gameId'] for l in locks})>1:raise ValueError('Locked selections span multiple games. An SGP requires one matchup; explicitly unlock incompatible selections.')
    if len({(l['gameId'],l['playerId'],l['metric']) for l in locks})!=len(locks):raise ValueError('Locked selections contain duplicate or conflicting player/stat thresholds')
    if c['gameMode']=='same-game' and any(l['gameId']!=c['gameId'] for l in locks):raise ValueError('All locked selections must come from the selected matchup. Choose their matchup or explicitly unlock them.')
    return c

def board_verified(board,game,day,season,kind,book,metric,now=None):
    from player_identity import identity_cache_current
    if board and not identity_cache_current(board):return False
    now=now or utc()
    if not board or board.get('status')!='ready' or board.get('warning') or board.get('book')!=book or board.get('metric')!=metric or board.get('date')!=day or board.get('season')!=season or board.get('seasonType')!=kind or board.get('game',{}).get('startsAt')!=game.get('startsAt') or board.get('game',{}).get('id')!=game.get('id'):return False
    if not eligible(game,now):return False
    if book=='fanduel':
        from fanline_feed import enabled
        if enabled() and board.get('sourceProvider')!='fanlinewire':return False
    try:
        if not quote_is_fresh(board.get('pricesAt'),now):return False
    except (ValueError,TypeError):return False
    rows=board.get('rows',[])
    if not rows:return board.get('emptyConfirmed') is True
    # Identity/model failures are diagnosed by the pool; a loading/unavailable
    # estimate means discovery is incomplete and deserves a bounded retry.
    return all(not r.get('priceStale') and not r.get('offerUnavailable') and quote_is_fresh(r.get('checkedAt') or r.get('updatedAt'),now)
       and (not r.get('playerId') or r.get('recommendation',{}).get('status') in ('ready','empty')) for r in rows)

def node_optimize(payload,node):
    raw=json.dumps(payload,allow_nan=False)
    if len(raw.encode())>16*1024*1024:raise RuntimeError('Market snapshot exceeds the interactive memory limit')
    try:
        p=subprocess.run(([shutil.which('nice'),'-n','10'] if shutil.which('nice') else [])+[node,'--max-old-space-size=192',str(ROOT/'interactive_optimizer.mjs')],input=raw,capture_output=True,text=True,cwd=ROOT,timeout=payload['maxRuntimeMs']/1000+5)
    except subprocess.TimeoutExpired as error:raise RuntimeError('Optimizer process exceeded its hard execution limit; retry with a smaller explicit cap') from error
    if p.returncode:raise RuntimeError('Interactive optimization failed: '+p.stderr[:300])
    if len(p.stdout)>16*1024*1024:raise RuntimeError('Interactive result exceeds limit')
    return json.loads(p.stdout)

def shared_board_loader(roster_loader,log_loader):
    """Join existing UI board jobs and feed/history caches, with existing cooldowns."""
    def load(game,metric,day,season,kind,book,cfg,cancel):
        from points_feed import get_board
        deadline=time.monotonic()+cfg['marketTimeoutSeconds']
        board=get_board(game,day,season,kind,roster_loader,log_loader,refresh=not cfg.get('automatic',False),metric=metric,book=book)
        reused=board.get('status')=='ready'
        while board.get('status')=='loading':
            if cancel() or time.monotonic()>deadline:return board,{'error':'Market loading timed out or was cancelled'}
            time.sleep(.3)
            board=get_board(game,day,season,kind,roster_loader,log_loader,metric=metric,book=book)
        return board,{'error':board.get('error'),'reused':reused}
    return load

class ParlayService:
    def __init__(self,schedule_loader,scanner,prior_loader,node_path,optimizer=node_optimize,clock=utc,scan_timeout=90,discovery_timeout=180,on_ready=None,evidence_loader=None,scoped_prior_loader=None):
        self.context=lambda row,game=None:row;self.schedule=schedule_loader;self.scanner=scanner;self.prior=prior_loader;self.node=node_path;self.optimizer=optimizer;self.clock=clock;self.scan_timeout=scan_timeout
        self.lock=threading.RLock();self.jobs={};self.cache={};self.active=None;self.discovery_timeout=discovery_timeout;self.on_ready=on_ready;self.evidence=evidence_loader or (lambda book,game:[])
        self.scoped_prior=scoped_prior_loader
    def submit(self,data):
        c=validate(data);fingerprint=hashlib.sha256(json.dumps(c,sort_keys=True).encode()).hexdigest()
        with self.lock:
            if self.active:
                job=self.jobs[self.active]
                if job['fingerprint']==fingerprint:return self.public(job)
                raise BlockingIOError('Another interactive discovery/search is running. Wait for it or cancel it.')
            for key in list(self.jobs):
                if time.monotonic()-self.jobs[key]['created']>900:del self.jobs[key]
            while len(self.jobs)>=8:del self.jobs[next(iter(self.jobs))]
            id=str(uuid.uuid4());job={'id':id,'fingerprint':fingerprint,'created':time.monotonic(),'status':'loading','phase':'schedule','settings':c,'progress':{'completed':0,'total':0,'verified':0},'coverage':[],'result':None,'cancel':threading.Event()}
            self.jobs[id]=job;self.active=id
            threading.Thread(target=self.run,args=(job,),daemon=True,name='interactive-discovery').start()
            return self.public(job)
    def public(self,job):return copy.deepcopy({k:v for k,v in job.items() if k not in ('created','fingerprint','cancel','boards','schedule')})
    def get(self,id):
        with self.lock:
            if id not in self.jobs:raise KeyError('Interactive job expired; generate again')
            value=self.public(self.jobs[id])
            for entry in [value,*value.get('gameResults',[])]:
                r=entry.get('result') or {}
                if any(availability_blocked(self.context(l),self.clock()) for t in result_tickets(r) for l in t['legs']):
                    r.update(primary=None,alternatives=[],objectives={},status='availability-changed');r.get('search',{}).update(provenOptimal=False,provenOptimalWithinPool=False,certification='unknown')
            return value
    def cancel(self,id):
        with self.lock:
            if id not in self.jobs:raise KeyError('Interactive job expired')
            self.jobs[id]['cancel'].set();return {'cancelled':True}
    def update(self,job,**values):
        with self.lock:job.update(values)
    def current_schedule(self):
        deadline=time.monotonic()+30
        while True:
            s=self.schedule();now=self.clock()
            if s.get('date')!=tonight_date(now) or s.get('stale'):raise RuntimeError('A fresh current NBA slate is required. Retry schedule discovery.')
            try:fresh=-120<=(now-instant(s['fetchedAt'])).total_seconds()<=360
            except (KeyError,TypeError,ValueError):fresh=False
            if fresh:return s
            # fetch_tonight refreshes old slates in the background. Join it
            # instead of failing the first Generate while that refresh runs.
            if not s.get('refreshing') or time.monotonic()>=deadline:raise RuntimeError('NBA schedule freshness could not be verified; retry shortly')
            time.sleep(.5)
    def run(self,job):
        c=job['settings'];cancel=job['cancel'].is_set
        try:
            schedule=self.current_schedule();games=[g for g in schedule['games'] if eligible(g,self.clock())];day=schedule['date'];season=schedule['season']
            if c['gameMode']=='same-game':
                games=[g for g in games if g['id']==c['gameId']]
                if not games:
                    selected=next((g for g in schedule['games'] if g['id']==c['gameId']),None)
                    if selected and (selected.get('status') in (2,3) or instant(selected['startsAt'])<=self.clock()):
                        label=selected['away']['abbreviation']+' @ '+selected['home']['abbreviation']
                        tip=instant(selected['startsAt']).astimezone(ZoneInfo('America/Toronto')).strftime('%a, %b %-d at %-I:%M %p ET')
                        phase='final' if selected.get('status')==3 else 'in progress' if selected.get('status')==2 else 'past its scheduled tip-off'
                        raise RuntimeError(f'The selected matchup, {label}, is {phase} (scheduled {tip}). Pregame optimization is closed. Its estimates do not model current totals or remaining minutes. Browse props manually in Builder or select an upcoming game.')
                    raise RuntimeError('The selected matchup is not available for pregame optimization. Choose an upcoming game from tonight’s schedule.')
            if c['gameMode']=='best-tonight' and c['lockedLegs']:
                games=[g for g in games if g['id']==c['lockedLegs'][0]['gameId']]
                if not games:raise RuntimeError('The locked selections’ matchup is no longer eligible for pregame optimization')
            with self.lock:self.cache={key:value for key,value in self.cache.items() if key[0]==day}
            deadline=time.monotonic()+self.discovery_timeout
            scan_cancel=lambda:cancel() or time.monotonic()>=deadline
            kinds={g['id']:model_context(day,g)['seasonType'] for g in games}
            priors=self.prior(day,c['book']);boards={};coverage={};tasks=[(g,m) for g in games for m in CORE]
            self.update(job,phase='markets',slate=day,games=len(games),progress={'completed':0,'total':len(tasks),'verified':0})
            def collect(game,metric):
                cachekey=(day,c['book'],game['id'],metric,season,kinds[game['id']])
                with self.lock:choices=[copy.deepcopy(self.cache.get(cachekey))]
                choices+=list(priors.get((game['id'],metric),[]))
                # Prefer the newest snapshot before validation. A newer suspended
                # market cannot be overwritten by an older healthy cache entry.
                choices=[b for b in choices if b]
                def stamp(b):return observation_time(b,self.clock())
                cached=max(choices,key=stamp) if choices else None
                if board_verified(cached,game,day,season,kinds[game['id']],c['book'],metric,self.clock()):return cached,{'gameId':game['id'],'metric':metric,'status':'empty' if not cached['rows'] else 'ready','reused':True,'attempts':0,'rows':len(cached['rows']),'pricesAt':cached.get('pricesAt')}
                b=None;detail={};attempts=0
                for attempt in range(2):
                    if cancel():raise RuntimeError('Cancelled')
                    if scan_cancel():detail={'error':'Market discovery execution limit reached'};break
                    cfg={'marketWorkers':1,'marketTimeoutSeconds':self.scan_timeout,'minimumLeadSeconds':0}
                    # Existing shared feed caches, provider locks and NBA file
                    # locks remain authoritative. Each task requests one metric.
                    attempts+=1
                    try:b,detail=self.scanner(game,metric,day,season,kinds[game['id']],c['book'],cfg,scan_cancel)
                    except Exception as error:b=None;detail={'error':str(error)[:200]}
                    if board_verified(b,game,day,season,kinds[game['id']],c['book'],metric,self.clock()):break
                    if b and b.get('refreshErrorCode')=='OUT_OF_USAGE_CREDITS':break
                    if cancel() or not eligible(game,self.clock()):break
                if b:
                    with self.lock:self.cache[cachekey]=copy.deepcopy(b)
                verified=board_verified(b,game,day,season,kinds[game['id']],c['book'],metric,self.clock())
                return b,{'gameId':game['id'],'metric':metric,'status':('empty' if not b['rows'] else 'ready') if verified else 'unavailable','reused':bool(detail.get('reused')),'attempts':attempts,'error':detail.get('error') or (None if verified else (b or {}).get('refreshError') or (b or {}).get('warning') or detail.get('note') or 'Fresh complete coverage could not be verified'),'errorCode':(b or {}).get('refreshErrorCode'),'rows':len((b or {}).get('rows',[])),'pricesAt':(b or {}).get('pricesAt')}
            with ThreadPoolExecutor(max_workers=2,thread_name_prefix='interactive-market') as pool:
                pending={pool.submit(collect,g,m):(g,m) for g,m in tasks}
                for future in as_completed(pending):
                    g,m=pending[future]
                    try:b,d=future.result()
                    except Exception as error:b=None;d={'gameId':g['id'],'metric':m,'status':'unavailable','error':str(error)[:200]}
                    coverage[(g['id'],m)]=d
                    if b:boards[(g['id'],m)]=b
                    self.update(job,coverage=list(coverage.values()),progress={'completed':len(coverage),'total':len(tasks),'verified':sum(v['status'] in ('ready','empty') for v in coverage.values())})
            if cancel():raise RuntimeError('Cancelled')
            latest=self.current_schedule();valid={g['id']:g for g in latest['games'] if eligible(g,self.clock())}
            if latest['date']!=day:raise RuntimeError('The slate date changed; generate again')
            still=[(g,m) for g,m in tasks if g['id'] in valid and valid[g['id']]['startsAt']==g['startsAt']]
            # Recheck at generation; warm caches may have aged while other tasks loaded.
            for g,m in still:
                if not board_verified(boards.get((g['id'],m)),valid[g['id']],day,season,kinds[g['id']],c['book'],m,self.clock()):coverage[(g['id'],m)]['status']='unavailable'
            for g,m in tasks:
                if (g,m) not in still:coverage[(g['id'],m)]['status']='expired'
            # Discovery is shared and bounded, but optimization never sees a slate pool.
            # Missing/expired games keep the cross-game comparison uncertified.
            complete=bool(tasks) and all(v['status'] in ('ready','empty') for v in coverage.values())
            if c['gameMode']=='best-tonight' and not c['lockedLegs'] and set(valid)-{g['id'] for g in games}:complete=False
            accepted=[b for (gid,m),b in boards.items() if gid in valid and valid[gid]['startsAt']==b.get('game',{}).get('startsAt')]
            self.update(job,phase='optimizing',coverage=list(coverage.values()),coverageComplete=complete,eligibleMarkets=len(still),eligibleGames=len({g['id'] for g,m in still}),offeredContracts=sum(len(b.get('rows',[])) for b in accepted),gameResults=[])
            payload={k:c[k] for k in ('book','strategy','funding','bonusStakeReturned','stake','returnGoal','legCount','minHit','minDecimal','boost','positiveEdge','metrics','lockedLegs','poolLimit','maxRuntimeMs')}
            game_results=[]
            # At most one 192-MiB Node worker; slate-wide CPU allowance is <=30s.
            # Every game gets a fair share, up to the explicit per-game limit.
            allowance=min(c['maxRuntimeMs'],max(100,30000//max(1,len(games))))
            for g in games:
                if cancel():raise RuntimeError('Cancelled')
                gid=g['id'];rows=[];upstream_removed=0
                for b in accepted:
                    if b['game']['id']!=gid:continue
                    upstream_removed+=max(0,int(b.get('upstreamOfferedContracts',len(b.get('rows',[]))))-len(b.get('rows',[])))
                    blocked=bool(b.get('warning') or b.get('status')!='ready')
                    if c['book']=='fanduel':
                        from fanline_feed import enabled
                        blocked=blocked or (enabled() and b.get('sourceProvider')!='fanlinewire')
                    for row in b.get('rows',[]):
                        if row.get('gameId')==gid and row.get('metric')==b['metric'] and row.get('book')==c['book'] and row.get('team') in (g['away']['abbreviation'],g['home']['abbreviation']):
                            rows.append(self.context({**row,'startsAt':g['startsAt'],'gameStatus':valid.get(gid,{}).get('status',3),'priceStale':bool(blocked or row.get('priceStale'))},g))
                        else:upstream_removed+=1
                game_coverage=[coverage[(gid,m)] for m in CORE]
                game_complete=all(v['status'] in ('ready','empty') for v in game_coverage)
                compatibility_evidence=self.evidence(c['book'],gid)
                result=self.optimizer({**payload,'compatibilityEvidence':compatibility_evidence,'gameMode':'same-game','gameId':gid,'maxRuntimeMs':allowance,'candidates':rows,'upstreamRemovedContracts':upstream_removed,'coverageComplete':game_complete,'now':self.clock().timestamp()*1000},self.node())
                for ticket in result_tickets(result):validate_ticket(ticket,c,gid,rows)
                result['snapshotAt']=self.clock().isoformat()
                result['compatibilityObservationIds']=sorted(e['id'] for e in compatibility_evidence)
                if not game_complete and c['completeness']=='full':
                    result.update(primary=None,alternatives=[],objectives={},status='incomplete-coverage');result['search'].update(provenOptimal=False,certification='unknown')
                d=result['diagnostics'];d.update(requestedLegs=c['legCount'],maximumCompatibleLegs=result['search']['maxCompatibleGroups'],incompatibleThresholds=max(0,d['eligible']-d['compatibleGroups']),categories=game_coverage)
                entry={'gameId':gid,'gameLabel':g['away']['abbreviation']+' @ '+g['home']['abbreviation'],'coverageComplete':game_complete,'coverage':game_coverage,'result':result}
                game_results.append(entry)
                self.update(job,gameResults=copy.deepcopy(game_results),optimizedGames=len(game_results))
            # Use one empty selected-game result for an empty slate's diagnostics.
            if not game_results:
                compatibility_evidence=[]
                result=self.optimizer({**payload,'compatibilityEvidence':compatibility_evidence,'gameMode':'same-game','gameId':c['gameId'] or '0000000000','candidates':[],'coverageComplete':False,'now':self.clock().timestamp()*1000},self.node())
                result.update(status='no-games');result['search']['certification']='unknown'
            else:
                ranked=sorted(game_results,key=lambda v:(-(v['result'].get('primary') or {}).get('independentProbability',-1),(v['result'].get('primary') or {}).get('hypotheticalReturn',0),v['gameId']))
                result=copy.deepcopy(ranked[0]['result'])
                if c['gameMode']=='best-tonight':
                    s=result['search'];winner=result.get('primary')
                    all_proven=all(v['result']['search'].get('provenOptimalWithinPool') or (v['result']['search']['completion']=='exhausted' and not v['result'].get('primary')) for v in game_results)
                    upper=max(v['result']['search']['scoreUpperBound'] for v in game_results)
                    certified=bool(winner) and complete and all_proven and not any(v['result']['search']['truncatedPool'] for v in game_results)
                    s.update(gameMode='best-tonight',gamesConsidered=len(game_results),provenOptimal=certified,provenOptimalWithinPool=bool(winner) and all_proven,provenInfeasible=not winner and complete and all_proven and not any(v['result']['search']['truncatedPool'] for v in game_results),approximate=not(complete and all_proven and not any(v['result']['search']['truncatedPool'] for v in game_results)),truncatedPool=any(v['result']['search']['truncatedPool'] for v in game_results),scope='remaining-pregame-games' if complete else 'loaded-same-game-pools',scoreUpperBound=winner['independentProbability'] if all_proven and winner else upper,absoluteScoreGap=(0 if all_proven else max(0,upper-winner['independentProbability'])) if winner else None,certification='proven-optimal' if certified else 'optimal-within-loaded-pool' if winner and all_proven else 'approximate' if winner else 'infeasible' if complete and all_proven and not any(v['result']['search']['truncatedPool'] for v in game_results) else 'unknown',durationMs=sum(v['result']['search']['durationMs'] for v in game_results))
                    result['gameMode']='best-tonight'
                    if not complete:result['warnings'].append('Some game markets are unavailable; the best tonight comparison is limited to loaded SGP pools.')
            def expire():
                for entry in [*game_results,{'result':result}]:
                    r=entry['result']
                    if any(availability_blocked(self.context(l),self.clock()) for t in result_tickets(r) for l in t['legs']):
                        r.update(primary=None,alternatives=[],objectives={},status='availability-changed');r['search'].update(provenOptimal=False,provenOptimalWithinPool=False,provenInfeasible=False,certification='unknown')

                try:post=self.current_schedule()
                except RuntimeError:post={'date':None,'games':[]}
                post_games={g['id']:g for g in post['games'] if eligible(g,self.clock())}
                for entry in game_results:
                    r=entry['result']
                    if sorted(e['id'] for e in self.evidence(c['book'],entry['gameId']))!=r.get('compatibilityObservationIds',[]):
                        r.update(primary=None,alternatives=[],objectives={},status='compatibility-changed');r['search'].update(provenOptimal=False,provenOptimalWithinPool=False,provenInfeasible=False,certification='unknown')
                    legs=[l for t in result_tickets(r) for l in t['legs']]
                    if post['date']!=day or entry['gameId'] not in post_games or any(l['startsAt']!=post_games[l['gameId']]['startsAt'] or not quote_is_fresh(l.get('checkedAt') or l.get('updatedAt'),self.clock()) for l in legs):
                        r.update(primary=None,alternatives=[],objectives={},status='market-changed');r['search'].update(provenOptimal=False,provenOptimalWithinPool=False,provenInfeasible=False,certification='unknown')
                if c['gameMode']=='best-tonight' and (any(e['result']['status'] in ('market-changed','compatibility-changed') for e in game_results) or (not c['lockedLegs'] and set(post_games)-{g['id'] for g in games})):
                    result['search'].update(provenOptimal=False,provenInfeasible=False,approximate=True,certification='approximate' if result.get('primary') else 'unknown')
                if any(e['gameId']==result.get('gameId') and e['result']['status']=='compatibility-changed' for e in game_results):
                    result.update(primary=None,alternatives=[],objectives={},status='compatibility-changed');result['search'].update(provenOptimal=False,provenOptimalWithinPool=False,certification='unknown')
                legs=[l for t in result_tickets(result) for l in t['legs']]
                if post['date']!=day or any(l['gameId'] not in post_games or l['startsAt']!=post_games[l['gameId']]['startsAt'] or not quote_is_fresh(l.get('checkedAt') or l.get('updatedAt'),self.clock()) for l in legs):
                    result.update(primary=None,alternatives=[],objectives={},status='market-changed');result['search'].update(provenOptimal=False,provenOptimalWithinPool=False,certification='unknown')
            expire()
            if cancel():raise RuntimeError('Cancelled')
            if self.on_ready:
                try:self.update(job,shadow=self.on_ready({**job,'result':result,'boards':accepted,'schedule':latest}))
                except Exception as error:self.update(job,shadow={'status':'unavailable','error':str(error)[:200]})
            if cancel():raise RuntimeError('Cancelled')
            expire()
            self.update(job,status='ready',phase='complete',result=result,gameResults=game_results,boards=accepted,schedule=latest,finishedAt=self.clock().isoformat())
        except Exception as error:self.update(job,status='cancelled' if cancel() else 'error',phase='complete',error=str(error)[:300])
        finally:
            with self.lock:
                if self.active==job['id']:self.active=None
    def generated(self,id,ticket_id):
        with self.lock:job=self.jobs.get(id)
        if not job or job['status']!='ready':raise ValueError('Generate a completed ticket first')
        tickets=result_tickets(job['result'])
        for entry in job.get('gameResults',[]):tickets+=result_tickets(entry['result'])
        ticket=next((t for t in tickets if t['id']==ticket_id),None)
        if not ticket:raise ValueError('This ticket is not part of the generated result')
        if any(availability_blocked(self.context(l),self.clock()) for l in ticket['legs']):raise ValueError('A player is now confirmed Out; generate again')
        validate_ticket(ticket,job['settings'],job['settings']['gameId'] if job['settings']['gameMode']=='same-game' else ticket['legs'][0]['gameId'])
        return copy.deepcopy(ticket),copy.deepcopy(job['settings'])
    def verify(self,id,ticket_id):
        with self.lock:job=self.jobs.get(id)
        if not job or job['status']!='ready':raise ValueError('Generate a completed ticket first')
        result=job['result'];tickets=result_tickets(result)
        for entry in job.get('gameResults',[]):tickets+=result_tickets(entry['result'])
        ticket=next((t for t in tickets if t['id']==ticket_id),None)
        if not ticket:raise ValueError('This ticket is not part of the generated result')
        game_id=job['settings']['gameId'] if job['settings']['gameMode']=='same-game' else ticket['legs'][0]['gameId']
        if any(availability_blocked(self.context(l),self.clock()) for l in ticket['legs']):raise ValueError('A player is now confirmed Out; generate again')
        validate_ticket(ticket,job['settings'],game_id)
        s=self.current_schedule();games={g['id']:g for g in s['games'] if eligible(g,self.clock())}
        priors=self.prior(s['date'],job['settings']['book'])
        for leg in ticket['legs']:
            g=games.get(leg['gameId'])
            if not g or g['startsAt']!=leg['startsAt'] or not quote_is_fresh(leg.get('checkedAt') or leg.get('updatedAt'),self.clock()):raise ValueError('A game started, its schedule changed or the ticket price aged. Generate again before copying.')
            for b in priors.get((leg['gameId'],leg['metric']),[]):
                if observation_time(b,self.clock())>instant(leg.get('checkedAt') or leg['updatedAt']).timestamp():
                    r=next((r for r in b.get('rows',[]) if r.get('id')==leg['id']),None)
                    if not r or r.get('american')!=leg.get('american') or r.get('decimal')!=leg.get('decimal') or r.get('offerUnavailable') or r.get('priceStale') or not r.get('recommendation',{}).get('eligible') or r.get('recommendation',{}).get('estimatedHit')!=leg['recommendation']['estimatedHit']:raise ValueError('A newer market snapshot changed this ticket. Generate again before copying.')
        assessment=node_optimize({'operation':'compatibility','legs':ticket['legs'],'book':job['settings']['book'],'evidence':self.evidence(job['settings']['book'],game_id),'now':self.clock().timestamp()*1000,'maxRuntimeMs':1000},self.node())
        if assessment['blocked']:raise ValueError('This ticket now has a logical redundancy or a current reported sportsbook restriction. Generate again.')
        return {'compatibility':assessment,'legs':ticket['legs'],'settings':{**job['settings'],'gameMode':'same-game','gameId':game_id},'optimizerVersion':result['optimizerVersion']}
