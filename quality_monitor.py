"""Server-lifetime metadata monitor. No feeds, inference, repair or new scheduler."""
from pathlib import Path
from datetime import datetime, timezone
import copy, hashlib, json, os, sqlite3, threading, time
from data_quality import VERSION, EVENTS, aggregate, board_quality, epoch, now

EXPECTED_TABLES={
    'bets.sqlite3':{'bets','bet_events'},
    'forecasts.sqlite3':{'forecasts','mh_meta'},
    'shadow_forecasts.sqlite3':{'forecasts','contexts','research_runs','research_scans'},
    'exact_shadow.sqlite3':{'forecasts'},
    'market_coverage.sqlite3':{'snapshots','latest','anomalies'},
    'automatic_parlay.sqlite3':{'runs'},
    'sgp_compatibility.sqlite3':{'observations'},
}

def check(id,stage,status,message,**details):return dict(id=id,stage=stage,status=status,message=message,**details)
def load(path,limit=2_000_000):
    path=Path(path)
    if path.stat().st_size>limit:raise ValueError('Metadata exceeds limit')
    return json.loads(path.read_text())

def database_probe(path,budget=.12):
    """Bounded read-only check. Busy/interrupted is unknown, never corruption."""
    started=time.monotonic();path=Path(path)
    if budget<=0:return check(path.name,'storage.database','unknown','No integrity-check time budget available; retry deferred.')
    if not path.is_file():return check(path.name,'storage.database','unavailable','Database file is missing.',confirmed=True)
    db=None
    try:
        db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.1)
        db.execute('PRAGMA query_only=ON');db.set_progress_handler(lambda:int(time.monotonic()-started>budget),1000)
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not tables or not EXPECTED_TABLES.get(path.name,set())<=tables:
            return check(path.name,'storage.database','unavailable','Required application schema is missing or empty; no repair attempted.',confirmed=True,checkedAt=now())
        answer=db.execute('PRAGMA quick_check(1)').fetchall()
        if answer!=[('ok',)]:return check(path.name,'storage.database','unavailable','SQLite reported an integrity error; no repair attempted.',confirmed=True)
        return check(path.name,'storage.database','healthy','Bounded SQLite quick_check passed.',checkedAt=now(),scope='Active file/WAL quick_check; backup integrity is checked separately.')
    except sqlite3.Error as e:
        corrupt=getattr(e,'sqlite_errorcode',None) in (sqlite3.SQLITE_CORRUPT,sqlite3.SQLITE_NOTADB)
        return check(path.name,'storage.database','unavailable' if corrupt else 'unknown','Database corrupt/unreadable; no repair attempted.' if corrupt else 'Database check busy, timed out or unavailable; retry deferred.',confirmed=corrupt,exceptionType=type(e).__name__,checkedAt=now())
    finally:
        if db:db.close()

def backup_checks(root,backup_root,offhost_path,at=None):
    at=time.time() if at is None else at;root=Path(root);checks=[]
    try:
        folders=sorted(p for p in Path(backup_root).glob('daily-*') if p.is_dir() and (p/'COMPLETE').is_file())
        if not folders:raise FileNotFoundError()
        latest=folders[-1];manifest=load(latest/'manifest.json');created=epoch(manifest.get('createdAt'));required={p.name for p in (root/'data').glob('*.sqlite3')}
        dbs=manifest.get('databases',{});valid=bool(required) and required<=set(dbs) and all(dbs[n].get('integrity')=='ok' and (latest/n).is_file() for n in required)
        fresh=created is not None and -120<=at-created<=30*3600
        checks.append(check('local-backup','storage.backup','healthy' if valid and fresh else 'degraded','Completed integrity-verified backup is current.' if valid and fresh else 'Backup is stale, incomplete or has missing databases.',generation=latest.name,sourceAt=manifest.get('createdAt'),scope='Stored completed-backup receipt; no repeated disk scan.'))
    except (OSError,ValueError,KeyError,TypeError):
        latest=None;checks.append(check('local-backup','storage.backup','unavailable','No readable completed backup receipt is available.'))
    try:
        off=load(offhost_path);created=epoch(off.get('backupCreatedAt'));verified=epoch(off.get('verifiedAt'));generation=str(off.get('generation',''));folder=Path(backup_root)/generation
        valid=off.get('destination')=='Black-Box' and generation.startswith('daily-') and Path(generation).name==generation and (folder/'COMPLETE').is_file() and created is not None and verified is not None and created<=verified<=at+120
        fresh=valid and -120<=at-created<=30*3600
        matches=bool(latest and latest.name==generation)
        checks.append(check('offhost-backup','storage.offhost','healthy' if fresh and matches else 'degraded' if valid else 'unknown','Latest backup verified on Black-Box.' if fresh and matches else 'Off-host receipt is stale, unverified or behind the latest completed backup.',generation=generation,sourceAt=off.get('backupCreatedAt'),verifiedAt=off.get('verifiedAt'),scope='Last verified physical off-host copy acknowledgement; current Mac reachability is not asserted.'))
    except (OSError,ValueError,KeyError,TypeError):checks.append(check('offhost-backup','storage.offhost','unknown','Off-host verification receipt is missing or unreadable.'))
    return checks

