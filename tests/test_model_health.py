from compact_player_rows_audit_guard import before_compact_player_rows
"""All monitoring fixtures use temporary databases; no provider/wager writes."""
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timedelta,timezone
from copy import deepcopy
from unittest.mock import patch
import json,math,sqlite3,unittest,hashlib,uuid
from forecast_log import ForecastStore
from model_registry import ModelRegistry,connection,digest
from model_health import HealthStore,ModelHealth,normalized,joint_records
from model_health_metrics import individual_report,joint_report,performance
from model_drift import comparison,distribution_shift,windows,overlap_labels
from retraining_readiness import assess
from test_forecast_log import selection,NOW
from test_shadow import final
ROOT=Path(__file__).resolve().parents[1]

def rows(start='2026-01-01',bad=False,shared=False,role=False):
 out=[];base=datetime.fromisoformat(start).replace(tzinfo=timezone.utc)
 for i in range(12):
  for j in range(5):
   at=base+timedelta(days=i);pid='same' if shared else str(i)+'-'+str(j)+'-'+start
   out.append({'id':start+str(i)+'-'+str(j),'date':at.date().isoformat(),'legs':[{'gameId':start+str(i),'playerId':pid,'startsAt':at.isoformat()}],'p':.8,'y':0 if bad else int(j<4),'roleChanged':role,'teamChanged':False,'metric':'PTS','book':'fanduel','threshold':10,'sampling':'scheduled','coverage':1,'currentGamesBand':'5–19','priorWeightBand':'50–75%'})
 return out

class RegistryTests(unittest.TestCase):
 def setUp(self):self.tmp=TemporaryDirectory();self.registry=ModelRegistry(Path(self.tmp.name)/'f.db');self.registry.seed()
 def tearDown(self):self.tmp.cleanup()
 def test_identifiers_statuses_and_expected_hashes(self):
  r={m['modelId']:m for m in self.registry.records()};self.assertEqual(len(r),8)
  for k in ['season-blend-v1','independence-baseline-v1']:self.assertEqual(r[k]['status'],'production')
  self.assertEqual(r['historical-dependency-v1']['artifactSha256'],'5204f8a98715f90b4d6d5bf3b00f6566a4884b7ed6e9cbd32e7936cc2356cf18')
  self.assertEqual(r['hybrid-dependency-v1']['status'],'frozen-shadow');self.assertTrue(all(m['integrity']['ok'] for m in r.values()))
 def test_version_is_append_only_and_seed_idempotent(self):
  before=self.registry.records();self.registry.seed();self.assertEqual(before,self.registry.records());m=deepcopy(before[0]);m={k:v for k,v in m.items() if k not in ('versionKey','registeredAt','integrity')};m['status']='retired'
  with self.assertRaisesRegex(ValueError,'immutable'):self.registry.register(m)
  m['version']+='-explicit-research';self.registry.register(m);self.assertEqual(len(self.registry.records()),9)
 def test_missing_and_corrupt_artifacts_fail_integrity_without_replacing_metadata(self):
  m=self.registry.records()[0];relative=next(iter(m['integrityFiles']));fake=Path(self.tmp.name)/'fake';fake.mkdir();reg=ModelRegistry(self.registry.path,fake);self.assertFalse(reg.records()[0]['integrity']['ok']);p=fake/relative;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('corrupt');self.assertFalse(reg.records()[0]['integrity']['ok']);self.assertEqual(reg.records()[0]['artifactSha256'],m['artifactSha256'])
 def test_unknown_status_or_missing_manifest_refused(self):
  with self.assertRaises(ValueError):self.registry.register({'modelId':'x','version':'1','status':'auto-promoted'})
  with self.assertRaisesRegex(ValueError,'definitions'):ModelRegistry(self.registry.path,self.tmp.name).seed()

