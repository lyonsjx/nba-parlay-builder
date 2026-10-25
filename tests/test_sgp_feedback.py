import copy,json,tempfile,unittest,uuid,threading
from pathlib import Path
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
import test_parlay_service as fixture
from test_parlay_service import NOW,board,game
from sgp_feedback import CompatibilityStore,ticket_id

class FeedbackTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.store=CompatibilityStore(Path(self.tmp.name)/'compatibility.sqlite3',clock=lambda:NOW);self.legs=[board(game(),'PTS')['rows'][0],board(game(),'AST')['rows'][0],board(game(),'REB')['rows'][0]];self.settings={'book':'fanduel','stake':25,'boost':30,'funding':'cash','bonusStakeReturned':False}
 def tearDown(self):self.tmp.cleanup()
 def data(self,**extra):return {'requestId':str(uuid.uuid4()),'status':'accepted','observedAt':NOW.isoformat(),'american':'+775','scope':'ticket',**extra}
 def test_append_only_schema_idempotency_quote_identity_and_provenance(self):
  d=self.data();r=self.store.record(d,self.legs,self.settings);self.assertEqual(self.store.record(d,self.legs,self.settings),r);self.assertEqual(len(self.store.list('fanduel',game()['id'])),1);self.assertEqual(r['quote']['ticketId'],ticket_id(self.legs));self.assertEqual(r['quote']['terms']['boost'],30);self.assertEqual(r['sourceType'],'user-observation');self.assertNotIn('recommendation',r['legs'][0]);self.assertEqual(r['observedAt'],NOW.isoformat())
  with self.store.connect() as db:self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],1);self.assertEqual(db.execute("SELECT count(*) FROM sqlite_master WHERE name='forecasts'").fetchone()[0],0)
  d['status']='rejected';d['allLegsAccepted']=False
  with self.assertRaises(ValueError):self.store.record(d,self.legs,self.settings)
 def test_rejected_quote_never_claims_all_legs_accepted(self):
  r=self.store.record(self.data(status='rejected'),self.legs,self.settings);self.assertFalse(r['quote']['allLegsAccepted'])
  with self.assertRaises(ValueError):self.store.record(self.data(status='rejected',allLegsAccepted=True),self.legs,self.settings)
 def test_explicit_pair_scope_does_not_attach_parent_ticket_quote(self):
  r=self.store.record(self.data(scope='pair',indices=[0,2],pairExplicit=True,american='+200'),self.legs,self.settings);self.assertEqual(len(r['legs']),2);self.assertNotEqual(r['ticketId'],ticket_id(self.legs));self.assertEqual(r['quote']['ticketId'],ticket_id([self.legs[0],self.legs[2]]))
  with self.assertRaises(ValueError):self.store.record(self.data(scope='pair',indices=[0,1]),self.legs,self.settings)
 def test_redundant_observation_identifies_added_leg_and_smaller_exact_quote(self):
  r=self.store.record(self.data(status='redundant',addedIndex=1,baseAmerican=775),self.legs,self.settings);self.assertEqual(len(r['baseQuote']['legs']),2);self.assertTrue(r['baseQuote']['allLegsAccepted']);self.assertFalse(r['quote']['allLegsAccepted']);self.assertIsNotNone(r['addedKey'])
  with self.assertRaises(ValueError):self.store.record(self.data(status='redundant'),self.legs,self.settings)
 def test_conflicts_and_corrections_are_preserved_with_no_generalized_rules(self):
  a=self.store.record(self.data(status='rejected'),self.legs,self.settings);b=self.store.record(self.data(status='accepted',supersedes=a['id']),self.legs,self.settings);self.assertEqual(len(self.store.list('fanduel',game()['id'])),2);self.assertEqual(b['supersedes'],a['id']);self.assertTrue(all(not p['inferredRule'] for p in self.store.patterns()))
  with self.assertRaises(ValueError):self.store.record(self.data(scope='pair',indices=[0,1],pairExplicit=True,supersedes=a['id']),self.legs,self.settings)
 def test_invalid_untrusted_fields_dates_and_identity_fail_without_insert(self):
  for changes in [{'sourceType':'sportsbook-response'},{'observedAt':(NOW+timedelta(minutes=3)).isoformat()},{'observedAt':(NOW-timedelta(days=31)).isoformat()},{'observedAt':'bad'},{'scope':'pair','indices':[0,0],'pairExplicit':True},{'american':True},{'american':'1e100'},{'status':'unknown','allLegsAccepted':True},{'baseAmerican':775},{'notes':'x'*1001}]:
   with self.assertRaises((ValueError,TypeError)):self.store.record(self.data(**changes),self.legs,self.settings)
  self.assertEqual(self.store.list('fanduel',game()['id']),[])
 def test_concurrent_retries_write_one_observation(self):
  d=self.data()
  with ThreadPoolExecutor(max_workers=2) as p:ids=list(p.map(lambda _:self.store.record(d,self.legs,self.settings)['id'],range(2)))
  self.assertEqual(ids[0],ids[1]);self.assertEqual(len(self.store.list('fanduel',game()['id'])),1)
 def test_quote_provenance_is_added_only_to_new_journal_entries(self):
  from duplicate_bets import GuardedJournalStore
  from test_duplicate_bets import DuplicateTests
  d=DuplicateTests().data();d['quoteObservation']={'book':'fanduel','ticketId':ticket_id(d['legs']),'american':775,'observedAt':NOW.isoformat(),'sourceType':'user-observation','terms':self.settings,'allLegsAccepted':True}
  journal=GuardedJournalStore(Path(self.tmp.name)/'journal.sqlite3');r=journal.create(d);self.assertEqual(r['quoteObservation']['observedAt'],NOW.isoformat());self.assertEqual(r['potentialReturn'],218.75)
 def test_private_feedback_and_read_api_with_real_database(self):
  from http.server import ThreadingHTTPServer
  from unittest.mock import patch
  from types import SimpleNamespace
  import server,urllib.request,urllib.error
  fake=SimpleNamespace(generated=lambda id,t:(dict(id=t,legs=self.legs),self.settings))
  with patch.object(server,'COMPATIBILITY',self.store),patch.object(server,'PARLAY',fake):
   http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start();base='http://127.0.0.1:'+str(http.server_port)
   try:
    d=self.data(jobId=str(uuid.uuid4()),ticketId=ticket_id(self.legs));req=urllib.request.Request(base+'/api/parlay/feedback',data=json.dumps(d).encode(),headers={'Content-Type':'application/json','Origin':base});response=json.load(urllib.request.urlopen(req));self.assertEqual(response['observation']['sourceType'],'user-observation');self.assertEqual(len(json.load(urllib.request.urlopen(base+'/api/parlay/compatibility?book=fanduel&game='+game()['id']))['evidence']),1)
    req.headers['Origin']='https://untrusted.example'
    with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(req)
    self.assertEqual(e.exception.code,403)
   finally:http.shutdown();http.server_close();thread.join()