def runtime_checks(operations,settlers,at=None):
    at=time.time() if at is None else at;checks=[]
    try:o=operations()
    except Exception:o={}
    if not o:checks.append(check('scheduler','research.scheduler','unknown','Scheduler state is unavailable.'))
    else:
        success=epoch(o.get('lastScheduleSuccess'));state='unavailable' if not o.get('threadAlive',True) or o.get('status')=='stopped' else 'degraded' if o.get('error') or not o.get('leaseOwned') else 'unknown' if success is None else 'incomplete' if at-success>600 else 'healthy'
        checks.append(check('scheduler','research.scheduler',state,'Collector owns its lease and has recent schedule checks.' if state=='healthy' else 'Collector lease, schedule freshness or execution needs attention.',nextWindow=o.get('nextWindow'),lastSuccess=o.get('lastScheduleSuccess'),activeJob=o.get('activeJob')))
    for name,callback in settlers:
        try:
            s=callback();last=epoch(s.get('lastFinishedAt'));bad=s.get('error') or s.get('unavailableGames');state='degraded' if bad else 'unknown' if last is None else 'degraded' if at-last>900 else 'healthy'
            checks.append(check('settlement-'+name,'settlement.worker',state,'Settlement worker has a recent completed check.' if state=='healthy' else 'Settlement checks are delayed, failing or not yet observed.',lastFinishedAt=s.get('lastFinishedAt'),running=s.get('running'),unavailableGames=s.get('unavailableGames')))
        except Exception:checks.append(check('settlement-'+name,'settlement.worker','unavailable','Settlement status could not be read.'))
    return checks

