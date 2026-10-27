"""Automation tests never use provider networks or the real research archive."""
from contextlib import contextmanager,ExitStack
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import json,threading,time,unittest
from unittest.mock import patch

from test_shadow import NOW as BASE_NOW,START,history,final
NOW=BASE_NOW+timedelta(hours=1)
from points import BOOKS
from recommendations import assess_leg
from shadow_service import ShadowService
from shadow_forecasts import ShadowStore
from shadow_pilot_evaluation import summary,prospective
from shadow_settlement import ShadowSettler
from research_state import ResearchState,config,DEFAULTS
from research_scheduler import ResearchScheduler,windows
from research_markets import MarketScanner,eligible
from research_pipeline import ResearchPipeline,node_research


def schedule():return {'date':'2026-10-22','season':'2026-27','fetchedAt':NOW.isoformat(),'games':[{'id':'0022600007','status':1,'startsAt':START,'statusText':'Scheduled','away':{'abbreviation':'AAA','id':'1'},'home':{'abbreviation':'BBB','id':'2'}}]}

def histories():
    c,p=history()
    for i,g in enumerate(p['games']):g.update(PTS=25 if i%6 else 15,REB=8 if i%4 else 1,AST=6 if i%4 else 1,FG3M=3 if i%4 else 0)
    return c,p


@contextmanager
def fixture_pipeline(folder,**overrides):
    store=ShadowStore(Path(folder)/'shadow.sqlite3');state=ResearchState(store)
    cfg=state.configure({'ticketsPerSize':3,'researchSampleLimit':1,'diversityLimit':0,**overrides},enabled=False,verified=True)
    source=lambda:deepcopy(schedule())
    logs=lambda pid,season,kind:deepcopy(histories()[0 if season=='2026-27' else 1])
    roster=lambda gid:{'teams':[{'side':'away','team':{'abbreviation':'AAA','id':'1'},'players':[{'id':str(i),'name':'Player '+str(i)} for i in range(1,9)]},
        {'side':'home','team':{'abbreviation':'BBB','id':'2'},'players':[]}]}
    def prices(book):
        def load(game,day,metric,refresh=False):
            target={'PTS':20,'REB':5 if book=='bet365' else 6,'AST':5 if book=='bet365' else 4,'FG3M':2}[metric]
            return {'rows':[{'name':'Player '+str(i),'book':book,'metric':metric,'threshold':target,'american':-200,'decimal':1.5,'breakEven':100/1.5,'checkedAt':NOW.isoformat()} for i in range(1,9)],'fetchedAt':NOW.isoformat()}
        return load
    with ExitStack() as stack:
        stack.enter_context(patch('data_quality.time.time',return_value=NOW.timestamp()))
        for name in ('research_state.utc','research_markets.utc','research_pipeline.utc','research_scheduler.utc','shadow_service.stamp','shadow_forecasts.stamp'):
            stack.enter_context(patch(name,return_value=NOW))
        from test_shadow_pilot import MARKER
        stack.enter_context(patch('shadow_pilot.ProspectiveModels.marker',return_value=MARKER))
        stack.enter_context(patch('points_feed.load_prices',side_effect=prices('fanduel')))
        stack.enter_context(patch('moviodds_feed.load_prices',side_effect=prices('bet365')))
        stack.enter_context(patch('points_feed.assess_leg',side_effect=lambda *a,**kw:assess_leg(*a,**kw,now=NOW)))
        stack.enter_context(patch('points_feed.FORECAST_STORE.record'))
        shadow=ShadowService(store.path,source,logs,lambda *_:None);state.store=shadow.store
        pipeline=ResearchPipeline(state,shadow,source,MarketScanner(roster,logs))
        state.lease('test-owner',120,NOW)
        yield state,pipeline,cfg


def run_fixture(state,pipeline,cfg,book):
    request={'slate':'2026-10-22','book':book,'anchorGames':['0022600007'],'anchorStarts':{'0022600007':START},'windowMinutes':120,'trigger':'manual'}
    key=state.enqueue(request,cfg,now=NOW);assert state.claim(key,'test-owner',NOW)
    result=pipeline.execute(state.run(key),cfg,'test-owner');state.finish(key,'test-owner',result['status'],result)
    return result,key


