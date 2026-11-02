import copy,json,tempfile,threading,time,unittest,uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from test_selected_game_lab import SelectedLabTests
from test_slate_boost import ServiceTests
from test_bet_accounting import ticket
from test_betlog import draft,final_game,GAME,NOW
from betlog import BetStore,grade_ticket
from bet_accounting import summarize
from workflow_http import WorkflowDiagnostics

class LabRecovery(unittest.TestCase):
 setUp=SelectedLabTests.setUp
 def test_cached_analysis_does_not_wait_on_occupied_research_executor(self):
  from concurrent.futures import ThreadPoolExecutor
  block=threading.Event();background=ThreadPoolExecutor(1);interactive=ThreadPoolExecutor(1)
  self.addCleanup(background.shutdown);self.addCleanup(interactive.shutdown);self.addCleanup(block.set)
  background.submit(lambda:block.wait(4));self.lab.dispatch=interactive.submit;self.lab.cache_only=True
  self.lab.select('fanduel',self.games[0]['id']);self.lab.future.result(4)
  r=self.lab.report('fanduel',self.games[0]['id']);self.assertTrue(r['run']);self.assertEqual(r['progress']['outcome'],'ready');self.assertEqual(self.scans,[])
 def test_missing_markets_terminal_no_provider_calls(self):
  self.priors['fanduel']={};self.lab.cache_only=True;self.lab.select('fanduel',self.games[0]['id']);self.lab.maintain()
  r=self.lab.report('fanduel',self.games[0]['id']);self.assertEqual(r['progress']['outcome'],'incomplete-markets');self.assertTrue(r['progress']['terminal']);self.assertEqual(self.scans,[])
 def test_queue_deadline_and_explicit_retry(self):
  self.lab.select('fanduel',self.games[0]['id']);self.lab.requests[('fanduel',self.games[0]['id'])]['queuedAt']=time.monotonic()-46;self.lab.maintain();self.assertEqual(self.lab.progress['status'],'timed-out')
  self.lab.select('fanduel',self.games[0]['id']);self.lab.maintain();self.assertEqual(self.lab.progress['outcome'],'ready')
 def test_worker_error_and_timeout_are_terminal(self):
  for error,status in [(RuntimeError('fixture worker failed'),'failed'),(TimeoutError('fixture time limit'),'timed-out')]:
   with self.subTest(error=error),patch('selected_game_worker.solve',side_effect=error):
    self.lab.select('fanduel',self.games[0]['id']);self.lab.maintain();self.assertEqual(self.lab.progress['status'],status);self.assertIn('fixture',self.lab.progress['message'])
 def test_duplicate_pending_requests_coalesce(self):
  tasks=[]
  class Pending:
   def done(self):return False
  self.lab.dispatch=lambda f:(tasks.append(f) or Pending())
  for _ in range(20):self.lab.select('fanduel',self.games[0]['id'])
  self.assertEqual(len(tasks),1)

class BoostRecovery(unittest.TestCase):
 setUp=ServiceTests.setUp
 add=ServiceTests.add
 def test_no_promotion_and_no_candidate_are_terminal(self):
  s=self.service;self.assertEqual(s.update_status('fanduel',[],[])['terminalState'],'promotion-unavailable')
  p=self.add();e={'promotionId':p['id'],'promotionVersion':p['version'],'leaderGameId':None,'status':'no-candidate','entries':[]}
  s.active=True;s.started=time.monotonic();s.health={'status':'evaluating','phase':'search','book':'fanduel'}
  self.assertEqual(s.update_status('fanduel',[p],[e])['terminalState'],'no-opportunity')
 def test_initial_stall_timeout_and_failed_worker(self):
  s=self.service;p=self.add();s.status_started=time.monotonic()-101
  self.assertEqual(s.update_status('fanduel',[p],[])['terminalState'],'timed-out')
  s.health={'status':'retry','error':'fixture subprocess failed'}
  self.assertIn('fixture subprocess',s.update_status('fanduel',[p],[])['message'])
 def test_ready_and_missing_prices(self):
  s=self.service;p=self.add();e={'promotionId':p['id'],'promotionVersion':p['version'],'leaderGameId':'game','status':'ready','entries':[]}
  self.assertEqual(s.update_status('fanduel',[p],[e])['terminalState'],'ready')
  s.market_state[('2026-10-23','fanduel','game','PTS')]={'kind':'prices','detail':'No provider match'}
  r=s.update_status('fanduel',[p],[]);self.assertEqual(r['terminalState'],'incomplete-markets');self.assertIn('No provider match',r['message'])

