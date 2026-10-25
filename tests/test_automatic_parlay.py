import unittest,tempfile,copy,shutil,json,threading,time,urllib.request,urllib.error
from pathlib import Path
from datetime import timedelta
from automatic_parlay import AutomaticParlay,IdleMaintenance,config,engine
from parlay_service import ParlayService
from sgp_feedback import CompatibilityStore
from test_parlay_service import NOW,game,board
class AutomaticTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.now=NOW;self.games=[game(1),game(2)];self.schedule={'date':'2026-10-23','season':'2026-27','fetchedAt':NOW.isoformat(),'games':self.games};self.priors={};self.calls=[]
  for book in ('fanduel','bet365'):
   self.priors[book]={(g['id'],m):[{**board(g,m,book),'sourceProvider':'fanlinewire'}] for g in self.games for m in ('PTS','REB','AST','FG3M')}
  def forbidden(*a):raise AssertionError('No adapter calls or forecasts allowed')
  self.parlay=ParlayService(lambda:self.schedule,forbidden,lambda day,book:copy.deepcopy(self.priors[book]),lambda:shutil.which('node'),evidence_loader=lambda b,g:self.compat.list(b,g))
  self.compat=CompatibilityStore(self.root/'compat.db',clock=lambda:self.now)
  def solve(rows,c,node,remaining):self.calls.append((c['book'],c['gameId']));return engine(rows,c,node,remaining)
  self.service=AutomaticParlay(self.parlay,self.root/'auto.db',lambda:self.schedule,self.compat,clock=lambda:self.now,solver=solve)
 def test_defaults_soft_targets_variable_counts_and_both_books(self):
  for book in ('fanduel','bet365'):
   self.service.select(book);self.service.maintain();r=self.service.report(book);self.assertEqual(len(r['run']['games']),2);self.assertIsNotNone(r['run']['primary']);self.assertFalse(r['stale']);self.assertTrue(all(l['book']==book for l in r['run']['primary']['legs']));self.assertEqual(len({l['gameId'] for l in r['run']['primary']['legs']}),1);self.assertIsNone(r['settings']['hardMinHit'])
 def test_opening_report_never_searches_and_deterministic_unaffected_cache(self):
  self.assertIsNone(self.service.report('fanduel')['run']);self.assertEqual(self.calls,[]);self.service.maintain();self.assertEqual(len(self.calls),2);self.service.report('fanduel');self.service.maintain();self.assertEqual(len(self.calls),2)
  self.priors['fanduel'][(game(1)['id'],'PTS')][0]['rows'][0]['american']=-150;self.service.maintain();self.assertEqual(len(self.calls),3);self.assertEqual(self.calls[-1][1],game(1)['id']);self.assertTrue(self.service.report('fanduel')['run']['games'][1]['reused'])
 def test_same_prices_new_check_does_not_search_again(self):
  self.service.maintain();n=len(self.calls)
  for bs in self.priors['fanduel'].values():
   bs[0]['pricesAt']=(NOW+timedelta(seconds=10)).isoformat()
   for r in bs[0]['rows']:r['checkedAt']=(NOW+timedelta(seconds=10)).isoformat()
  self.service.maintain();self.assertEqual(len(self.calls),n)
 def test_settings_persist_and_mark_previous_run_stale(self):
  self.service.maintain();old=self.service.report('fanduel')['run']['id'];self.service.save('fanduel',{'returnGoal':100000,'preferredHit':90});self.assertTrue(self.service.report('fanduel')['stale']);self.service.maintain();r=self.service.report('fanduel');self.assertNotEqual(r['run']['id'],old);self.assertIsNotNone(r['run']['primary']);self.assertFalse(r['run']['primary']['targetMet']);self.assertEqual(AutomaticParlay(self.parlay,self.service.path,lambda:self.schedule,self.compat).settings('fanduel')['returnGoal'],100000)
 def test_fresh_copy_rejects_changed_price_started_game_and_compatibility(self):
  self.service.maintain();r=self.service.report('fanduel')['run'];t=r['primary'];v=self.service.verify(r['id'],t['id']);self.assertEqual(v['settings']['legCount'],len(t['legs']));l=t['legs'][0];self.priors['fanduel'][(l['gameId'],l['metric'])][0]['rows'][0]['american']=-125
  with self.assertRaisesRegex(ValueError,'changed'):self.service.verify(r['id'],t['id'])
  self.games[0]['status']=2;self.games[1]['status']=2
  with self.assertRaisesRegex(ValueError,'pregame'):self.service.verify(r['id'],t['id'])
 def test_guard_priority_and_atomic_publication(self):
  self.service.maintain();old=self.service.report('fanduel')['run']['id'];self.service.save('fanduel',{'returnGoal':400});self.service.guard=lambda:'collection active';self.service.maintain();self.assertEqual(self.service.report('fanduel')['run']['id'],old);self.assertFalse(self.service.active)
 def test_no_valid_three_leg_no_games_and_incomplete_categories(self):
  self.priors['fanduel']={};self.service.maintain();self.assertIsNone(self.service.report('fanduel')['run']['primary']);self.assertEqual(len(self.service.report('fanduel')['run']['games']),2)
  self.games.clear();self.service.maintain();self.assertEqual(self.service.report('fanduel')['run']['games'],[])
 def test_newest_failed_market_never_restores_older_ready(self):
  self.service.maintain();self.priors['fanduel'][(game(1)['id'],'PTS')].append({**board(game(1),'PTS'),'status':'error','finishedAt':NOW.timestamp()+1});self.service.maintain();g=self.service.report('fanduel')['run']['games'][0];self.assertEqual(g['coverage'][0]['rows'],0)
 def test_locked_game_and_cross_book_isolation(self):
  l=self.priors['fanduel'][(game(1)['id'],'PTS')][0]['rows'][0];self.service.save('fanduel',{'lockedLegs':[l]});self.service.maintain();r=self.service.report('fanduel')['run'];self.assertEqual(len(r['games']),1);self.assertIn(l['id'],[x['id'] for x in r['primary']['legs']]);self.assertRaises(ValueError,self.service.save,'bet365',{'lockedLegs':[l]})
 def test_readiness_failure_preserves_completed_cache(self):
  self.service.maintain();old=self.service.report('fanduel')['run']['id'];self.schedule['stale']=True;self.service.maintain();self.assertEqual(self.service.report('fanduel')['run']['id'],old);self.assertIn('schedule',self.service.last_error)
 def test_settings_validation(self):
  for c in [{'minLegs':2},{'maxLegs':9},{'minLegs':8,'maxLegs':3},{'hardMinHit':True},{'targetStrength':-1},{'unknown':1},{'maxRuntimeMs':30001},{'stake':float('nan')}]:self.assertRaises(ValueError,config,c)
 def test_composed_maintenance_runs_existing_work_first(self):
  events=[]
  class M:
   def due(self):return True
   def maintain(self):events.append(self.name)
  old=M();old.name='model-health';new=M();new.name='automatic';m=IdleMaintenance(old,new);self.assertTrue(m.due());m.maintain();self.assertEqual(events,['model-health','automatic'])
 def test_quote_and_feedback_preserve_exact_ticket_terms(self):
  from sgp_pricing_intelligence import quick_quote
  import uuid
  self.service.maintain();r=self.service.report('fanduel')['run'];t=r['primary'];q=quick_quote({'jobId':r['id'],'ticketId':t['id'],'requestId':str(uuid.uuid4()),'american':775,'allLegsAccepted':True},self.compat,self.service,clock=lambda:self.now);self.assertEqual(q['observation']['book'],'fanduel');self.assertEqual(q['observation']['gameId'],t['legs'][0]['gameId']);self.assertEqual(q['observation']['quote']['american'],775)