class ScheduleTests(unittest.TestCase):
    def test_defaults_independent_of_manual_slip_and_strict_validation(self):
        c=config();self.assertEqual((c['stake'],c['returnGoal'],c['ticketSizes'],c['minHit'],c['minDecimal'],c['boost'],c['poolLimit'],c['beamWidth']),(25,200,[6,7],70,1.2,0,80,160))
        for bad in ({'marketWorkers':3},{'minHit':float('nan')},{'dailyArchiveLimit':0},{'windowsMinutes':[0]},{'ticketSizes':[9]},{'boost':-1},{'typo':1}):
            with self.assertRaises(ValueError):config(bad)
    def test_eastern_date_and_daylight_saving_boundaries(self):
        c=config();s=schedule();s['date']='2026-11-01';s['games'][0]['startsAt']='2026-11-01T08:00:00Z'
        before=datetime.fromisoformat('2026-11-01T04:30:00+00:00');plans=windows(s,c,before)
        self.assertTrue(plans);self.assertEqual(plans[0]['dueAt'],'2026-11-01T04:00:00+00:00')
        s['date']='2026-03-08';s['games'][0]['startsAt']='2026-03-08T10:00:00Z'
        plans=windows(s,c,datetime.fromisoformat('2026-03-08T06:00:00+00:00'));self.assertTrue(plans)
        s['date']='2026-10-23';s['games'][0]['startsAt']='2026-10-23T02:00:00Z'
        self.assertEqual(windows(s,c,datetime.fromisoformat('2026-10-23T00:05:00+00:00')),[])
    def test_empty_started_cancelled_and_postponed_games(self):
        s=schedule();s['games']=[];self.assertEqual(windows(s,config(),NOW),[])
        for status,text in ((2,'Q1'),(3,'Final'),(1,'Postponed'),(1,'Cancelled')):
            g={**schedule()['games'][0],'status':status,'statusText':text};self.assertFalse(eligible(g,NOW));self.assertEqual(windows({**schedule(),'games':[g]},config(),NOW),[])
    def test_late_game_remains_eligible_after_early_game_started(self):
        s=schedule();early={**s['games'][0],'id':'0022600006','startsAt':(NOW-timedelta(minutes=1)).isoformat()};s['games'].append(early)
        plans=windows(s,config(),NOW);self.assertTrue(plans);self.assertTrue(all(p['anchorGames']==['0022600007'] for p in plans))
    def test_window_expiration_reschedule_and_grouping(self):
        s=schedule();s['games'].append({**s['games'][0],'id':'0022600008'})
        at=datetime.fromisoformat(START)-timedelta(minutes=120)
        p=next(p for p in windows(s,config(),at) if p['windowMinutes']==120);self.assertEqual(len(p['anchorGames']),2);self.assertEqual(p['initialStatus'],'planned')
        self.assertEqual(next(p for p in windows(s,config(),at+timedelta(minutes=21)) if p['windowMinutes']==120)['initialStatus'],'skipped')


class StateTests(unittest.TestCase):
    def setUp(self):self.temp=TemporaryDirectory();self.store=ShadowStore(Path(self.temp.name)/'s.sqlite3');self.state=ResearchState(self.store)
    def tearDown(self):self.temp.cleanup()
    def test_disabled_default_persistent_enabled_and_version(self):
        self.assertFalse(self.state.settings()['enabled'])
        with self.assertRaisesRegex(ValueError,'startup'):self.state.configure(enabled=True)
        s=self.state.configure(enabled=True,verified=True);self.assertTrue(ResearchState(self.store).settings()['enabled'])
        with self.assertRaisesRegex(ValueError,'startup'):self.state.configure({'boost':10})
        self.assertEqual(self.state.settings()['version'],s['version'])
    def test_single_owner_lease_restart_recovery_and_expiry(self):
        self.assertTrue(self.state.lease('one'));self.assertFalse(self.state.lease('two'))
        cfg=self.state.settings();request={'slate':'2026-10-22','book':'fanduel','trigger':'manual'};key=self.state.enqueue(request,cfg)
        self.assertTrue(self.state.claim(key,'one'))
        with self.store.connect() as db:db.execute('UPDATE research_lease SET expires_at=0')
        self.assertTrue(self.state.lease('two'));self.state.recover('two');self.assertEqual(self.state.run(key)['status'],'retry')
        self.assertFalse(self.state.owns('one'));self.assertTrue(self.state.claim(key,'two'))
    def test_run_dedup_and_expired_marker_cannot_create_second_window(self):
        cfg=self.state.settings();r={'slate':'2026-10-22','book':'fanduel','initialStatus':'planned'}
        self.assertEqual(self.state.enqueue(r,cfg),self.state.enqueue({**r,'initialStatus':'skipped'},cfg))
    def test_attempt_receipts_survive_later_failed_retries(self):
        self.state.lease('one');key=self.state.enqueue({'slate':'2026-10-22','book':'fanduel'},self.state.settings());self.state.claim(key,'one')
        self.state.finish(key,'one','retry',{'archived':3});self.state.claim(key,'one');self.state.finish(key,'one','failed',{'error':'timeout'})
        with self.store.connect() as db:self.assertEqual(db.execute('select count(*) from research_attempts').fetchone()[0],2)


