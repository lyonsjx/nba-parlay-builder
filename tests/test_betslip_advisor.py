import copy,json,shutil,tempfile,time,unittest
from datetime import timedelta
from pathlib import Path
from betslip_advisor import AdvisorService,validate_request,run_engine,discovery_only,digest,advisor_board_verified
from recommendations import model_context
from parlay_service import ParlayService
from test_parlay_service import NOW,game,board
from matchups import tonight_date

class AdvisorTests(unittest.TestCase):
 def test_repair_scope_preserves_prior_source_and_rejects_unreviewed_drift(self):
  import hashlib
  from advisor_context_audit_guard import before_advisor_context
  root=Path(__file__).resolve().parents[1];audit=json.loads((root/'docs/advisor-context-source-hashes.json').read_text())
  for path,want in audit['priorHashes'].items():
   self.assertEqual(hashlib.sha256(before_advisor_context(path,(root/path).read_bytes())).hexdigest(),want,path)
   with self.assertRaises(AssertionError):before_advisor_context(path,(root/path).read_bytes()+b'\n# unreviewed drift')
  for path,want in audit['preservedFrozen'].items():self.assertEqual(hashlib.sha256((root/path).read_bytes()).hexdigest(),want,path)
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.now=NOW;self.g=game(1);self.calls=[];self.priors={};self.mode={}
  def scan(g,m,day,season,kind,book,cfg,cancel):
   self.calls.append((g['id'],m,book));b=board(g,m,book);b['finishedAt']=NOW.timestamp();b['rows'][0]['recommendation'].update(version='season-blend-v1',asOfDate=day,upper=95,evidence='Moderate',currentWeight=33.3,priorWeight=66.7)
   if m=='PTS':
    b['rows'][0]['recommendation']['estimatedHit']=74
    extra=copy.deepcopy(b['rows'][0]);extra.update(id='replacement',playerId='202',name='Replacement');extra['recommendation']['estimatedHit']=96;b['rows'].append(extra)
   if self.mode.get('missing')==m:raise RuntimeError('Fixture market failure')
   if self.mode.get('empty')==m:b.update(rows=[],emptyConfirmed=True)
   return b,{}
  self.scan=scan
  self.schedule=lambda:{'date':tonight_date(self.now),'season':'2026-27','fetchedAt':self.now.isoformat(),'games':[copy.deepcopy(self.g)]}
  self.parlay=ParlayService(self.schedule,scan,lambda d,b:copy.deepcopy(self.priors),lambda:shutil.which('node'),clock=lambda:self.now)
  self.service=AdvisorService(self.parlay,Path(self.temp.name)/'advisor.db',clock=lambda:self.now)
  a=scan(self.g,'PTS','2026-10-23','2026-27','Regular Season','fanduel',{},lambda:False)[0]['rows'][0];b=scan(self.g,'REB','2026-10-23','2026-27','Regular Season','fanduel',{},lambda:False)[0]['rows'][0]
  self.snap={'slip':{'legs':[a,b]},'settings':{'stake':25,'returnGoal':90,'minHit':80,'materialPP':1}}
  self.calls.clear()
 def wait(self,j):
  deadline=time.monotonic()+10
  while time.monotonic()<deadline:
   v=self.service.get(j['id'])
   if v['status']!='loading':return v
   time.sleep(.01)
  self.fail('Advisor fixture timeout')
 def analyze(self):
  out=self.wait(self.service.submit(self.snap));self.assertEqual(out['status'],'ready',out);return out
 def test_valid_original_below_floor_complete_discovery_separate_journal(self):
  original=copy.deepcopy(self.snap);j=self.analyze();r=j['result'];self.assertEqual(self.snap,original);self.assertEqual(r['assessment'][0]['label'],'Below preference');self.assertEqual({x[1] for x in self.calls},{'PTS','REB','AST','FG3M'});self.assertTrue(r['coverageComplete']);self.assertTrue(r['proposals'])
  with self.service.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM advisor_analyses').fetchone()[0],1);self.assertEqual(db.execute('SELECT count(*) FROM advisor_interactions').fetchone()[0],0)
 def test_scheduler_priors_reused_without_market_calls(self):
  for metric in ('PTS','REB','AST','FG3M'):self.priors[(self.g['id'],metric)]=[self.scan(self.g,metric,'2026-10-23','2026-27','Regular Season','fanduel',{},lambda:False)[0]]
  self.calls.clear();j=self.analyze();self.assertEqual(self.calls,[]);self.assertTrue(all(c['reused'] for c in j['result']['coverage']))
 def display_history_priors(self):
  self.service.cache_only=True
  context=model_context('2026-10-23',self.g)
  for metric in ('PTS','REB','AST','FG3M'):
   b=self.scan(self.g,metric,'2026-10-23','2026-27','Regular Season','fanduel',{},lambda:False)[0]
   b.update(season='2025-26',seasonType='Playoffs',model=copy.deepcopy(context))
   for row in b['rows']:row['recommendation'].update(context)
   self.priors[(self.g['id'],metric)]=[b]
  self.calls.clear()
 def test_production_cache_only_accepts_current_forecasts_with_different_display_history(self):
  self.display_history_priors();before=copy.deepcopy(self.priors);snap=copy.deepcopy(self.snap)
  r=self.analyze()['result']
  self.assertTrue(r['coverageComplete']);self.assertIsNotNone(r['original']['probability']);self.assertTrue(r['proposals'])
  self.assertEqual(r['assessment'][0]['label'],'Below preference')
  self.assertTrue(self.service.verify(r['analysisId'],r['proposals'][0]['id'],self.snap)['verified'])
  self.assertEqual(self.calls,[]);self.assertEqual(self.priors,before);self.assertEqual(self.snap,snap)
 def test_display_history_reuse_requires_board_and_row_forecast_provenance(self):
  self.display_history_priors();b=self.priors[(self.g['id'],'PTS')][0]
  def accepted(value):return advisor_board_verified(value,self.g,'2026-10-23','2026-27','Regular Season','fanduel','PTS',NOW)
  self.assertTrue(accepted(b))
  for target in ('model','row'):
   for key,value in [('currentSeason','2025-26'),('priorSeason','2024-25'),('seasonType','Playoffs'),('asOfDate','2026-10-22'),('version','old-model'),('basePriorGames',10)]:
    with self.subTest(target=target,key=key):
     changed=copy.deepcopy(b);context=changed['model'] if target=='model' else changed['rows'][0]['recommendation'];context[key]=value
     self.assertFalse(accepted(changed))
  missing=copy.deepcopy(b);missing.pop('model');self.assertFalse(accepted(missing))
 def test_display_history_reuse_keeps_freshness_and_newest_snapshot_guards(self):
  self.display_history_priors();original=self.priors[(self.g['id'],'PTS')][0]
  for change in [{'warning':'Suspended'}, {'status':'loading'}, {'pricesAt':(NOW-timedelta(minutes=16)).isoformat()}, {'book':'bet365'}]:
   with self.subTest(change=change):
    b={**copy.deepcopy(original),**change}
    self.assertFalse(advisor_board_verified(b,self.g,'2026-10-23','2026-27','Regular Season','fanduel','PTS',NOW))
  newer=copy.deepcopy(original);newer.update(warning='Suspended',finishedAt=NOW.timestamp()+1)
  self.priors[(self.g['id'],'PTS')].append(newer);r=self.analyze()['result']
  self.assertEqual(next(c for c in r['coverage'] if c['metric']=='PTS')['status'],'unavailable')
  self.assertIsNone(r['assessment'][0]['probability']);self.assertEqual(self.calls,[])
 def test_missing_market_incomplete_not_confirmed_empty(self):
  self.mode['missing']='AST';r=self.analyze()['result'];self.assertFalse(r['coverageComplete']);self.assertEqual(next(c for c in r['coverage'] if c['metric']=='AST')['status'],'unavailable')
 def test_confirmed_empty_counts_as_coverage(self):
  self.mode['empty']='AST';r=self.analyze()['result'];self.assertTrue(r['coverageComplete']);self.assertEqual(next(c for c in r['coverage'] if c['metric']=='AST')['status'],'empty')
 def test_initial_contract_validation(self):
  for mutate in [lambda d:d['slip'].update(legs=[]),lambda d:d['slip']['legs'][0].update(playerId='invalid'),lambda d:d['slip']['legs'][0].update(book='bet365'),lambda d:d['slip']['legs'][0].update(gameId='0022600099')]:
   d=copy.deepcopy(self.snap);mutate(d)
   with self.assertRaises(ValueError):validate_request(d)
 def test_invalid_preferences_rejected(self):
  for change in [{'stake':float('nan')},{'stake':True},{'minHit':101},{'mode':'live'},{'legCount':9},{'unknown':1}]:
   with self.assertRaises(ValueError):validate_request({**self.snap,'settings':{**self.snap['settings'],**change}})
 def test_original_quote_untouched_in_analysis_and_no_quote_transferred(self):
  self.snap['slip']['quoted']='+500';self.snap['slip']['quoteNeedsCheck']=True;before=copy.deepcopy(self.snap);r=self.analyze()['result'];self.assertEqual(self.snap,before);self.assertFalse(r['original']['actualPricing']['valid']);self.assertTrue(all(not p['ticket']['actualPricing']['valid'] for p in r['proposals']))
 def test_verify_requires_identical_current_snapshot(self):
  j=self.analyze();p=j['result']['proposals'][0];d=copy.deepcopy(self.snap);d['settings']['returnGoal']=100
  with self.assertRaisesRegex(ValueError,'changed'):self.service.verify(j['id'],p['id'],d)
 def test_verify_fresh_prices_and_feedback_after_explicit_acceptance(self):
  j=self.analyze();p=j['result']['proposals'][0]
  with self.assertRaisesRegex(ValueError,'Revalidate'):self.service.feedback(j['id'],p['id'],'accepted')
  v=self.service.verify(j['id'],p['id'],self.snap);self.assertTrue(v['verified']);self.assertTrue(v['clearExactQuote']);self.assertEqual(len(v['legs']),2);self.service.feedback(j['id'],p['id'],'accepted')
  with self.service.connect() as db:r=db.execute('SELECT action,payload FROM advisor_interactions').fetchone();self.assertEqual(r[0],'accepted');self.assertIn('not proof',json.loads(r[1])['interpretation'])
 def test_verify_rejects_price_movement_and_missing_contract(self):
  j=self.analyze();p=j['result']['proposals'][0];key=next(iter(self.service.discovery.cache));b=self.service.discovery.cache[key];b['pricesAt']=(NOW+timedelta(seconds=1)).isoformat();b['finishedAt']=(NOW+timedelta(seconds=1)).timestamp();b['rows']=[];b['emptyConfirmed']=True
  with self.assertRaisesRegex(ValueError,'changed|verified'):self.service.verify(j['id'],p['id'],self.snap)
 def test_verify_rejects_stale_analysis_and_tipoff(self):
  j=self.analyze();p=j['result']['proposals'][0];self.now=NOW+timedelta(minutes=4)
  with self.assertRaisesRegex(ValueError,'expired'):self.service.verify(j['id'],p['id'],self.snap)
  self.now=NOW;self.g['status']=2
  with self.assertRaisesRegex(ValueError,'started'):self.service.verify(j['id'],p['id'],self.snap)
 def test_confirmed_restriction_rechecked_before_apply(self):
  j=self.analyze();p=j['result']['proposals'][0];self.parlay.evidence=lambda book,game:[{'id':'blocked','book':book,'scope':'ticket','ticketId':p['id'],'legs':p['ticket']['legs'],'sourceType':'user-observation','observedAt':NOW.isoformat(),'status':'rejected'}]
  with self.assertRaisesRegex(ValueError,'Compatibility.*changed'):self.service.verify(j['id'],p['id'],self.snap)
 def test_posttip_only_archived_pregame_no_feed_calls(self):
  for metric in ('PTS','REB','AST','FG3M'):
   b=self.scan(self.g,metric,'2026-10-23','2026-27','Regular Season','fanduel',{},lambda:False)[0];self.priors[(self.g['id'],metric)]=[b]
  self.g['status']=2;self.now=NOW+timedelta(hours=10);self.calls.clear();r=self.analyze()['result'];self.assertTrue(r['readOnly']);self.assertEqual(self.calls,[]);self.assertEqual(r['proposals'],[]);self.assertIsNotNone(r['original']['probability'])
 def test_posttip_new_live_board_cannot_pose_as_pregame_archive(self):
  for metric in ('PTS','REB','AST','FG3M'):
   b=self.scan(self.g,metric,'2026-10-23','2026-27','Regular Season','fanduel',{},lambda:False)[0];b['finishedAt']=(NOW+timedelta(hours=10)).timestamp();self.priors[(self.g['id'],metric)]=[b]
  self.g['status']=2;self.now=NOW+timedelta(hours=10);self.calls.clear();r=self.analyze()['result'];self.assertEqual(self.calls,[]);self.assertIsNone(r['original']['probability']);self.assertTrue(r['readOnly'])
 def test_cancel_and_rejected_no_change_are_separate_journal_events(self):
  j=self.analyze();p=j['result']['proposals'][0];self.service.feedback(j['id'],p['id'],'rejected');self.service.cancel(j['id'])
  with self.service.connect() as db:self.assertEqual([r[0] for r in db.execute('SELECT action FROM advisor_interactions ORDER BY rowid')],['rejected','no-change'])
 def test_guard_defers_to_automated_collection(self):
  self.service.guard=lambda:'Scheduled research busy';j=self.wait(self.service.submit(self.snap));self.assertEqual(j['status'],'error');self.assertEqual(self.calls,[]);self.assertIn('busy',j['error'])
 def test_parallel_interactive_search_refused_and_own_database_only(self):
  self.parlay.active='other'
  with self.assertRaises(BlockingIOError):self.service.submit(self.snap)
  self.assertEqual([p.name for p in Path(self.temp.name).iterdir()],['advisor.db'])
 def test_no_shadow_callback_or_new_optimizer_in_discovery(self):
  self.assertIsNone(self.service.discovery.on_ready);self.assertIs(self.service.discovery.optimizer,discovery_only);self.assertEqual(discovery_only({'gameId':'g'},None)['primary'],None)
 def test_snapshot_hash_sensitive_to_odds_quotes_locks_and_preferences(self):
  initial=digest(self.snap)
  for change in [lambda d:d['slip']['legs'][0].update(american=150),lambda d:d['slip'].update(quoted='+500'),lambda d:d['settings'].update(locked=['x']),lambda d:d['settings'].update(minHit=75)]:
   d=copy.deepcopy(self.snap);change(d);self.assertNotEqual(initial,digest(d))