class AutomaticBatchTests(unittest.TestCase):
 setUp=AutomaticTests.setUp
 def test_batch_matches_per_game_and_reuses_single_process(self):
  self.service.maintain();before=self.service.report('fanduel')['run']['primary'];self.service.path=self.root/'batch.db'
  other=AutomaticParlay(self.parlay,self.root/'batch-new.db',lambda:self.schedule,self.compat,clock=lambda:self.now)
  other.maintain();after=other.report('fanduel')['run'];self.assertIsNone(other.last_error);self.assertEqual(before['id'],after['primary']['id']);self.assertEqual(len(after['games']),2);self.assertTrue(all(g['result']['search']['proven'] for g in after['games']))
 def test_large_native_shaped_worker_output_is_fully_drained(self):
  for boards in self.priors['fanduel'].values():
   for row in boards[0]['rows']:row['auditFixturePadding']='synthetic-output-boundary-fixture '*1500
  auto=AutomaticParlay(self.parlay,self.root/'large-batch.db',lambda:self.schedule,self.compat,clock=lambda:self.now)
  auto.maintain();r=auto.report('fanduel');self.assertIsNone(auto.last_error);self.assertTrue(r['run']['primary']);self.assertEqual(len(r['run']['games']),2);self.assertTrue(all(g['result']['primary'] for g in r['run']['games']))