class IndividualTests(unittest.TestCase):
 def setUp(self):self.tmp=TemporaryDirectory();self.path=Path(self.tmp.name)/'f.db';self.store=HealthStore(self.path);self.source=ForecastStore(self.path)
 def tearDown(self):self.tmp.cleanup()
 def add(self,**changes):
  r=selection(**changes);self.source.record([r],NOW);return r
 def test_contract_limit_never_splits_a_representative_group(self):
  for threshold,p in [(2,65),(4,79),(6,75)]:self.add(threshold=threshold,recommendation={**selection()['recommendation'],'estimatedHit':p})
  self.store.ingest();box=final([{'gameId':'0022600007','playerId':'1630559'}])['0022600007'];self.store.grade(lambda _:box,NOW+timedelta(days=1))
  with patch('model_health.MAX_CONTRACTS',1):
   scored,raw,q=self.store.individual();streamed,summary,sq=self.store.individual(summary_only=True)
  self.assertFalse(q['limited']);self.assertEqual(q['loadedContracts'],3);self.assertEqual(scored[0]['threshold'],4);self.assertEqual(streamed,scored)
  expected=individual_report(scored,raw)['allThresholdDescriptive']
  self.assertEqual(set(expected),set(summary))
  for key in expected:
   for metric in ['n','brier','logLoss','predicted','observed','ece','games','players','dates']:self.assertAlmostEqual(expected[key][metric],summary[key][metric])
 def test_group_cap_remains_explicit_and_stream_filters_model_policy(self):
  self.add();self.add(book='fanduel');self.store.ingest()
  with patch('model_health.MAX_CONTRACTS',1):
   _,summary,q=self.store.individual(summary_only=True,model=('absent','absent'))
  self.assertTrue(q['limited']);self.assertEqual(q['totalRepresentativeGroups'],2);self.assertEqual(q['representatives'],1);self.assertEqual(summary,{})
 def test_collection_repair_reversals_preserve_historical_source(self):
  from shadow_collection_audit_guard import before_shadow_collection
  from bet365_alias_audit_guard import before_bet365_alias
  audit=json.loads((ROOT/'docs/shadow-collection-source-hashes.json').read_text())
  for name,want in audit['sourceHashes'].items():
   raw=(ROOT/name).read_bytes();self.assertEqual(hashlib.sha256(before_bet365_alias(name,raw)).hexdigest(),want,name)
   if name in audit['priorHashes']:self.assertEqual(hashlib.sha256(before_shadow_collection(name,raw)).hexdigest(),audit['priorHashes'][name],name)
 def test_proper_scores_calibration_counts_and_ranges(self):
  r=rows();x=individual_report(r);self.assertAlmostEqual(x['overall']['brier'],.16);self.assertAlmostEqual(x['overall']['logLoss'],-(.8*math.log(.8)+.2*math.log(.2)));self.assertEqual(x['overall']['calibration'][8]['n'],60);self.assertEqual(x['overall']['dates'],12)
 def test_repeated_forecasts_earliest_snapshot_preserved_per_book_policy(self):
  self.add();self.source.record([selection(decimal=3,american=200,recommendation={**selection()['recommendation'],'estimatedHit':90})],NOW+timedelta(seconds=10));self.add(book='fanduel');self.add(recommendation={**selection()['recommendation'],'version':'future-v2'});before=[tuple(r) for r in self.source_rows()];self.store.ingest();self.store.ingest()
  with connection(self.path) as db:r=db.execute('SELECT * FROM mh_contracts').fetchall()
  self.assertEqual(len(r),3);self.assertIn(.75,[v['p'] for v in r]);self.assertNotIn(.9,[v['p'] for v in r]);self.assertEqual(before,[tuple(r) for r in self.source_rows()])
 def source_rows(self):
  with connection(self.path) as db:return db.execute('SELECT * FROM forecasts ORDER BY id').fetchall()
 def test_nested_thresholds_one_preoutcome_representative_and_all_threshold_diagnostics(self):
  self.add(threshold=2);self.add(threshold=4,recommendation={**selection()['recommendation'],'estimatedHit':81});self.store.ingest();box=final([{'gameId':'0022600007','playerId':'1630559'}])['0022600007'];self.store.grade(lambda _:box,NOW+timedelta(days=1));a,allrows,q=self.store.individual();self.assertEqual(len(a),1);self.assertEqual(a[0]['threshold'],4);self.assertEqual(len(allrows),2);self.assertEqual(q['contracts'],2)
 def test_missing_or_dnp_never_losses(self):
  self.add();self.store.ingest()
  for missing in (True,False):
   box={'id':'0022600007','status':3,'players':{} if missing else {'1630559':{'played':False,'statistics':{}}},'fetchedAt':str(missing)};self.store.grade(lambda _:box,NOW+timedelta(days=1));a,_,q=self.store.individual();self.assertEqual(a,[]);self.assertEqual(q['states'],{'ungradable':1})
 def test_live_or_late_records_are_rejected_without_deleting_source(self):
  self.add()
  with connection(self.path) as db:db.execute("UPDATE forecasts SET recorded_at='2026-10-24T18:00:00+00:00'")
  r=self.store.ingest();self.assertEqual(r['accepted'],0);self.assertEqual(self.store.get('ingestion')['invalid'],{'not_pregame':1});self.assertEqual(len(self.source_rows()),1)
 def test_wal_migration_and_concurrent_archive_writer(self):
  from concurrent.futures import ThreadPoolExecutor
  with connection(self.path) as db:self.assertEqual(db.execute('PRAGMA journal_mode').fetchone()[0],'wal')
  self.add()
  def write():
   for i in range(20):self.source.record([selection(decimal=2+i/100,american=100+i)],NOW+timedelta(seconds=i))
  with ThreadPoolExecutor(max_workers=2) as pool:
   future=pool.submit(write)
   for _ in range(10):self.store.ingest(2)
   future.result()
  while self.store.ingest(20)['remaining']:pass
  self.assertEqual(len(self.source_rows()),21)
 def test_bounded_cursor_resumes_and_new_rows_for_already_final_game_are_graded(self):
  self.add();self.add(threshold=4);self.store.ingest(1);box=final([{'gameId':'0022600007','playerId':'1630559'}])['0022600007'];self.store.grade(lambda _:box,NOW);self.store.ingest(1);self.store.grade(lambda _:box,NOW);self.assertEqual(len(self.store.individual()[1]),2);self.assertEqual(self.store.ingest(1)['read'],0)
 def test_changed_final_box_corrects_monitoring_scores_only(self):
  self.add();self.store.ingest();box=final([{'gameId':'0022600007','playerId':'1630559'}])['0022600007'];self.store.grade(lambda _:box,NOW);self.assertEqual(self.store.individual()[0][0]['y'],1);box['players']['1630559']['statistics']['assists']=0;self.store.grade(lambda _:box,NOW);self.assertEqual(self.store.individual()[0][0]['y'],0)
 def test_incomplete_statistics_and_wrong_identity_never_become_losses(self):
  self.add();self.store.ingest();self.store.grade(lambda _:{'id':'wrong','status':3},NOW);self.assertEqual(self.store.individual()[2]['states'],{'pending':1});box={'id':'0022600007','status':3,'players':{'1630559':{'played':True,'statistics':{}}}};self.store.grade(lambda _:box,NOW);self.assertEqual(self.store.individual()[0],[])

