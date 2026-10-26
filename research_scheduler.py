"""Single-authority durable scheduler; browser-free, bounded, restart-safe."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta,datetime,timezone
from zoneinfo import ZoneInfo
import json,logging,threading,traceback,uuid
from betlog import instant
from matchups import tonight_date
from research_state import utc,ResearchState
from research_markets import eligible


def windows(schedule,cfg,now=None):
    now=now or utc();groups={}
    if schedule.get('date')!=tonight_date(now) or schedule.get('stale'):return []
    for game in schedule['games']:
        if not eligible(game,now,cfg['minimumLeadSeconds']):continue
        for minutes in cfg['windowsMinutes']:
            due=instant(game['startsAt'])-timedelta(minutes=minutes)
            state='planned' if due<=now<=due+timedelta(minutes=cfg['windowGraceMinutes']) else 'skipped' if now>due else 'future'
            key=(game['startsAt'],minutes,state)
            group=groups.setdefault(key,{'slate':schedule['date'],'anchorGames':[],'anchorStarts':{},'windowMinutes':minutes,'dueAt':due.isoformat(),'initialStatus':state,'trigger':'scheduled'})
            group['anchorGames'].append(game['id']);group['anchorStarts'][game['id']]=game['startsAt']
    return sorted(groups.values(),key=lambda r:(r['dueAt'],r['anchorGames']))


class ResearchScheduler:
    def __init__(self,state,pipeline,maintenance=None):
        self.state=state;self.pipeline=pipeline;self.owner=str(uuid.uuid4());self.stop_event=threading.Event();self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='research-run')
        self.active=None;self.active_id=None;self.thread=None;self.last_check=None;self.next_check=None;self.schedule=None
        self.maintenance=maintenance;self.maintenance_future=None
        self.health={'status':'stopped','error':None,'nextWindow':None,'lastScheduleSuccess':None,'startupChecks':None}
    def verify(self,values=None,enabled=None):
        from research_state import config
        old=self.state.settings();c=config({**old['config'],**(values or {})});checks=self.pipeline.checks(c)
        result=self.state.configure(c,enabled=enabled,verified=True);self.health['startupChecks']=checks;return result
    def manual(self):
        self.pipeline.checks(self.state.settings()['config']);schedule=self.pipeline.schedule_loader();cfg=self.state.settings()
        games=[g for g in schedule['games'] if eligible(g,lead=cfg['config']['minimumLeadSeconds'])]
        if schedule.get('stale') or schedule.get('date')!=tonight_date():raise ValueError('Fresh current Eastern Time schedule required')
        if not games:raise ValueError('No eligible pregame games available')
        request={'slate':schedule['date'],'anchorGames':[g['id'] for g in games],'anchorStarts':{g['id']:g['startsAt'] for g in games},'windowMinutes':None,'trigger':'manual'}
        return [self.state.enqueue({**request,'book':book},cfg,manual=True) for book in cfg['config']['books']]
    def tick(self,now=None):
        now=now or utc();cfg=self.state.settings();c=cfg['config']
        if not self.state.lease(self.owner,120,now):self.health['status']='standby';return
        self.state.recover(self.owner,now)
        if self.active and self.active.done():
            try:self.active.result()
            except Exception as error:self.health['error']=str(error)
            self.active=None;self.active_id=None
        if not self.next_check or now>=self.next_check:
            try:
                schedule=self.pipeline.schedule_loader()
                if schedule.get('date')!=tonight_date(now) or schedule.get('stale') or (now-instant(schedule['fetchedAt'])).total_seconds()>360:raise RuntimeError('Current NBA schedule is stale or unavailable')
                # Supplemental refresh is nonblocking and never changes the frozen collection pool.
                if getattr(self,'pregame_refresh',None):
                    try:self.pregame_refresh(schedule)
                    except Exception:pass
                self.schedule=schedule;self.last_check=now;self.health.update(lastScheduleSuccess=now.isoformat(),error=None)
                self.state.event('schedule_success',{'date':schedule['date'],'games':len(schedule['games']),'fetchedAt':schedule['fetchedAt']})
            except Exception as error:self.health['error']=str(error);self.state.event('schedule_error',{'error':str(error)})
            self.next_check=now+timedelta(seconds=c['scheduleSeconds'] if not self.health['error'] else min(c['scheduleSeconds'],60))
        if self.schedule and cfg['enabled'] and not self.health['error']:
            plans=windows(self.schedule,c,now);future=[p for p in plans if p['initialStatus']=='future']
            self.health['nextWindow']=min((p['dueAt'] for p in future),default=None)
            for request in plans:
                if request['initialStatus']=='future':continue
                for book in c['books']:self.state.enqueue({**request,'book':book},cfg,now=now)
        self.health['status']='degraded' if self.health['error'] else 'running' if cfg['enabled'] else 'disabled'
        if self.active:return
        if self.maintenance_future:
            if not self.maintenance_future.done():return
            try:self.maintenance_future.result()
            except Exception as error:self.state.event('monitoring_error',{'error':str(error)})
            self.maintenance_future=None
        with self.state.store.connect() as db:
            pending=[dict(r) for r in db.execute("SELECT id,config_id,attempts,request FROM research_runs WHERE status IN ('planned','retry') AND (next_retry IS NULL OR next_retry<=?) ORDER BY created_at,id",(now.isoformat(),))]
        for r in pending:
            request=json.loads(r['request'])
            if not cfg['enabled'] and request['trigger']!='manual':continue
            if r['config_id']!=cfg['version'] or r['attempts']>=c['maxAttempts']:
                with self.state.store.connect() as db:db.execute("UPDATE research_runs SET status='skipped',finished_at=?,result=? WHERE id=?",(now.isoformat(),json.dumps({'reason':'Configuration superseded or retry limit reached'}),r['id']))
                continue
            if request.get('dueAt') and now>instant(request['dueAt'])+timedelta(minutes=c['windowGraceMinutes']):
                with self.state.store.connect() as db:db.execute("UPDATE research_runs SET status='skipped',finished_at=?,result=? WHERE id=?",(now.isoformat(),json.dumps({'reason':'Research window expired; no historical reconstruction'}),r['id']))
                continue
            if self.state.claim(r['id'],self.owner,now):
                self.active_id=r['id'];self.active=self.pool.submit(self.execute,r['id'],cfg);break
        # Use the existing single worker only after collection work drains.
        # Leave three minutes before a scheduled collection window; no new
        # timer/process/thread and no change to research selection settings.
        pending_collection=any(cfg['enabled'] or json.loads(r['request']).get('trigger')=='manual' for r in pending)
        if self.maintenance and not self.active and not pending_collection and not self.health['error'] and self.maintenance.due():
            next_window=self.health.get('nextWindow') if cfg['enabled'] else None
            if not next_window or (instant(next_window)-now).total_seconds()>180:
                self.maintenance_future=self.pool.submit(self.maintenance.maintain)
    def execute(self,key,cfg):
        run=self.state.run(key)
        try:
            result=self.pipeline.execute(run,cfg,self.owner,self.stop_event.is_set);status=result['status']
            retry=status=='partial' and run['attempts']<cfg['config']['maxAttempts']
            when=(utc()+timedelta(seconds=cfg['config']['retryBaseSeconds']*2**(run['attempts']-1))).isoformat() if retry else None
            self.state.finish(key,self.owner,'retry' if retry else status,result,when)
        except Exception as error:
            result={'error':str(error),'archived':0,'warning':'No successful execution receipt; immutable forecast transactions, if any, remain in the archive.'}
            retry=run['attempts']<cfg['config']['maxAttempts'] and not self.stop_event.is_set()
            when=(utc()+timedelta(seconds=cfg['config']['retryBaseSeconds']*2**(run['attempts']-1))).isoformat() if retry else None
            try:self.state.finish(key,self.owner,'retry' if retry else 'failed',result,when)
            except RuntimeError:pass
            self.state.event('run_error',{'runId':key,'error':str(error)})
    def record_error(self,kind,error):
        self.health.update(status='degraded',error=str(error))
        try:self.state.event(kind,{'error':str(error)})
        except Exception as diagnostic_error:
            # Error reporting uses the same database. Its failure must not kill
            # the retry loop or turn a temporary lock into a permanent outage.
            locations=[f'{frame.name}:{frame.lineno}' for frame in traceback.extract_tb(error.__traceback__)[-5:]]
            logging.getLogger(__name__).warning('Scheduler %s diagnostic unavailable (%s); cause=%s at %s',kind,type(diagnostic_error).__name__,type(error).__name__,' > '.join(locations))
    def start(self):
        def loop():
            try:
                while not self.stop_event.is_set():
                    try:self.health['startupChecks']=self.pipeline.checks(self.state.settings()['config']);break
                    except Exception as error:
                        self.record_error('startup_error',error)
                        self.stop_event.wait(60)
                while not self.stop_event.is_set():
                    delay=30
                    try:
                        self.tick()
                        delay=self.state.settings()['config']['tickSeconds']
                    except Exception as error:self.record_error('scheduler_error',error)
                    self.stop_event.wait(delay)
            finally:
                try:self.state.release(self.owner)
                except Exception as error:self.record_error('release_error',error)
        self.thread=threading.Thread(target=loop,name='courtside-automated-research',daemon=True);self.thread.start()
    def stop(self):
        self.stop_event.set()
        if self.active:
            try:self.active.result(timeout=40)
            except Exception:pass
        if self.maintenance_future:
            try:self.maintenance_future.result(timeout=40)
            except Exception:pass
        if self.thread:self.thread.join(timeout=3)
        self.pool.shutdown(wait=False,cancel_futures=True);self.state.release(self.owner);self.health['status']='stopped'
    def report(self):
        cfg=self.state.settings();recent=self.state.history();scans={};
        with self.state.store.connect() as db:
            last_market=db.execute("SELECT max(checked_at) FROM research_scans WHERE status='ready'").fetchone()[0]
            attempts=[json.loads(r[0]) for r in db.execute("SELECT json_object('generated',json_extract(payload,'$.generated'),'duplicates',json_extract(payload,'$.duplicates'),'rejected',json_extract(payload,'$.rejected'),'limited',json_extract(payload,'$.limited')) FROM research_attempts")]
            last_done=db.execute("SELECT max(finished_at) FROM research_runs WHERE status='completed'").fetchone()[0]
            start=datetime.fromisoformat(tonight_date()).replace(tzinfo=ZoneInfo('America/Toronto'));end=start+timedelta(days=1)
            for r in db.execute("SELECT json_remove(payload,'$.board') FROM research_scans WHERE checked_at>=? AND checked_at<? ORDER BY checked_at",(start.astimezone(timezone.utc).isoformat(),end.astimezone(timezone.utc).isoformat())):
                v=json.loads(r[0]);scans[(v['gameId'],v['book'],v['metric'])]=v
            model_columns=','.join("COALESCE(sum(json_extract(payload,'$.models."+k+".status')='available'),0) AS model"+k for k in ('A','B','C','H'))
            countrow=db.execute("SELECT count(*) AS forecasts,COALESCE(sum(is_primary),0) AS 'primary',COALESCE(sum(state IN ('pending','awaiting_data','review_required')),0) AS pending,COALESCE(sum(state IN ('won','lost')),0) AS settled,COALESCE(sum(state='ungradable'),0) AS ungradable,"+model_columns+",COALESCE(sum(COALESCE(json_extract(payload,'$.models.B.support.status')='out_of_support',0)+COALESCE(json_extract(payload,'$.models.C.support.status')='out_of_support',0)),0) AS supportExclusions,COALESCE(sum(EXISTS(SELECT 1 FROM json_each(settlement,'$.legs') WHERE json_extract(value,'$.reason') IN ('missing_player_appearance','missing_final_statistics','missing_box_score'))),0) AS missingData,COALESCE(sum(EXISTS(SELECT 1 FROM json_each(settlement,'$.legs') WHERE json_extract(value,'$.reason')='did_not_appear')),0) AS dnp FROM forecasts WHERE json_extract(payload,'$.collection.origin')='automated'").fetchone()
            collection=dict(countrow);collection['models']={k:collection.pop('model'+k) for k in ('A','B','C','H')}
            events=[dict(r)|{'payload':json.loads(r['payload'])} for r in db.execute('SELECT * FROM research_events ORDER BY id DESC LIMIT 15')]
        status={**self.health,'status':self.health['status'] if self.thread and self.thread.is_alive() else 'stopped',
            'lastMarketSuccess':last_market,'lastCompletedRun':last_done,
            'activeJob':self.active_id if self.active and not self.active.done() else None,'config':cfg,'recent':recent,'scans':list(scans.values()),'events':events,
            'leaseOwned':self.state.owns(self.owner),'scope':'Research only; no sportsbook wagers or betslip changes.'}
        scheduled=self.schedule['games'] if self.schedule else []
        status['books']={b:{'scheduledGames':len(scheduled),'eligibleGames':sum(eligible(g) for g in scheduled),
            'markets':{m:sum(v['book']==b and v['metric']==m and v['status']=='ready' for v in scans.values()) for m in ('PTS','REB','AST','FG3M')},
            'missing':sum(v['book']==b and v['status']=='missing' for v in scans.values()),'failed':sum(v['book']==b and v['status']=='failed' for v in scans.values())} for b in cfg['config']['books']}
        status['collection']=collection
        status['generation']={'six':sum(g['tickets'] for r in attempts for g in (r.get('generated') or []) if g['legs']==6),
            'seven':sum(g['tickets'] for r in attempts for g in (r.get('generated') or []) if g['legs']==7),
            'optimizer':sum(g['selected']-g.get('sample',0) for r in attempts for g in (r.get('generated') or [])),
            'sample':sum(g['sample']+g['diversity'] for r in attempts for g in (r.get('generated') or [])),
            'duplicates':sum((r.get('duplicates') or 0) for r in attempts),'rejected':sum((r.get('rejected') or 0) for r in attempts),'limited':sum((r.get('limited') or 0) for r in attempts)}
        if status['status']=='running' and any(v['status']!='ready' for v in scans.values()):status['status']='degraded'
        return status