class PipelineTests(unittest.TestCase):
    def test_complete_two_book_six_seven_four_model_dry_run_dedup_and_settlement(self):
        with TemporaryDirectory() as folder,fixture_pipeline(folder) as (state,pipeline,cfg):
            results=[]
            for book in ('fanduel','bet365'):
                result,key=run_fixture(state,pipeline,cfg,book);results.append(result)
                self.assertEqual(result['status'],'completed');self.assertEqual(len(result['coverage']),4)
                self.assertEqual({r['metric'] for r in result['coverage']},{'PTS','REB','AST','FG3M'})
                self.assertEqual({g['legs'] for g in result['generated']},{6,7});self.assertGreater(result['archived'],0)
                repeat=pipeline.execute(state.run(key),cfg,'test-owner');self.assertEqual(repeat['archived'],0);self.assertGreater(repeat['duplicates'],0)
            records=state.store.records();self.assertTrue(all(prospective(r) for r in records));self.assertTrue(all(set(r['models'])=={'A','B','C','H'} for r in records))
            self.assertTrue(any(r['models']['H']['selectedKey']=='B' for r in records))
            self.assertEqual({r['collection']['origin'] for r in records},{'automated'});self.assertTrue(all(r['scanComplete'] for r in records))
            alllegs=[l for r in records for l in r['legs']];games=final(alllegs)
            ShadowSettler(state.store,lambda key,refresh:games[key]).run_once(NOW+timedelta(hours=8))
            evaluated=summary(state.store.records());self.assertGreater(evaluated['sources']['automated']['collection']['settledGradable'],0)
            self.assertEqual(evaluated['sources']['manual']['collection']['primary'],0)
    def test_missing_market_is_not_confirmed_empty_and_partial_stays_partial(self):
        with TemporaryDirectory() as folder,fixture_pipeline(folder) as (state,pipeline,cfg):
            with patch('points_feed.load_prices',return_value={'rows':[],'fetchedAt':NOW.isoformat()}):result,key=run_fixture(state,pipeline,cfg,'fanduel')
            self.assertEqual(result['status'],'partial');self.assertTrue(all(v['status']=='missing' and not v['emptyConfirmed'] for v in result['coverage']));self.assertEqual(result['archived'],0)
    def test_provider_errors_and_retry_receipt_are_not_success(self):
        with TemporaryDirectory() as folder,fixture_pipeline(folder) as (state,pipeline,cfg):
            with patch('points_feed.load_prices',side_effect=RuntimeError('Rate limit / timeout')):result,key=run_fixture(state,pipeline,cfg,'fanduel')
            self.assertEqual(result['status'],'partial');self.assertTrue(all(v['status']=='failed' for v in result['coverage']));self.assertEqual(result['archived'],0)
    def test_stale_market_identity_failures_and_history_single_flight(self):
        with TemporaryDirectory() as folder,fixture_pipeline(folder) as (state,pipeline,cfg):
            original=pipeline.scanner.log_loader;calls={}
            def loader(*args):calls[args]=calls.get(args,0)+1;return original(*args)
            pipeline.scanner.log_loader=loader
            result,_=run_fixture(state,pipeline,cfg,'fanduel');self.assertTrue(all(n==1 for n in calls.values()))
            self.assertGreater(len(calls),0)
            with patch('points_feed.load_prices',return_value={'rows':[{'name':'Unknown','metric':'PTS','threshold':20,'book':'fanduel','american':-200,'decimal':1.5,'checkedAt':(NOW-timedelta(hours=1)).isoformat()}],'fetchedAt':NOW.isoformat()}):
                boards,coverage=pipeline.scanner.scan(schedule()['games'],'2026-10-22','2026-27','Regular Season','fanduel',cfg['config'])
            self.assertTrue(all(v['status']=='stale' for v in coverage));self.assertTrue(all(not b['rows'] for b in boards))
    def test_lease_fencing_prevents_archive_after_owner_loss(self):
        with TemporaryDirectory() as folder,fixture_pipeline(folder) as (state,pipeline,cfg):
            result,key=run_fixture(state,pipeline,cfg,'fanduel');before=len(state.store.records());state.release('test-owner')
            with self.assertRaisesRegex(RuntimeError,'cancelled|lease'):pipeline.execute(state.run(key),cfg,'test-owner')
            self.assertEqual(len(state.store.records()),before)
    def test_daily_cap_is_durable_across_retries_and_books(self):
        with TemporaryDirectory() as folder,fixture_pipeline(folder,dailyArchiveLimit=2,windowsMinutes=[120]) as (state,pipeline,cfg):
            a,key=run_fixture(state,pipeline,cfg,'fanduel');b,_=run_fixture(state,pipeline,cfg,'bet365')
            self.assertEqual(len(state.store.records()),2);self.assertGreater(a['limited']+b['limited'],0)
    def test_reservations_preserve_later_books_windows_and_deduplicate_retry(self):
        with TemporaryDirectory() as folder,fixture_pipeline(folder,dailyArchiveLimit=12) as (state,pipeline,cfg):
            a,key=run_fixture(state,pipeline,cfg,'fanduel');self.assertEqual(a['archived'],2)
            request=state.run(key)['request'];retry=state.enqueue(request,cfg,manual=True,now=NOW);state.claim(retry,'test-owner',NOW)
            repeated=pipeline.execute(state.run(retry),cfg,'test-owner');self.assertEqual(repeated['archived'],0);self.assertGreater(repeated['duplicates'],0)
            for book,window in [('bet365',120),('fanduel',30),('bet365',30),('fanduel',240),('bet365',240)]:
                key=state.enqueue({**request,'book':book,'windowMinutes':window},cfg,manual=True,now=NOW);state.claim(key,'test-owner',NOW)
                result=pipeline.execute(state.run(key),cfg,'test-owner');self.assertEqual(result['archived'],2,(book,window,result))
            records=state.store.records();self.assertEqual(len(records),12)
            self.assertEqual(len({(r['book'],r['collection']['archiveBudget']['windowMinutes'],len(r['legs'])) for r in records}),12)
    def test_budget_splits_whole_slate_and_anchor_scan_does_not_expand_to_later_games(self):
        from research_budget import reservation
        s=schedule();s['games']=[{**s['games'][0],'id':str(i),'startsAt':START} for i in range(9)]
        total=0
        for book in ['fanduel','bet365']:
            for w in [240,120,30]:
                total+=sum(reservation(s,config(),{'book':book,'windowMinutes':w,'anchorGames':[g['id']]},NOW)['limit'] for g in s['games'])
        self.assertEqual(total,240)
        with TemporaryDirectory() as folder,fixture_pipeline(folder) as (state,pipeline,cfg):
            original=pipeline.schedule_loader
            def source():
                s=original();s['games'].append({**s['games'][0],'id':'0022600099','startsAt':(NOW+timedelta(hours=3)).isoformat()});return s
            pipeline.schedule_loader=source
            result,_=run_fixture(state,pipeline,cfg,'fanduel')
            self.assertEqual(result['games'],['0022600007']);self.assertEqual(len(result['coverage']),4)
            self.assertEqual(result['receipts'][0]['archiveBudget']['limit'],20)
    def test_started_or_rescheduled_anchor_is_skipped_without_ingestion(self):
        with TemporaryDirectory() as folder,fixture_pipeline(folder) as (state,pipeline,cfg):
            s=schedule();s['games'][0]['status']=2;pipeline.schedule_loader=lambda:s
            result,_=run_fixture(state,pipeline,cfg,'fanduel');self.assertEqual(result['status'],'skipped');self.assertEqual(state.store.records(),[])