class JointTests(unittest.TestCase):
 def setUp(self):
  from shadow_forecasts import ShadowStore
  from shadow_pilot import ProspectiveModels
  self.tmp=TemporaryDirectory();self.store=ShadowStore(Path(self.tmp.name)/'s.db');self.models=ProspectiveModels()
 def tearDown(self):self.tmp.cleanup()
 def archive(self,kind='original',n=6,offset=0):
  from test_shadow_pilot import fixture,data,NOW as at
  from shadow_settlement import settle
  legs,ctx=fixture(kind,n,offset);self.store.archive(data(self.store,legs,ctx),self.models.original,at,pilot=self.models);r=next(r for r in self.store.records() if {l['playerId'] for l in r['legs']}=={l['playerId'] for l in legs});self.store.save_settlement(r['id'],settle(legs,final(legs),at+timedelta(days=1)),at+timedelta(days=1));return legs
 def test_four_model_paired_cohorts_hybrid_coverage_and_six_seven(self):
  for kind,n,offset in [('original',6,0),('expanded',7,10),('outside',6,20)]:self.archive(kind,n,offset)
  raw,_=joint_records(self.store.path);r,_,_=joint_report(raw);self.assertEqual(r['settled'],3);self.assertEqual(r['hybridSelections'],{'A':1,'B':1,'C':1});self.assertEqual(r['coverage']['B']['available'],1);self.assertEqual(r['coverage']['C']['available'],2);self.assertEqual(r['cohorts']['6 legs']['tickets'],2);self.assertEqual(r['cohorts']['7 legs']['tickets'],1)
  common=r['cohorts']['A Original supported · common four-model population'];self.assertEqual(common['pairs']['A vs B']['tickets'],1);self.assertEqual(common['pairs']['A vs C']['tickets'],1)
 def test_missing_durable_receipt_or_wrong_hybrid_excluded(self):
  self.archive();records=self.store.records();records[0]['commitReceipt']=None;self.assertEqual(joint_report(records)[0]['settled'],0);records=self.store.records();records[0]['models']['H']['selectedModel']='fabricated';self.assertEqual(joint_report(records)[0]['settled'],0)
 def test_coverage_windows_use_exact_inclusive_toronto_dates(self):
  from model_health_metrics import coverage_periods
  from shadow_pilot import IDS
  m={k:{'status':'available','probability':.5,'support':{'status':'supported'}} for k in IDS}
  rs=[{'predictedAt':at,'models':m} for at in ['2026-10-17T12:00:00Z','2026-10-16T12:00:00Z','2026-10-24T12:00:00Z']]
  r=coverage_periods(rs,'2026-10-23')['7d']['A'];self.assertEqual(r['denominator'],1);self.assertEqual(r['from'],'2026-10-17');self.assertEqual(r['through'],'2026-10-23')
 def test_overlapping_rows_do_not_manufacture_confidence_intervals(self):
  self.archive();records=self.store.records();x=joint_report(records)[0]['cohorts']['6 legs']['pairs']['A vs B'];self.assertIsNone(x['brierDifference']['lower']);self.assertEqual(x['brierDifference']['blocks'],1)
 def test_compact_reads_retain_archived_design_features(self):
  self.archive();raw,_=joint_records(self.store.path);self.assertTrue(raw[0]['monitoringFeatures']['B']);self.assertNotIn('featureVector',raw[0]['models']['B'])
 def test_repeated_snapshot_does_not_replace_primary(self):
  self.archive();record=self.store.records()[0];other=deepcopy(record);other['id']='later';other['primary']=False;r,_,_=joint_report([record,other]);self.assertEqual(r['settled'],1);self.assertEqual(r['quality']['subsequentSnapshots'],1)