class CashRecovery(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.store=BetStore(Path(self.tmp.name)/'bets.db')
 def wager(self):
  t=self.store.create(draft());self.store.save_result(t['id'],grade_ticket(t,{GAME:final_game()},NOW));return self.store.list()[0]
 def data(self,t,**kw):
  r={'id':t['id'],'status':'won','returned':'120.00','expectedStatus':'won','expectedRevision':0,**kw};return {'confirmed':True,'requestId':str(uuid.uuid4()),'records':[r]}
 def test_pending_is_not_a_cash_settlement_due(self):
  s=summarize([ticket(),ticket('pending',None,id='pending')]);self.assertEqual(s['unconfirmedFinalTickets'],1);self.assertEqual(s['unconfirmedPendingTickets'],1);self.assertIsNone(s['realizedNetCents'])
  s=summarize([ticket(manual=True),ticket('pending',None,id='pending')]);self.assertTrue(s['settledReconciled']);self.assertEqual(s['realizedNetCents'],17500)
 def test_explicit_confirmation_idempotent_and_original_preserved(self):
  t=self.wager();body=self.data(t);result=self.store.reconcile_many(body);self.assertEqual(result['confirmed'],1)
  with self.store.connect() as db:events=db.execute('select count(*) from bet_events').fetchone()[0]
  self.assertTrue(self.store.reconcile_many(body)['idempotent'])
  with self.store.connect() as db:self.assertEqual(events,db.execute('select count(*) from bet_events').fetchone()[0])
  saved=self.store.list()[0];self.assertEqual(saved['legs'],t['legs']);self.assertEqual(saved['accounting']['actualReturnedCents'],12000)
  with self.store.connect() as db:e=json.loads(db.execute("select details from bet_events where kind='manual_settlement'").fetchone()[0]);self.assertEqual(e['previousSettlement'],t['settlement'])
 def test_atomic_stale_or_unknown_rows_cannot_partially_confirm(self):
  t=self.wager();body=self.data(t);body['records'].append({**body['records'][0],'id':str(uuid.uuid4())})
  self.assertRaises(ValueError,self.store.reconcile_many,body);self.assertFalse(self.store.list()[0]['accounting']['confirmed'])
  for patchvalue in ({'expectedRevision':True},{'returned':''},{'expectedStatus':'lost'}):
   self.assertRaises(ValueError,self.store.reconcile_many,self.data(t,**patchvalue))
 def test_no_automatic_confirmation_of_pending_or_research(self):
  t=self.store.create(draft());body=self.data(t,expectedStatus='pending');self.assertRaises(ValueError,self.store.reconcile_many,body)
  t=self.wager();body=self.data(t);body['confirmed']=False;self.assertRaises(ValueError,self.store.reconcile_many,body)

class DiagnosticsTests(unittest.TestCase):
 def test_bounded_metadata_only(self):
  d=WorkflowDiagnostics()
  with patch('builtins.print'):
   for i in range(150):d.record('/api/example?ticket=private',503,2200,str(i),'stage failed')
  r=d.report();self.assertEqual(len(r['events']),100);self.assertNotIn('private',json.dumps(r));self.assertEqual(r['endpoints']['/api/example']['failures'],150)

class LatestMarkets(unittest.TestCase):
 def test_selected_game_read_is_bounded_by_current_runs_and_preserves_latest(self):
  import sqlite3
  from market_snapshot_reader import research_boards
  with sqlite3.connect(':memory:') as db:
   db.executescript('''CREATE TABLE research_runs(id TEXT PRIMARY KEY,slate TEXT);
    CREATE TABLE research_scans(run_id TEXT,game_id TEXT,book TEXT,metric TEXT,checked_at TEXT,payload TEXT,
     PRIMARY KEY(run_id,game_id,book,metric));''')
   db.executemany('INSERT INTO research_runs VALUES(?,?)',[('archive','2026-10-24'),('first','2026-10-25'),('last','2026-10-25')])
   db.executemany('INSERT INTO research_scans VALUES(?,?,?,?,?,?)',
    [('archive',str(i),'fanduel','PTS','2026-10-24T12:00','archived') for i in range(10000)])
   db.executemany('INSERT INTO research_scans VALUES(?,?,?,?,?,?)',[
    ('first','target','fanduel','PTS','2026-10-25T12:00','old-ready'),
    ('last','target','fanduel','PTS','2026-10-25T13:00','withdrawn'),
    ('last','target','fanduel','REB','2026-10-25T13:00','ready'),
    ('last','target','bet365','PTS','2026-10-25T14:00','other-book'),
    ('last','other','fanduel','PTS','2026-10-25T14:00','other-game')])
   steps=[]
   # An indexed selected-game read must not visit the ten thousand archived
   # rows. A VM instruction budget is stable across fast and slow test hosts.
   def budget():steps.append(1);return len(steps)>50
   db.set_progress_handler(budget,100)
   self.assertEqual([r[0] for r in research_boards(db,'2026-10-25','fanduel','target')],['withdrawn','ready'])
   db.set_progress_handler(None,0)
   self.assertEqual([r[0] for r in research_boards(db,'2026-10-25','fanduel')],['other-game','withdrawn','ready'])
   self.assertEqual(research_boards(db,'2026-10-25','fanduel','missing'),[])
   self.assertEqual(db.execute('SELECT count(*) FROM research_scans').fetchone()[0],10005)
 def test_latest_read_never_resurrects_older_valid_offer(self):
  import sqlite3
  from market_snapshot_reader import research_boards
  with sqlite3.connect(':memory:') as db:
   db.executescript('CREATE TABLE research_runs(id,slate);CREATE TABLE research_scans(run_id,game_id,book,metric,checked_at,payload);')
   db.executemany('INSERT INTO research_runs VALUES(?,?)',[('old','2026-10-25'),('new','2026-10-25'),('other','2026-10-24')])
   db.executemany('INSERT INTO research_scans VALUES(?,?,?,?,?,?)',[(r,g,b,m,t,json.dumps({'status':s})) for r,g,b,m,t,s in [('old','1','fanduel','PTS','2026-10-25T12:00','ready'),('new','1','fanduel','PTS','2026-10-25T13:00','withdrawn'),('new','1','bet365','PTS','2026-10-25T13:00','ready'),('old','1','fanduel','REB','2026-10-25T12:00','ready'),('other','2','fanduel','PTS','2026-10-26T12:00','ready')]])
   rows=research_boards(db,'2026-10-25','fanduel');self.assertEqual([json.loads(r[0])['status'] for r in rows],['withdrawn','ready'])
 def test_no_candidate_boost_report_does_not_reload_all_market_histories(self):
  f=ServiceTests();f.setUp()
  try:
   p=f.add(returnGoal=1e6);f.service.tick()
   with patch.object(f.service,'priors',side_effect=AssertionError('Unnecessary history load')):r=f.service.report()
   self.assertEqual(r['updates']['fanduel']['terminalState'],'no-opportunity')
  finally:f.doCleanups()

class SourceScopeTests(unittest.TestCase):
 def test_frozen_models_and_exact_reversals(self):
  import hashlib
  root=Path(__file__).resolve().parents[1];a=json.loads((root/'docs/application-stability-source-hashes.json').read_text())
  frozen=json.loads((root/'deploy/artifacts.json').read_text())['frozenFiles'];self.assertEqual(a['preservedFrozen'],frozen)
  self.assertFalse(set(frozen)&set(a['sourceHashes']))
  for p,h in frozen.items():self.assertEqual(hashlib.sha256((root/p).read_bytes()).hexdigest(),h,p)
  from stability_audit_guard import before_stability
  for p,h in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_stability(p,(root/p).read_bytes())).hexdigest(),h,p)

class AssetCacheTests(unittest.TestCase):
 def test_graph_hash_reused_and_dependency_edits_invalidate_immediately(self):
  from web_assets import cached_asset_revision,asset_revision
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);file=root/'module.mjs';file.write_text('export const x=1;')
   with patch('web_assets.asset_revision',wraps=asset_revision) as digest:
    a=cached_asset_revision(root);self.assertEqual(a,cached_asset_revision(root));self.assertEqual(digest.call_count,1)
    file.write_text('export const x=2;');b=cached_asset_revision(root);self.assertNotEqual(a,b);self.assertEqual(b,asset_revision(root));self.assertEqual(digest.call_count,2)

class WorkerMetadataTests(unittest.TestCase):
 def test_advisor_failure_diagnostics_do_not_include_ticket_payload(self):
  from workflow_http import advisor_state
  from types import SimpleNamespace
  service=SimpleNamespace(lock=threading.RLock(),active=None,jobs={'1':{'id':'1','status':'error','phase':'complete','error':'Worker failed','snapshot':{'private':'ticket'}}})
  r=advisor_state(service);self.assertEqual(r['jobs'][0]['error'],'Worker failed');self.assertNotIn('snapshot',json.dumps(r));self.assertNotIn('private',json.dumps(r))