class AutomaticHttpTests(unittest.TestCase):
 setUp=AutomaticTests.setUp
 def test_private_readonly_cache_and_explicit_settings_endpoints(self):
  from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
  from types import SimpleNamespace
  from automatic_http import attach_automatic
  class Base(BaseHTTPRequestHandler):
   def send_json(self,value,status=200):
    raw=json.dumps(value).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
   def do_GET(self):self.send_json({'old':True})
   def do_POST(self):self.send_json({'old':True})
   def log_message(self,*a):pass
  research=SimpleNamespace(schedule=self.schedule,maintenance=None,active_id=None,health={'nextWindow':None},state=SimpleNamespace(owns=lambda _:True),owner='fixture',pipeline=SimpleNamespace(shadow=None))
  handler=attach_automatic(Base,self.parlay,self.root,research);handler.automatic.clock=lambda:self.now;self.parlay.evidence=handler.automatic.compatibility.list
  http=ThreadingHTTPServer(('127.0.0.1',0),handler);threading.Thread(target=http.serve_forever,daemon=True).start();self.addCleanup(http.server_close);self.addCleanup(http.shutdown);url='http://127.0.0.1:'+str(http.server_port)
  with urllib.request.urlopen(url+'/api/parlay/automatic?book=fanduel') as r:self.assertIsNone(json.load(r)['run'])
  self.assertFalse(handler.automatic.active);self.assertIsInstance(research.maintenance,IdleMaintenance)
  for path,headers,body,status in [('/api/parlay/automatic/select',{'Content-Type':'application/json','Origin':'https://evil.invalid'},b'{"book":"fanduel"}',403),('/api/parlay/automatic/settings',{'Content-Type':'text/plain'},b'{}',415),('/api/parlay/automatic/select',{'Content-Type':'application/json'},b'{"book":"other"}',400)]:
   with self.assertRaises(urllib.error.HTTPError) as c:urllib.request.urlopen(urllib.request.Request(url+path,data=body,headers=headers))
   self.assertEqual(c.exception.code,status);c.exception.close()
  with urllib.request.urlopen(urllib.request.Request(url+'/api/parlay/automatic/settings',data=json.dumps({'book':'fanduel','settings':{'returnGoal':125}}).encode(),headers={'Content-Type':'application/json'})) as r:self.assertEqual(json.load(r)['settings']['returnGoal'],125)
  self.assertFalse(handler.automatic.active)
  with urllib.request.urlopen(url+'/old') as r:self.assertTrue(json.load(r)['old'])

class ModelContextCacheTests(unittest.TestCase):
 setUp=AutomaticTests.setUp
 def test_selected_historical_season_does_not_hide_current_bayesian_estimates(self):
  for boards in self.priors['fanduel'].values():
   boards[0]['season']='2025-26'
   for row in boards[0]['rows']:row['recommendation']['currentSeason']='2026-27'
  self.service.maintain();self.assertIsNotNone(self.service.report('fanduel')['run']['primary'])
  for boards in self.priors['fanduel'].values():
   for row in boards[0]['rows']:row['recommendation']['currentSeason']='2025-26'
  self.service.maintain();self.assertIsNone(self.service.report('fanduel')['run']['primary'])

class ConfiguredPromotionCopyTests(unittest.TestCase):
 setUp=AutomaticTests.setUp
 def test_actual_quote_required_caps_preserved_and_changed_terms_block_copy(self):
  from boost_store import BoostStore
  from sgp_pricing_intelligence import quick_quote
  import uuid
  self.service.boost=BoostStore(self.root/'boost.db',clock=lambda:self.now)
  p=self.service.boost.save({'book':'fanduel','label':'Synthetic integration offer','boostPercent':50,'maxStake':25,'bonusCap':10,'minOdds':3,'maxOdds':None,'minLegs':3,'maxLegs':4,'markets':['PTS','REB','AST','FG3M'],'dates':['2026-10-23'],'expiresAt':'2026-10-24T04:00:00Z','maxUses':1,'remainingUses':1,'status':'available','confirmed':True,'stake':25,'returnGoal':200,'legCounts':[3,4]})
  self.service.save('fanduel',{'promotionId':p['id']});self.service.maintain();run=self.service.report('fanduel')['run'];t=run['primary'];self.assertIsNotNone(t)
  with self.assertRaisesRegex(ValueError,'checked exact-ticket'):self.service.verify(run['id'],t['id'])
  quick_quote({'jobId':run['id'],'ticketId':t['id'],'requestId':str(uuid.uuid4()),'american':775,'allLegsAccepted':True},self.compat,self.service,clock=lambda:self.now)
  verified=self.service.verify(run['id'],t['id']);self.assertEqual(verified['settings']['bonusCap'],10);self.assertEqual(verified['settings']['actualQuote'],'775');self.assertEqual(verified['settings']['boost'],50)
  p['minOdds']=4;self.service.boost.save(p)
  with self.assertRaisesRegex(ValueError,'terms changed'):self.service.verify(run['id'],t['id'])