class DriftTests(unittest.TestCase):
 def test_stable_synthetic_independent_components(self):
  r=comparison(rows('2026-02-01'),rows());self.assertEqual(r['status'],'Healthy');self.assertTrue(r['enoughIndependentEvidence']);self.assertAlmostEqual(r['intervals']['brier']['difference'],0)
 def test_deteriorating_scores_and_calibration_detected(self):
  r=comparison(rows('2026-02-01',bad=True),rows());self.assertEqual(r['status'],'Drift detected');self.assertGreater(r['intervals']['calibration']['lower'],.05)
 def test_small_or_correlated_evidence_never_healthy_or_strong(self):
  self.assertEqual(comparison(rows()[:5],rows('2026-02-01')[:5])['status'],'Insufficient evidence');r=comparison(rows('2026-02-01',bad=True,shared=True),rows(shared=True));self.assertFalse(r['enoughIndependentEvidence']);self.assertNotEqual(r['status'],'Drift detected');self.assertNotEqual(r['status'],'Healthy');self.assertEqual(r['independentBlocks'],1)
 def test_feature_distribution_shift_is_descriptive_watch(self):
  r=comparison(rows('2026-02-01',role=True),rows());self.assertEqual(r['status'],'Watch');self.assertGreater(r['featureShift']['roleChanged']['psi'],.2)
 def test_archived_frozen_design_vector_shift_is_reported_without_new_inference(self):
  a=rows('2026-02-01');b=rows()
  for r in a:r['features']={'recent minutes':3.0}
  for r in b:r['features']={'recent minutes':-1.0}
  d=comparison(a,b);self.assertEqual(d['status'],'Watch');self.assertGreater(d['featureShift']['Frozen feature: recent minutes']['psi'],.2)
 def test_no_data_and_all_windows_have_explicit_status(self):
  r=windows([],'2026-10-23',{'brier':.1});self.assertEqual(set(r),{'7d','14d','30d','season'});self.assertTrue(all(x['status']=='Insufficient evidence' for x in r.values()));self.assertIsNone(distribution_shift([],[]).get('psi'))
 def test_30_day_window_can_reach_component_floor_not_impossible_two_week_floor(self):
  data=rows('2026-10-03')+rows('2026-11-01',bad=True);r=windows(data,'2026-11-30');self.assertEqual(r['30d']['status'],'Drift detected');self.assertEqual(r['30d']['recent']['dates'],12)