if __name__=='__main__':unittest.main()

class AdditionalAutomationTests(unittest.TestCase):
    def test_market_workers_are_bounded_and_cancellation_uses_no_new_requests(self):
        with TemporaryDirectory() as folder,fixture_pipeline(folder) as (state,pipeline,cfg):
            active=0;maximum=0;lock=threading.Lock()
            def feed(game,day,metric,refresh=False):
                nonlocal active,maximum
                with lock:active+=1;maximum=max(maximum,active)
                time.sleep(.02)
                with lock:active-=1
                return {'rows':[],'fetchedAt':NOW.isoformat()}
            with patch('points_feed.load_prices',side_effect=feed):pipeline.scanner.scan(schedule()['games'],'2026-10-22','2026-27','Regular Season','fanduel',cfg['config'])
            self.assertEqual(maximum,2)
            with patch('points_feed.load_prices') as feed:
                pipeline.scanner.scan(schedule()['games'],'2026-10-22','2026-27','Regular Season','fanduel',cfg['config'],cancel=lambda:True)
                feed.assert_not_called()
    def test_scheduler_retries_are_exponential_bounded_and_attempts_persist(self):
        from types import SimpleNamespace
        with TemporaryDirectory() as folder:
            state=ResearchState(ShadowStore(Path(folder)/'x.sqlite3'));cfg=state.configure(verified=True,enabled=True)
            pipeline=SimpleNamespace(execute=lambda *_:(_ for _ in ()).throw(RuntimeError('Provider timeout')))
            scheduler=ResearchScheduler(state,pipeline);state.lease(scheduler.owner,1000)
            key=state.enqueue({'slate':'2026-10-22','book':'fanduel','trigger':'manual'},cfg)
            base=datetime.now(timezone.utc)
            for i in range(3):
                self.assertTrue(state.claim(key,scheduler.owner,base+timedelta(seconds=1000*i)))
                scheduler.execute(key,cfg);run=state.run(key)
                self.assertEqual(run['status'],'failed' if i==2 else 'retry')
                if i<2:self.assertGreater((datetime.fromisoformat(run['next_retry'])-datetime.now(timezone.utc)).total_seconds(),50*(2**i))
            with state.store.connect() as db:self.assertEqual(db.execute('select count(*) from research_attempts').fetchone()[0],3)
            scheduler.stop()
    def test_manual_backend_trigger_does_not_bypass_pregame_rules(self):
        with TemporaryDirectory() as folder,fixture_pipeline(folder) as (state,pipeline,cfg):
            scheduler=ResearchScheduler(state,pipeline);s=schedule();s['games'][0]['status']=3;pipeline.schedule_loader=lambda:s
            with self.assertRaisesRegex(ValueError,'No eligible'):scheduler.manual()
            scheduler.stop()
    def test_mixed_origins_evaluated_separately_before_combined(self):
        with TemporaryDirectory() as folder,fixture_pipeline(folder) as (state,pipeline,cfg):
            run_fixture(state,pipeline,cfg,'fanduel');records=state.store.records();report=summary(records)
            self.assertEqual(report['sources']['automated']['collection']['primary'],report['collection']['primary'])
            self.assertEqual(report['sources']['manual']['collection']['primary'],0)
            self.assertIn('combined cohort is descriptive',report['note'])