class IntegrationTests(unittest.TestCase):
 setup=fixture.DiscoveryTests.setup
 wait=fixture.DiscoveryTests.wait
 def test_new_exact_rejection_is_enforced_on_generation_and_copy(self):
  with tempfile.TemporaryDirectory() as folder:
   store=CompatibilityStore(Path(folder)/'evidence.sqlite3',clock=lambda:NOW);self.setup(evidence_loader=store.list);c={'gameId':game(1)['id'],'legCount':2,'returnGoal':50};out=self.wait(self.service.submit(c));t,settings=self.service.generated(out['id'],out['result']['primary']['id']);store.record({'requestId':str(uuid.uuid4()),'status':'rejected','observedAt':NOW.isoformat()},t['legs'],settings)
   with self.assertRaisesRegex(ValueError,'restriction'):self.service.verify(out['id'],t['id'])
   new=self.wait(self.service.submit(c));self.assertIsNotNone(new['result']['primary']);self.assertNotEqual(new['result']['primary']['id'],t['id']);self.assertTrue(new['result']['search']['provenOptimal'])
 def test_feedback_arriving_during_search_invalidates_the_snapshot(self):
  from parlay_service import node_optimize
  with tempfile.TemporaryDirectory() as folder:
   store=CompatibilityStore(Path(folder)/'evidence.sqlite3',clock=lambda:NOW)
   def solve(payload,node):
    r=node_optimize(payload,node)
    if r.get('primary'):store.record({'requestId':str(uuid.uuid4()),'status':'rejected','observedAt':NOW.isoformat()},r['primary']['legs'],payload)
    return r
   self.setup(evidence_loader=store.list,optimizer=solve);out=self.wait(self.service.submit({'gameId':game(1)['id'],'legCount':2,'returnGoal':50}));self.assertEqual(out['result']['status'],'compatibility-changed');self.assertIsNone(out['result']['primary']);self.assertFalse(out['result']['search']['provenOptimal'])