class ReadinessTests(unittest.TestCase):
 def assess(self,d,**kw):return assess('test',d['recent'],d,**kw)
 def test_missing_evidence_stays_insufficient(self):self.assertEqual(self.assess(comparison([],[]))['recommendation'],'Insufficient evidence')
 def test_sufficient_stable_does_not_justify_retraining(self):self.assertEqual(self.assess(comparison(rows('2026-02-01'),rows()))['recommendation'],'Continue collecting')
 def test_material_deterioration_justifies_candidate_only(self):
  r=self.assess(comparison(rows('2026-02-01',bad=True),rows()));self.assertEqual(r['recommendation'],'Candidate retraining justified');self.assertFalse(r['automaticallyRetrained']);self.assertFalse(r['productionReplacementAllowed'])
 def test_integrity_or_backlog_prevents_candidate(self):
  d=comparison(rows('2026-02-01',bad=True),rows());self.assertEqual(self.assess(d,complete=False)['recommendation'],'Insufficient evidence');self.assertEqual(self.assess(d,integrity=False)['recommendation'],'Investigate performance')
 def test_watch_is_investigation_not_candidate(self):self.assertEqual(self.assess(comparison(rows('2026-02-01',role=True),rows()))['recommendation'],'Investigate performance')

class PricingTests(unittest.TestCase):
 def setUp(self):
  from sgp_feedback import CompatibilityStore
  from test_parlay_service import board,game,NOW as at
  self.tmp=TemporaryDirectory();self.path=Path(self.tmp.name);self.now=at;self.store=CompatibilityStore(self.path/'c.db',clock=lambda:at);self.legs=[board(game(),'PTS')['rows'][0],board(game(),'AST')['rows'][0]];self.terms={'stake':25,'boost':30,'funding':'cash','bonusStakeReturned':False}
 def tearDown(self):self.tmp.cleanup()
 def observe(self,**kw):return self.store.record({'requestId':str(uuid.uuid4()),'status':'accepted','observedAt':self.now.isoformat(),'american':300,**kw},self.legs,self.terms)
 def report(self,at=None):
  from model_health_pricing import sportsbook_report
  return sportsbook_report(self.store.path,self.path/'b.db',self.path/'s.db',at or self.now)
 def test_exact_quote_ratio_and_model_ev_missing_without_forecast_not_invented(self):
  self.observe();r=self.report();self.assertEqual(r['validExactQuotes'],1);self.assertAlmostEqual(r['pricingRatio']['median'],4/math.prod(l['decimal'] for l in self.legs));self.assertIsNone(r['quotedEstimates'][0]['modelImpliedExpectedProfit']);self.assertEqual(r['freshExactQuotes'],1)
 def test_rejected_redundant_unknown_and_missing_quotes_distinct(self):
  self.observe(status='rejected',american='');self.observe(status='redundant',addedIndex=1,american='');self.observe(status='unknown',american='');r=self.report();self.assertEqual(r['validExactQuotes'],0);self.assertEqual(r['classifications'],{'unknown':1,'redundant':1,'rejected':1});self.assertEqual(len(r['restrictions']),2)
 def test_stale_quote_preserves_historical_ratio_without_claiming_executable(self):
  self.observe();r=self.report(self.now+timedelta(minutes=20));self.assertEqual(r['validExactQuotes'],1);self.assertEqual(r['freshExactQuotes'],0);self.assertEqual(r['staleOrInvalidQuotes'],1)
 def test_wrong_exact_identity_rejected_by_shared_quote_validator(self):
  e=self.observe()
  with self.store.connect() as db:e['quote']['ticketId']='wrong';db.execute('UPDATE observations SET payload=? WHERE id=?',(json.dumps(e),e['id']))
  self.assertEqual(self.report()['validExactQuotes'],0)
 def test_conflicting_acceptance_cannot_establish_valid_pricing_ratio(self):
  self.observe();self.observe(status='rejected',allLegsAccepted=False,american='');self.assertEqual(self.report()['validExactQuotes'],0)
 def test_superseding_correction_preserves_counts_but_not_old_valid_quote(self):
  a=self.observe();self.observe(status='rejected',allLegsAccepted=False,american='',supersedes=a['id']);r=self.report();self.assertEqual(r['observationCount'],2);self.assertEqual(r['validExactQuotes'],0)