class AutomationApiTests(unittest.TestCase):
    def test_local_admin_config_health_manual_queue_and_origin_guard(self):
        import server,urllib.request,urllib.error
        with TemporaryDirectory() as folder,fixture_pipeline(folder) as (state,pipeline,cfg):
            scheduler=ResearchScheduler(state,pipeline)
            with patch.object(server,'RESEARCH',scheduler),patch.object(server,'SHADOW',pipeline.shadow):
                class Quiet(server.Handler):
                    def log_message(self,*args):pass
                http=server.ThreadingHTTPServer(('127.0.0.1',0),Quiet);thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
                url='http://127.0.0.1:'+str(http.server_port)
                def request(path,payload=None,origin=None):
                    headers={'Content-Type':'application/json'}
                    if origin:headers['Origin']=origin
                    req=urllib.request.Request(url+path,headers=headers,data=json.dumps(payload).encode() if payload is not None else None)
                    with urllib.request.urlopen(req) as response:return json.load(response)
                try:
                    health=request('/api/shadow/research');self.assertFalse(health['config']['enabled'])
                    self.assertTrue(request('/api/shadow/research/config',{'enabled':True})['enabled'])
                    queued=request('/api/shadow/research/run',{});self.assertEqual(len(queued['queued']),2)
                    self.assertIn('automatedResearch',request('/api/shadow/report'))
                    with self.assertRaises(urllib.error.HTTPError) as failure:request('/api/shadow/research/config',{'enabled':False},'https://example.com')
                    self.assertEqual(failure.exception.code,403);failure.exception.close()
                    self.assertFalse(request('/api/shadow/research/config',{'enabled':False})['enabled'])
                    with self.assertRaises(urllib.error.HTTPError) as failure:request('/api/shadow/research/config',{'config':{'boost':-1}})
                    self.assertEqual(failure.exception.code,400);failure.exception.close()
                finally:http.shutdown();http.server_close();thread.join();scheduler.stop()