class AdvisorHttpTests(unittest.TestCase):
 def setUp(self):
  from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
  import threading
  from advisor_http import attach_advisor
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  def scan(g,m,day,season,kind,book,cfg,cancel):return board(g,m,book),{}
  self.parlay=ParlayService(lambda:{'date':'2026-10-23','season':'2026-27','games':[game(1)],'fetchedAt':NOW.isoformat()},scan,lambda day,book:{},lambda:shutil.which('node'),clock=lambda:NOW)
  class Base(BaseHTTPRequestHandler):
   def log_message(self,*a):pass
   def send_json(self,d,status=200):
    raw=json.dumps(d).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
   def do_GET(self):self.send_json({'existing':'get'})
   def do_POST(self):self.send_json({'existing':'post'})
  self.handler=attach_advisor(Base,self.parlay,Path(self.temp.name),None);self.handler.advisor.clock=lambda:NOW;self.handler.advisor.discovery.clock=lambda:NOW
  self.http=ThreadingHTTPServer(('127.0.0.1',0),self.handler);self.addCleanup(self.http.server_close);self.addCleanup(self.http.shutdown);threading.Thread(target=self.http.serve_forever,daemon=True).start();self.url='http://127.0.0.1:'+str(self.http.server_port)
 def request(self,path,data=None,headers=None):
  import urllib.request,urllib.error
  req=urllib.request.Request(self.url+path,data=json.dumps(data).encode() if data is not None else None,headers=headers or ({'Content-Type':'application/json'} if data is not None else {}))
  try:
   with urllib.request.urlopen(req,timeout=10) as r:return r.status,json.load(r)
  except urllib.error.HTTPError as e:return e.code,json.load(e)
 def test_existing_handlers_unchanged_and_private_origin_enforced(self):
  self.assertEqual(self.request('/api/health')[1],{'existing':'get'});self.assertEqual(self.request('/api/bets',{})[1],{'existing':'post'})
  self.assertEqual(self.request('/api/parlay/advisor',{}, {'Content-Type':'application/json','Origin':'https://evil.example'})[0],403)
  self.assertEqual(self.request('/api/parlay/advisor',{}, {'Content-Type':'text/plain'})[0],415)
  self.assertEqual(self.request('/api/parlay/advisor',{})[0],400)
 def test_real_adapter_analyze_poll_verify_feedback_cancel_routes(self):
  a=board(game(1),'PTS')['rows'][0];snap={'slip':{'legs':[a]},'settings':{'returnGoal':40}}
  code,j=self.request('/api/parlay/advisor',snap);self.assertEqual(code,202)
  end=time.monotonic()+5
  while time.monotonic()<end:
   code,j=self.request('/api/parlay/advisor/jobs/'+j['id'])
   if j['status']!='loading':break
   time.sleep(.01)
  self.assertEqual(j['status'],'ready',j)
  self.assertEqual(self.request('/api/parlay/advisor/verify',{'analysisId':j['id'],'proposalId':'unknown','snapshot':snap})[0],400)
  self.assertEqual(self.request('/api/parlay/advisor/feedback',{'analysisId':j['id'],'action':'no-change'})[0],200)
  self.assertEqual(self.request('/api/parlay/advisor/cancel',{'analysisId':j['id']})[0],200)
  self.assertEqual(self.request('/api/parlay/advisor/jobs/not-an-id')[0],400)
 def test_client_request_identity_allows_cancel_before_first_response(self):
  import uuid
  id=str(uuid.uuid4());a=board(game(1),'PTS')['rows'][0];snap={'requestId':id,'slip':{'legs':[a]},'settings':{'returnGoal':40}}
  code,j=self.request('/api/parlay/advisor',snap);self.assertEqual(j['id'],id);self.assertEqual(self.request('/api/parlay/advisor/cancel',{'analysisId':id})[0],200)

class AdvisorTemporalTests(unittest.TestCase):
 setUp=AdvisorTests.setUp
 wait=AdvisorTests.wait
 analyze=AdvisorTests.analyze
 def test_tipoff_during_node_search_removes_all_actionable_proposals(self):
  real=self.service.engine
  def crossing(payload,node):
   result=real(payload,node);self.g['status']=2;return result
  self.service.engine=crossing;j=self.analyze();self.assertTrue(j['result']['readOnly']);self.assertEqual(j['result']['proposals'],[]);self.assertIn('changed during',j['result']['message'])