class QualityMonitor:
    def __init__(self,root,boards=lambda:[],schedule=lambda:None,operations=lambda:{},settlers=(),backup_root=None,offhost_path=None):
        self.root=Path(root);self.boards=boards;self.schedule=schedule;self.operations=operations;self.settlers=settlers
        self.backups=Path(backup_root or Path.home()/'backups/courtside');self.offhost=Path(offhost_path or Path.home()/'.local/state/courtside-ops/offhost.json')
        self.lock=threading.Lock();self.stop_event=threading.Event();self.thread=None;self.db_checks={};self.next_db=0;self.next_metadata=0;self.metadata=[];self.persisted=None;self.last_write=0
        self.cached=dict(version=VERSION,status='unknown',generatedAt=None,message='Data quality has not been checked yet.',checks=[],events=[])
    def report(self):
        with self.lock:value=copy.deepcopy(self.cached)
        stamp=epoch(value.get('generatedAt'))
        if stamp is None or not -120<=time.time()-stamp<=180:value.update(status='unknown',message='Data-quality monitor has not produced a recent check.',stale=True)
        return value
    def archival_checks(self,at):
        result=[];path=self.root/'data/shadow_forecasts.sqlite3'
        try:
            with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.1) as db:
                db.set_progress_handler(lambda:int(time.monotonic()-start>.15),1000);start=time.monotonic()
                rows=db.execute("SELECT status,finished_at,result FROM research_runs ORDER BY created_at DESC LIMIT 8").fetchall()
                scans=db.execute("SELECT checked_at,status FROM research_scans ORDER BY checked_at DESC LIMIT 32").fetchall()
            recent=[(status,json.loads(raw or '{}')) for status,finished,raw in rows if epoch(finished) is not None and 0<=at-epoch(finished)<86400]
            failed=any(s=='failed' or r.get('error') for s,r in recent);partial=any(s in ('partial','retry') or r.get('scanComplete') is False for s,r in recent)
            result.append(check('research-archive','research.archive','degraded' if failed else 'incomplete' if partial else 'healthy' if recent else 'unknown','Recent research runs include a failed archival/execution receipt.' if failed else 'Recent research scans are incomplete; bounded scheduler retries remain in control.' if partial else 'Latest research receipts are readable.' if recent else 'No recent completed research receipt; this is not assumed healthy.',recentRuns=len(recent),recentScans=len(scans)))
        except (sqlite3.Error,ValueError,OSError):result.append(check('research-archive','research.archive','unavailable','Research archive metadata cannot be read; collection status is not certified.'))
        # Actual wager delays, not hypothetical research payouts. Read only dates/status.
        path=self.root/'data/bets.sqlite3'
        try:
            with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.1) as db:
                start=time.monotonic();db.set_progress_handler(lambda:int(time.monotonic()-start>.15),1000)
                rows=db.execute('SELECT payload,settlement FROM bets WHERE archived=0 ORDER BY created_at DESC LIMIT 512').fetchall()
            delayed=0
            for raw,settled in rows:
                ticket=json.loads(raw);sett=json.loads(settled);tips=[epoch(l.get('startsAt')) for l in ticket.get('legs',[])];tips=[v for v in tips if v is not None]
                if tips and at-max(tips)>6*3600 and sett.get('status') in ('pending','review','awaiting_data'):delayed+=1
            result.append(check('settlement-backlog','settlement.backlog','degraded' if delayed else 'healthy','Recorded wagers are still pending over six hours after their latest scheduled tip; postponement/data delays are possible.' if delayed else 'No delayed unresolved wager in the bounded recent journal cohort.',delayedTickets=delayed,scope='Latest 512 nonarchived wagers; not a guarantee every older wager was scanned.'))
        except (OSError,ValueError,sqlite3.Error):result.append(check('settlement-backlog','settlement.backlog','unknown','Wager settlement backlog could not be checked.'))
        path=self.root/'data/market_coverage.sqlite3'
        try:
            with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.1) as db:
                start=time.monotonic();db.set_progress_handler(lambda:int(time.monotonic()-start>.15),1000)
                profiles=db.execute('SELECT s.id,s.profile FROM latest l JOIN snapshots s ON s.id=l.snapshot_id WHERE s.source_epoch>=? LIMIT 128',(at-86400,)).fetchall()
                anomalies={sid:json.loads(raw) for sid,raw in db.execute('SELECT current_id,payload FROM anomalies WHERE at>=? ORDER BY at LIMIT 128',(at-900,))}
            for snapshot_id,raw in profiles:
                p=json.loads(raw);g=p.get('game') or {};tip=epoch(g.get('startsAt'));source=epoch(p.get('sourceAt'));live=g.get('status')==2 or tip is not None and tip<=at
                if g.get('status')==3 or tip is not None and at-tip>6*3600:continue
                stale=source is None or not -120<=at-source<=(120 if live else 900)
                counts=p.get('counts',{});anomaly=anomalies.get(snapshot_id);state='degraded' if anomaly and not stale else 'incomplete' if stale or p.get('status') in ('partial','unavailable') or counts.get('unmatchedPlayers',0)>0 else 'healthy' if p.get('providerCompletenessVerified') else 'unknown'
                result.append(check(':'.join(str(p.get(k)) for k in ('book','gameId','metric')),'market.coverage',state,'Player count/coverage changed; withdrawal or a provider change is possible, not a confirmed software defect.' if anomaly and not stale else 'Saved coverage is stale or incomplete; a disappearance may be a legitimate sportsbook change.' if state=='incomplete' else 'Saved coverage observation; provider completeness is not inferred from a successful response.',book=p.get('book'),gameId=p.get('gameId'),metric=p.get('metric'),sourceAt=p.get('sourceAt'),sourceHash=p.get('sourceHash'),counts=counts,anomaly=anomaly))
        except (OSError,ValueError,sqlite3.Error):result.append(check('coverage-archive','market.coverage-archive','unknown','Coverage archive metadata is unavailable.'))
        return result
    def tick(self):
        at=time.time();checks=runtime_checks(self.operations,self.settlers,at);boards=self.boards();schedule=self.schedule()
        expected=[]
        if schedule and isinstance(schedule.get('games'),list):
            expected=[g for g in schedule['games'] if g.get('status')==1 and (epoch(g.get('startsAt')) or 0)>at]
            stamp=epoch(schedule.get('fetchedAt'));checks.append(check('nba-schedule','nba.schedule','healthy' if stamp and -120<=at-stamp<=600 and not schedule.get('stale') else 'incomplete','NBA schedule observation is current.' if stamp and -120<=at-stamp<=600 and not schedule.get('stale') else 'NBA schedule is stale or unverified.',sourceAt=schedule.get('fetchedAt')))
        else:checks.append(check('nba-schedule','nba.schedule','unknown','No schedule observation available.'))
        latest={}
        for b in boards:
            game=b.get('game',{});tip=epoch(game.get('startsAt'))
            if game.get('status')==3 or tip is not None and at-tip>6*3600:continue
            key=(b.get('book'),game.get('id'),b.get('metric'));stamp=epoch(b.get('pricesAt')) or b.get('finishedAt') or 0
            if key not in latest or stamp>=latest[key][0]:latest[key]=(stamp,b)
        for (book,gid,metric),(_,b) in latest.items():
            q=board_quality(b,at)['dataQuality'];checks.append(check(':'.join(str(x) for x in (book,gid,metric)),'market.board',q['status'], 'Market inputs validated.' if q['status']=='healthy' else 'Market inputs require attention; expand for stage-specific details.',book=book,gameId=gid,metric=metric,issues=q['issues'],sourceAt=b.get('pricesAt'),sourceHash=(b.get('coverage') or {}).get('sourceHash')))
        missing=sum((book,g['id'],m) not in latest for book in ('fanduel','bet365') for g in expected for m in ('PTS','REB','AST','FG3M'))
        if missing:checks.append(check('market-unobserved','market.coverage','unknown','Some upcoming game/book categories have no in-memory observation; monitoring does not spend provider quota to certify them.',unobservedCategories=missing))
        if not latest and not missing:checks.append(check('market-observations','market.coverage','unknown','No current market observation; awaiting normal collection.'))
        busy=any(c.get('activeJob') or c.get('running') for c in checks)
        if at>=self.next_metadata:
            self.metadata=self.archival_checks(at)+backup_checks(self.root,self.backups,self.offhost,at);self.next_metadata=at+300
        # A current in-memory board supersedes its saved coverage summary.
        current_ids={c['id'] for c in checks};checks += [c for c in self.metadata if c['id'] not in current_ids]
        if at>=self.next_db and not busy:
            # One active DB per minute, at most .12s; revisit each no more than 6h.
            names=sorted((self.root/'data').glob('*.sqlite3'));due=[p for p in names if p.name not in self.db_checks or at-self.db_checks[p.name][0]>=21600]
            if due:
                p=due[0];self.db_checks[p.name]=(at,database_probe(p))
            self.next_db=at+60
        checks += [v for _,v in self.db_checks.values()]
        names={p.name for p in (self.root/'data').glob('*.sqlite3')};unprobed=names-set(self.db_checks)
        if unprobed:checks.append(check('database-awaiting-check','storage.database','unknown','Active database checks are pending; one file is checked per idle minute.',databases=sorted(unprobed)))
        if not names:checks.append(check('database-missing','storage.database','unknown','No active database inventory available.'))
        for c in checks:EVENTS.record(c['id'],c['stage'],c['status'],[i['code'] for i in c.get('issues',[])],sourceHash=c.get('sourceHash'),sourceAt=c.get('sourceAt'))
        value=dict(version=VERSION,status=aggregate(c['status'] for c in checks),generatedAt=now(),message='Automatic checks are running; valid offers stay visible and confirmed invalid inputs are gated.',checks=checks,events=EVENTS.recent(),cadenceSeconds=60,readOnlyDiagnostics=True,probabilitiesChanged=False,repairsPerformed=False)
        signature=hashlib.sha256(json.dumps([(c['id'],c['status'],[i['code'] for i in c.get('issues',[])]) for c in checks],sort_keys=True).encode()).hexdigest()
        if at-self.last_write>=300 or signature!=self.persisted and at-self.last_write>=30:
            try:
                path=self.root/'.cache/data-quality/status.json';path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_suffix('.tmp');temp.write_text(json.dumps(value));temp.replace(path);self.persisted=signature;self.last_write=at
            except OSError:
                value['checks'].append(check('monitor-persistence','storage.monitor','unavailable','Health snapshot cannot be persisted; journal diagnostics remain available.'));value['status']='unavailable'
        with self.lock:self.cached=value
        return value
    def start(self):
        if self.thread and self.thread.is_alive():return
        def loop():
            while not self.stop_event.is_set():
                try:self.tick()
                except Exception as e:
                    EVENTS.record('monitor','monitor.tick','unavailable',['monitor-failed'],exceptionType=type(e).__name__)
                    with self.lock:self.cached.update(status='unavailable',generatedAt=now(),message='Data-quality check failed; unknown inputs are not certified healthy.',events=EVENTS.recent())
                self.stop_event.wait(60)
        self.thread=threading.Thread(target=loop,name='courtside-data-quality',daemon=True);self.thread.start()
    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=2)
