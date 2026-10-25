from pathlib import Path
from datetime import datetime,timedelta,timezone
from tempfile import TemporaryDirectory
import copy,json,shutil,sqlite3,unittest
from daily_briefing import (DailyBriefing,make_brief,model_summary,operational_summary,
                            settle_gate,ticket_metrics,wager_date)

NOW=datetime(2026,10,25,12,tzinfo=timezone.utc);DAY='2026-10-24'
def leg(**kw):return {'id':'leg','book':'fanduel','gameId':'0022600104','playerId':'101','name':'Sample','metric':'PTS','threshold':15,'startsAt':'2026-10-24T23:00:00Z',**kw}
def wager(**kw):return {'id':'bet','createdAt':'2026-10-24T20:00:00Z','stake':25,'book':'fanduel','funding':'cash','legs':[leg()],'settlement':{'status':'lost','returned':0,'profit':-25,'manual':False,'settledAt':NOW.isoformat()},**kw}
def diagnostic(**kw):return {'id':'diag','sourceId':'bet','kind':'wager','date':DAY,'createdAt':'2026-10-24T20:00:00Z','allLegsGradable':True,'outcome':'lost','legCount':1,'wonLegs':0,'missedLegs':1,'legs':[{**leg(),'hit':0,'status':'lost','probability':.95,'forecast':{'available':True,'at':'2026-10-24T18:00:00Z'}}],**kw}
def health(**kw):return {'generatedAt':NOW.isoformat(),'complete':True,'registry':[{'modelId':'season-blend-v1','status':'production','version':'v1','integrity':{'ok':True}}],'individual':{'overall':{'n':100,'dates':2,'blocks':1}},'joint':{'settled':10,'cohorts':{}},'drift':{},**kw}
def schedule(**kw):return {'date':DAY,'games':[{'id':'0022600104','status':3}],**kw}
def write(root,path,value):p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value))
def fixture(root,tickets=None):
    (root/'data').mkdir()
    with sqlite3.connect(root/'data/bets.sqlite3') as db:
        db.execute('create table bets(id text,created_at text,archived int,payload text,settlement text)')
        for t in tickets if tickets is not None else [wager()]:db.execute('insert into bets values(?,?,?,?,?)',(t['id'],t['createdAt'],int(t.get('archived',False)),json.dumps({k:v for k,v in t.items() if k not in ('settlement','createdAt','archived')}),json.dumps(t['settlement'])))
    db.close()
    with sqlite3.connect(root/'data/postgame_diagnostics.sqlite3') as db:
        db.executescript('create table pg_meta(key text primary key,payload text);create table pg_latest(kind text,date text,payload text);');db.execute("insert into pg_meta values ('untouched','true')");db.execute('insert into pg_latest values (?,?,?)',('wager',DAY,json.dumps(diagnostic())))
    db.close()
    with sqlite3.connect(root/'data/forecasts.sqlite3') as db:db.execute('create table mh_meta(key text,payload text)');db.execute('insert into mh_meta values (?,?)',('report',json.dumps(health())))
    db.close();write(root,'.cache/nba/schedule_'+DAY+'.json',schedule())