class OperationTests(unittest.TestCase):
 def test_cached_dashboard_never_evaluates_and_failures_survive_restart(self):
  with TemporaryDirectory() as d:
   p=Path(d);h=ModelHealth(p/'f.db',p/'s.db',p/'c.db',p/'b.db');h.write_reports=lambda *a,**k:None
   with patch.object(h,'evaluate',side_effect=RuntimeError('synthetic failure')):h.maintain()
   self.assertIn('synthetic failure',h.cached()['service']['error']);new=ModelHealth(p/'f.db',p/'s.db',p/'c.db',p/'b.db');self.assertIn('synthetic failure',new.cached()['service']['error']['error'])
   with patch.object(new,'evaluate',side_effect=AssertionError('request must not evaluate')):self.assertEqual(new.cached()['status'],'collecting')
 def test_partial_analysis_suppresses_strong_status_in_every_window(self):
  with TemporaryDirectory() as d:
   p=Path(d);h=ModelHealth(p/'f.db',p/'s.db',p/'c.db',p/'b.db')
   mock={k:{'status':'Drift detected','enoughIndependentEvidence':True} for k in ['7d','14d','30d','season']}
   with patch('model_health.windows',side_effect=lambda *a:deepcopy(mock)):r=h.evaluate(NOW,complete=False)
   self.assertTrue(all(w['status']=='Insufficient evidence' and not w['enoughIndependentEvidence'] for v in r['drift'].values() for w in v.values()))
 def test_daily_weekly_reports_immutable_and_restart_idempotent(self):
  with TemporaryDirectory() as d:
   p=Path(d);h=ModelHealth(p/'f.db',p/'s.db',p/'c.db',p/'b.db');h.report_path=p/'reports/model-health';h.report_path.mkdir(parents=True);h.root=p
   at=datetime(2026,10,23,12,tzinfo=timezone.utc);h.write_reports({'synthetic':True},at);before={f.name:f.read_bytes() for f in h.report_path.glob('*.json')};h.write_reports({'synthetic':'changed'},at+timedelta(hours=1));self.assertEqual(before,{f.name:f.read_bytes() for f in h.report_path.glob('*.json')});self.assertEqual(len(before),2)
 def test_scheduler_reuses_existing_worker_only_when_idle_far_from_window(self):
  from test_automated_research import fixture_pipeline,NOW as at
  from research_scheduler import ResearchScheduler
  from types import SimpleNamespace
  with TemporaryDirectory() as d,fixture_pipeline(d) as (state,pipeline,cfg):
   state.release('test-owner');calls=[];m=SimpleNamespace(due=lambda:True,maintain=lambda:calls.append('maintenance'));s=ResearchScheduler(state,pipeline,maintenance=m)
   try:
    s.tick(at);self.assertIsNotNone(s.maintenance_future);s.maintenance_future.result(timeout=2);self.assertEqual(calls,['maintenance'])
   finally:s.stop()
 def test_private_cached_api_and_allowlisted_report_paths(self):
  from http.server import ThreadingHTTPServer
  from types import SimpleNamespace
  import threading,urllib.request,urllib.error,server
  with TemporaryDirectory() as d:
   p=Path(d);h=ModelHealth(p/'f.db',p/'s.db',p/'c.db',p/'b.db');h.store.put('report',{'synthetic':True})
   with patch.object(server,'MODEL_HEALTH',h),patch.object(h,'evaluate',side_effect=AssertionError('No request evaluation')):
    http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start();base='http://127.0.0.1:'+str(http.server_port)
    try:
     with urllib.request.urlopen(base+'/api/version') as version:self.assertTrue(json.load(version)['readOnly'])
     self.assertTrue(json.load(urllib.request.urlopen(base+'/api/model-health'))['report']['synthetic'])
     with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(base+'/api/model-health/report?period=../../etc/passwd')
     self.assertEqual(e.exception.code,404)
     req=urllib.request.Request(base+'/api/model-health',headers={'Host':'untrusted.example'})
     with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(req)
     self.assertEqual(e.exception.code,403)
    finally:http.shutdown();http.server_close();thread.join()
 def test_model_artifacts_optimizer_forecasts_feeds_and_settlement_byte_identical(self):
  # Manual quote entry and the authorized identity-only visual redesign extend the UI.
  # Keep the optimizer, payout functions, models, feeds and settlements pinned.
  before=json.loads((ROOT/'reports/model-health/before/manifest.json').read_text());allowed={'server.py','research_scheduler.py','README.md','web/index.html','web/shadow-validation.html','web/parlay-lab.js','web/sgp-feedback.js','web/exact-lab.css','web/app.js','web/points.js','web/bet-log.js','web/mobile-shell.js','web/mobile-markets.js','web/style.css','web/mobile-betting.css','web/mobile.css','web/shadow-validation.css','web/model-health.html','web/model-health.css'}
  ingestion={k:v for k,v in json.loads((ROOT/'reports/market-coverage-audit/approved-ingestion-hashes.json').read_text()).items() if k in ('points_feed.py','fanline_feed.py','moviodds_feed.py','parlay_service.py','research_markets.py','tests/test_shadow.py','tests/test_expanded_research.py')}
  ingestion['parlay_service.py']=json.loads((ROOT/'reports/automatic-boost-refresh/approved-refresh-hashes.json').read_text())['parlay_service.py']
  ingestion['web_assets.py']=json.loads((ROOT/'reports/deployment-sync/approved-source-hashes.json').read_text())['web_assets.py']
  ingestion.update(json.loads((ROOT/'docs/pregame-intelligence-source-hashes.json').read_text())['sourceHashes'])
  ingestion.update(json.loads((ROOT/'docs/role-monitor-source-hashes.json').read_text())['sourceHashes'])
  ingestion.update(json.loads((ROOT/'docs/data-quality-source-hashes.json').read_text())['sourceHashes'])
  ingestion.update(json.loads((ROOT/'docs/parlay-lab-redesign-source-hashes.json').read_text())['sourceHashes'])
  ingestion.update(json.loads((ROOT/'docs/adaptive-pricing-source-hashes.json').read_text())['sourceHashes'])
  ingestion.update(json.loads((ROOT/'docs/betlog-financial-source-hashes.json').read_text())['sourceHashes'])
  ingestion.update(json.loads((ROOT/'docs/application-stability-source-hashes.json').read_text())['sourceHashes'])
  ingestion.update(json.loads((ROOT/'docs/mobile-performance-source-hashes.json').read_text())['sourceHashes'])
  ingestion.update(json.loads((ROOT/'docs/material3-source-hashes.json').read_text())['sourceHashes'])
  ingestion.update(json.loads((ROOT/'docs/selected-game-timeout-source-hashes.json').read_text())['sourceHashes'])
  ingestion.update(json.loads((ROOT/'docs/github-setup-source-hashes.json').read_text())['sourceHashes'])
  ingestion.update(json.loads((ROOT/'docs/visual-refinement-source-hashes.json').read_text())['sourceHashes'])
  ingestion.update(json.loads((ROOT/'docs/ux-intelligence-source-hashes.json').read_text())['sourceHashes'])
  ingestion.update(json.loads((ROOT/'docs/automatic-pl-source-hashes.json').read_text())['sourceHashes'])
  ingestion.update(json.loads((ROOT/'docs/slate-rollover-source-hashes.json').read_text())['sourceHashes'])
  for p,want in before.items():
   if p=='live_stats.py':
    audit=json.loads((ROOT/'docs/live-sgp-tracker-source-hashes.json').read_text())
    self.assertEqual(digest(ROOT/p),audit['sourceHashes'][p])
    raw=(ROOT/p).read_text();patch=audit['liveMetadataReversal']
    self.assertEqual(raw.count(patch['addedText']),1);raw=raw.replace(patch['addedText'],patch['priorText'],1)
    self.assertEqual(hashlib.sha256(raw.encode()).hexdigest(),want);continue
   if p not in allowed:self.assertEqual(hashlib.sha256(before_compact_player_rows(p,(ROOT/p).read_bytes())).hexdigest(),ingestion.get(p,want),p)