class DailyBriefingTests(unittest.TestCase):
    def test_cash_is_not_inferred_from_an_automatic_loss(self):
        b=make_brief(DAY,[wager()],[diagnostic()],health(),None,None,NOW,{'state':'ready'})
        self.assertEqual(b['tickets']['nbaLosses'],1);self.assertEqual(b['financial']['totalCashStakedCents'],2500);self.assertIsNone(b['financial']['netCents']);self.assertIsNone(b['financial']['grossReturnedCents']);self.assertIsNone(b['financial']['roi'])

    def test_confirmed_and_unconfirmed_cohorts_never_mix(self):
        t=wager(settlement={'status':'won','returned':200,'manual':True,'settledAt':NOW.isoformat(),'cashConfirmed':True});other=wager(id='other')
        f=make_brief(DAY,[t,other],[],None,None,None,NOW,{'state':'ready'})['financial']
        self.assertEqual(f['confirmedNetCents'],17500);self.assertEqual(f['totalCashStakedCents'],5000);self.assertIsNone(f['netCents'])

    def test_full_confirmed_cash_and_bonus_credit_accounting(self):
        t=wager(funding='bonus',stake=5,settlement={'status':'won','returned':50,'manual':True,'settledAt':NOW.isoformat()})
        f=make_brief(DAY,[t],[],None,None,None,NOW,{'state':'ready'})['financial'];self.assertEqual(f['netCents'],5000);self.assertEqual(f['totalCashStakedCents'],0);self.assertIsNone(f['roi']);self.assertEqual(f['bonusFaceValueCents'],500)

    def test_complete_zero_wager_day_is_not_missing_source(self):
        b=make_brief(DAY,[],[],None,None,None,NOW,{'state':'ready'});self.assertEqual(b['financial']['netCents'],0);self.assertIsNone(b['tickets']['legHitRate']);self.assertIn('Unavailable',b['models']['calibration'])

    def test_leg_events_deduplicate_across_ticket_references(self):
        ts=[wager(),wager(id='second')];ds=[diagnostic(),diagnostic(id='other',sourceId='second')]
        m=ticket_metrics(ts,ds);self.assertEqual(m['gradedDistinctLegs'],1);self.assertEqual(len(m['highConfidenceMisses']),1);self.assertEqual(m['nbaLosses'],2)

    def test_unverified_or_post_tip_forecast_is_not_a_high_confidence_miss(self):
        for f in [{'available':False,'at':'2026-10-24T18:00:00Z'},{'available':True,'at':'2026-10-25T00:00:00Z'}]:
            d=diagnostic();d['legs'][0]['forecast']=f;self.assertEqual(ticket_metrics([wager()],[d])['highConfidenceMisses'],[])

    def test_missing_diagnostics_and_DNP_never_become_losses_or_near_misses(self):
        m=ticket_metrics([wager()],[]);self.assertEqual(m['nbaLosses'],0);self.assertEqual(m['pendingOrUngradable'],1)
        d=diagnostic(allLegsGradable=False,outcome='ungradable');d['legs'][0]['hit']=None;m=ticket_metrics([wager()],[d]);self.assertEqual(m['oneLegMisses'],0);self.assertEqual(m['gradedDistinctLegs'],0)

    def test_conflicting_final_counts_are_not_resolved_arbitrarily(self):
        ts=[wager(),wager(id='second')];d=diagnostic(id='d2',sourceId='second',outcome='won');d['legs'][0]['hit']=1
        m=ticket_metrics(ts,[diagnostic(),d]);self.assertEqual(m['conflictingFinalContracts'],1);self.assertEqual(m['gradedDistinctLegs'],0);self.assertEqual(m['completeTickets'],0)

    def test_large_dependent_sample_is_not_calibrated_or_shadow_rankable(self):
        h=health();h['individual']['overall']['n']=100000;m=model_summary(h,NOW);self.assertEqual(m['calibration'],'Insufficient independent evidence');self.assertIn('Not enough',m['shadow']);self.assertIn('Insufficient',m['drift'])

    def test_calibration_and_drift_only_use_saved_supported_evidence(self):
        h=health(individual={'overall':{'n':100,'dates':20,'blocks':7,'calibrationInterval':{'lower':-.1,'upper':-.01}}},drift={'season-blend-v1':{'14d':{'status':'Drift detected','enoughIndependentEvidence':True}}})
        m=model_summary(h,NOW);self.assertIn('flags',m['calibration']);self.assertIn('Supported drift',m['drift'])
        h['registry'][0]['integrity']['ok']=False;self.assertEqual(model_summary(h,NOW)['calibration'],'Model integrity needs verification')

    def test_shadow_comparison_requires_real_paired_intervals(self):
        h=health(joint={'settled':1000,'cohorts':{'same':{'pairs':{'A vs C':{'tickets':100,'blocks':6,'brierDifference':{'lower':-.01,'upper':.01}}}}}})
        self.assertIn('available',model_summary(h,NOW)['shadow']);h['joint']['cohorts']['same']['pairs']['A vs C']['blocks']=1;self.assertIn('Not enough',model_summary(h,NOW)['shadow'])

    def test_stale_or_missing_health_and_quality_never_read_healthy(self):
        self.assertFalse(model_summary(health(generatedAt=(NOW-timedelta(days=3)).isoformat()),NOW)['current']);o=operational_summary(None,NOW);self.assertTrue(all(g['status']=='unknown' for g in o['groups'].values()))
        q={'generatedAt':NOW.isoformat(),'checks':[{'id':'local-backup','stage':'storage.backup','status':'healthy'}]};self.assertEqual(operational_summary(q,NOW)['groups']['backups']['status'],'unknown')

    def test_suspicious_coverage_is_not_a_confirmed_software_defect(self):
        q={'generatedAt':NOW.isoformat(),'checks':[{'stage':'market.board','status':'incomplete','issues':[{'code':'withdrawn','confirmed':False}]}]};self.assertEqual(operational_summary(q,NOW)['confirmedProblems'],[])

    def test_gate_waits_for_finals_then_labels_partial_after_noon(self):
        m=ticket_metrics([wager()],[]);self.assertFalse(settle_gate(DAY,schedule(games=[{'id':'0022600104','status':2}]),set(),[wager()],m,NOW)['ready']);g=settle_gate(DAY,schedule(),set(),[wager()],ticket_metrics([wager()],[diagnostic()]),NOW);self.assertEqual(g['state'],'ready')
        g=settle_gate(DAY,None,set(),[wager()],m,NOW+timedelta(hours=5));self.assertEqual(g['state'],'partial')

    def test_gate_handles_early_ET_window_and_verified_empty_slate(self):
        m=ticket_metrics([],[]);self.assertFalse(settle_gate(DAY,schedule(),set(),[],m,NOW-timedelta(hours=3))['ready']);self.assertTrue(settle_gate(DAY,schedule(games=[]),set(),[],m,NOW)['ready'])

    def test_unbet_game_does_not_hide_completed_recorded_wager_results(self):
        s=schedule(games=[{'id':'0022600104','status':3},{'id':'0022609999','status':2}]);m=ticket_metrics([wager()],[diagnostic()]);g=settle_gate(DAY,s,set(),[wager()],m,NOW);self.assertTrue(g['ready']);self.assertEqual(g['state'],'partial');self.assertEqual(g['unverifiedGames'],1)

    def test_verified_diagnostics_can_corroborate_a_stale_schedule(self):
        m=ticket_metrics([wager()],[diagnostic()]);s=schedule(games=[{'id':'0022600104','status':2}]);self.assertEqual(settle_gate(DAY,s,set(),[wager()],m,NOW)['state'],'ready')
        d=diagnostic(allLegsGradable=False,outcome='awaiting_data');m=ticket_metrics([wager()],[d]);self.assertFalse(settle_gate(DAY,s,set(),[wager()],m,NOW)['ready'])

    def test_wager_dates_use_ET_not_UTC_logging_time(self):
        self.assertEqual(wager_date(wager(legs=[leg(startsAt='2026-10-25T02:00:00Z')])),DAY);self.assertIsNone(wager_date(wager(legs=[])))

    def test_research_notes_are_dated_explicitly_offline_and_not_loss_explanations(self):
        research={'items':[{'id':'r','publishedAt':NOW.isoformat(),'productionImpact':False,'summary':'Research only'},{'id':'future','publishedAt':(NOW+timedelta(days=1)).isoformat(),'productionImpact':False},{'id':'unverified','publishedAt':NOW.isoformat()}]}
        b=make_brief(DAY,[],[],None,None,research,NOW,{'state':'ready'});self.assertEqual([r['id'] for r in b['research']],['r']);self.assertIn('does not change',b['productionAction'])

    def test_revisions_are_immutable_idempotent_and_source_ledgers_unchanged(self):
        with TemporaryDirectory() as td:
            root=Path(td);fixture(root);engine=DailyBriefing(root,lambda:NOW);bets=(root/'data/bets.sqlite3').read_bytes();forecasts=(root/'data/forecasts.sqlite3').read_bytes()
            first=engine.run();self.assertEqual(first['status'],'published');old=Path(first['path']).read_bytes();self.assertEqual(engine.run()['status'],'unchanged');self.assertEqual((root/'data/bets.sqlite3').read_bytes(),bets)
            with sqlite3.connect(root/'data/bets.sqlite3') as db:db.execute('update bets set settlement=?',(json.dumps({'status':'lost','returned':0,'manual':True,'settledAt':NOW.isoformat()}),))
            db.close();second=engine.run();self.assertEqual(second['revision'],2);self.assertEqual(Path(first['path']).read_bytes(),old)
            with sqlite3.connect(root/'data/postgame_diagnostics.sqlite3') as db:self.assertEqual(db.execute("select payload from pg_meta where key='untouched'").fetchone()[0],'true')
            db.close();self.assertEqual((root/'data/forecasts.sqlite3').read_bytes(),forecasts);self.assertNotEqual((root/'data/bets.sqlite3').read_bytes(),bets) # only explicit fixture correction

    def test_backups_contain_the_archive_and_public_files_can_be_recovered(self):
        with TemporaryDirectory() as td:
            root=Path(td);fixture(root);e=DailyBriefing(root,lambda:NOW);first=e.run();value=Path(first['path']).read_bytes();shutil.rmtree(e.output);self.assertEqual(e.run()['status'],'unchanged');self.assertEqual(Path(first['path']).read_bytes(),value)

    def test_missing_model_report_does_not_hide_valid_financial_results(self):
        with TemporaryDirectory() as td:
            root=Path(td);fixture(root);(root/'data/forecasts.sqlite3').unlink();e=DailyBriefing(root,lambda:NOW);r=e.run();self.assertEqual(r['status'],'published');self.assertFalse(json.loads(Path(r['path']).read_text())['models']['current'])

    def test_missing_journal_cannot_publish_a_zero_cash_day(self):
        with TemporaryDirectory() as td:
            root=Path(td);fixture(root);(root/'data/bets.sqlite3').unlink();e=DailyBriefing(root,lambda:NOW);self.assertEqual(e.run()['status'],'unavailable');self.assertFalse((e.output/'index.json').exists())

    def test_archived_and_research_wagers_do_not_enter_daily_accounting(self):
        with TemporaryDirectory() as td:
            root=Path(td);fixture(root,[wager(),wager(id='arch',archived=True),wager(id='research',researchOnly=True)]);e=DailyBriefing(root,lambda:NOW);r=e.run();b=json.loads(Path(r['path']).read_text());self.assertEqual(b['financial']['tickets'],1)

    def test_yield_to_collection_never_publishes_a_new_brief(self):
        with TemporaryDirectory() as td:
            root=Path(td);fixture(root);e=DailyBriefing(root,lambda:NOW);self.assertEqual(e.run(lambda:False)['status'],'deferred');self.assertFalse((e.output/'index.json').exists())

if __name__=='__main__':unittest.main()
