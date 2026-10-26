from compact_player_rows_audit_guard import before_compact_player_rows
import copy,json,shutil,tempfile,unittest,uuid
from datetime import timedelta
from pathlib import Path
from boost_store import BoostStore,promotion
from slate_boost import SlateBoostService,run_engine
from parlay_service import ParlayService
from test_parlay_service import NOW,game,board
CORE=('PTS','REB','AST','FG3M')
def promo(book='fanduel',**x):return dict(book=book,label='Confirmed fixture offer',boostPercent=50,maxStake=25,bonusCap=None,minOdds=1.01,maxOdds=None,minLegs=2,maxLegs=3,markets=list(CORE),dates=['2026-10-23'],expiresAt='2026-10-24T04:00:00Z',maxUses=1,remainingUses=1,status='available',confirmed=True,stake=25,returnGoal=90,minHit=80,legCounts=[2,3],**x)
class StoreTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.now=NOW;self.store=BoostStore(Path(self.tmp.name)/'boost.db',clock=lambda:self.now)
 def test_no_fabricated_promotions_and_both_books_persist(self):
  self.assertEqual(self.store.list(),[])
  for book in ('fanduel','bet365'):self.store.save(promo(book))
  self.assertEqual(len(BoostStore(self.store.path).list()),2)
 def test_missing_information_requires_unknown_and_confirmation(self):
  for key in ['boostPercent','maxStake','minOdds','minLegs','maxLegs','markets','dates','expiresAt','maxUses','remainingUses','confirmed']:
   p=promo();del p[key]
   with self.assertRaises(ValueError,msg=key):self.store.save(p)
  self.assertEqual(self.store.save({'book':'fanduel','label':'Unknown offer','status':'unknown'})['status'],'unknown')
 def test_invalid_terms_stake_limits_and_no_silent_adjustments(self):
  for key,value in [('boostPercent',float('nan')),('maxStake',20),('bonusCap',-1),('minOdds',1),('maxOdds',1),('minLegs',4),('maxLegs',1),('remainingUses',2),('dates',['not-date']),('markets',['PRA']),('expiresAt','bad'),('legCounts',[4]),('stake',True)]:
   p=promo();p[key]=value
   with self.assertRaises((ValueError,TypeError),msg=key):self.store.save(p)
 def test_expiration_is_effective_and_journaled(self):
  p=self.store.save(promo());self.now+=timedelta(days=1);self.assertEqual(self.store.get(p['id'])['status'],'expired');self.store.expire()
  with self.store.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM promotion_history').fetchone()[0],2)
 def test_use_explicit_idempotent_versioned_and_optimistic(self):
  p=self.store.save(promo());rid=str(uuid.uuid4());used=self.store.use(p['id'],p['version'],rid);self.assertEqual(used['remainingUses'],0);self.assertEqual(used['status'],'used');self.assertEqual(self.store.use(p['id'],p['version'],rid),used)
  with self.assertRaises(ValueError):self.store.save(p)
  with self.assertRaises(ValueError):self.store.use(p['id'],used['version'],str(uuid.uuid4()))
 def test_edits_preserve_history_and_cap(self):
  p=self.store.save(promo());p['bonusCap']=10;p=self.store.save(p);self.assertEqual(p['version'],2)
  with self.store.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM promotion_history').fetchone()[0],2)

class ServiceTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.now=NOW;self.calls=[];self.priors={};self.busy=False;self.mode={};self.games=[game(1),game(2)]
  def scan(g,m,day,season,kind,book,cfg,cancel):
   self.calls.append((g['id'],m,book));b=board(g,m,book);b['finishedAt']=self.now.timestamp();b['pricesAt']=self.now.isoformat()
   b['sourceProvider']='fanlinewire';r=b['rows'][0];r['checkedAt']=self.now.isoformat();r['threshold']={'PTS':10,'REB':4,'AST':4,'FG3M':1}[m];r['id']+=str(r['threshold'])
   r['recommendation']['estimatedHit']=95 if (book=='fanduel' and g['id']==self.games[0]['id']) or (book=='bet365' and g['id']==self.games[-1]['id']) else 85
   if self.mode.get('missing')==m:raise RuntimeError('Market timeout')
   if self.mode.get('empty')==m:b.update(rows=[],emptyConfirmed=self.mode.get('confirmed',False))
   if self.mode.get('stale')==m:b['pricesAt']=(self.now-timedelta(minutes=20)).isoformat()
   return b,{}
  self.scan=scan
  self.schedule=lambda:{'date':'2026-10-23','season':'2026-27','fetchedAt':self.now.isoformat(),'games':copy.deepcopy(self.games)}
  self.parlay=ParlayService(self.schedule,scan,lambda d,b:copy.deepcopy(self.priors.get(b,{})),lambda:shutil.which('node'),clock=lambda:self.now)
  self.service=SlateBoostService(self.parlay,Path(self.tmp.name)/'boost.db',clock=lambda:self.now,guard=lambda:'Busy' if self.busy else None)
 def add(self,book='fanduel',**x):
  p=promo(book);p.update(x);return self.service.save(p)
 def test_multi_game_both_books_independent_winners_and_cached_no_duplicate_scans(self):
  ps=[self.add(b) for b in ('fanduel','bet365')];self.service.tick();r=self.service.report();self.assertEqual(len(self.calls),16)
  for p,g in zip(ps,self.games):
   e=next(e for e in r['evaluations'] if e['book']==p['book']);self.assertEqual(e['leaderGameId'],g['id']);self.assertTrue(e['slateOptimalWithinHypotheticalPrices'])
   for entry in e['entries']:
    for leg in entry['ticket']['legs']:self.assertEqual(leg['gameId'],entry['gameId']);self.assertEqual(leg['book'],p['book'])
  count=len(self.calls);self.service.tick();self.assertEqual(len(self.calls),count)
  with self.service.store.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM evaluations').fetchone()[0],2)
 def test_same_game_can_win_both_books(self):
  self.games=self.games[:1];self.add();self.add('bet365');self.service.tick();self.assertEqual({e['leaderGameId'] for e in self.service.report()['evaluations']},{self.games[0]['id']})
 def test_guard_and_no_promotions_make_no_provider_requests(self):
  self.service.tick();self.assertFalse(self.calls);self.add();self.busy=True;self.service.tick();self.assertFalse(self.calls);self.assertEqual(self.service.health['status'],'waiting')
 def test_incomplete_stale_unknownempty_are_not_confirmed_empty(self):
  for mode in [{'missing':'AST'},{'empty':'AST'},{'stale':'AST'}]:
   self.mode=mode;self.service.retry.clear();p=self.add();self.service.tick();e=self.service.store.latest(p['id']);self.assertFalse(e['coverageComplete']);self.assertFalse(e['slateOptimalWithinHypotheticalPrices']);self.assertTrue(all(v['coverage'][2]['status']=='unavailable' for v in e['entries']))
 def test_confirmed_empty_covered_without_fabricating_rows(self):
  self.mode={'empty':'AST','confirmed':True};p=self.add();self.service.tick();e=self.service.store.latest(p['id']);self.assertTrue(e['coverageComplete']);self.assertTrue(all(v['coverage'][2]['status']=='empty' for v in e['entries']))
 def test_no_candidate_never_lowers_target_hit_or_increases_stake(self):
  p=self.add(returnGoal=1e6);self.service.tick();e=self.service.store.latest(p['id']);self.assertEqual(e['status'],'no-candidate');self.assertEqual(e['message'],'No qualifying boost opportunity found.');self.assertIsNone(e['leaderGameId']);self.assertEqual(self.service.store.get(p['id'])['stake'],25)
 def test_game_starts_during_evaluation_and_postponed_excluded(self):
  p=self.add();real=self.service.engine
  def engine(payload,node):
   result=real(payload,node)
   for g in self.games:g['status']=2
   return result
  self.service.engine=engine;self.service.tick();self.assertIsNone(self.service.store.latest(p['id'])['leaderGameId']);self.assertIsNone(self.service.report()['evaluations'][0]['leaderGameId'])
  self.games=[{**game(3),'statusText':'Postponed'}];self.calls.clear();p=self.add();self.service.tick();self.assertFalse(self.calls);self.assertEqual(self.service.store.latest(p['id'])['entries'],[])
 def test_quote_copy_and_usage_do_not_touch_bets_or_shadow(self):
  p=self.add(bonusCap=10);self.service.tick();e=self.service.store.latest(p['id']);v=self.service.verify(e['id']);self.assertTrue(v['entry']['ticket']);q=self.service.save_quote({'evaluationId':e['id'],'american':775,'allLegsAccepted':True});self.assertEqual(q['assessment']['boostedReturn'],228.75);self.assertEqual(self.service.store.get(p['id'])['remainingUses'],1);self.assertTrue(self.service.quote_status(e['id'])['valid']);self.assertEqual(self.service.report()['evaluations'][0]['ticketQuoteStatus'],'quote-verified')
  used=self.service.use({'promotionId':p['id'],'version':p['version'],'requestId':str(uuid.uuid4())});self.assertEqual(used['remainingUses'],0);self.assertIsNone(self.service.report()['evaluations'][0]['leaderGameId'])
  with self.service.store.connect() as db:self.assertFalse(db.execute("SELECT name FROM sqlite_master WHERE name IN ('bets','forecasts')").fetchall())
 def test_prices_suspensions_promotion_edits_and_quote_staleness_invalidate(self):
  p=self.add();self.service.tick();e=self.service.store.latest(p['id']);self.service.save_quote({'evaluationId':e['id'],'american':775,'allLegsAccepted':True})
  entry=next(v for v in e['entries'] if v['gameId']==e['leaderGameId']);leg=entry['ticket']['legs'][0];g=next(g for g in self.games if g['id']==entry['gameId']);b=self.scan(g,leg['metric'],'2026-10-23','2026-27','Regular Season',p['book'],{},lambda:False)[0];b['finishedAt']+=1;b['rows'][0]['offerUnavailable']=True;self.priors[p['book']]={(g['id'],leg['metric']):[b]}
  with self.assertRaisesRegex(ValueError,'Prices'):self.service.verify(e['id'])
  self.assertIsNone(self.service.report()['evaluations'][0]['leaderGameId']);self.priors.clear();self.now+=timedelta(minutes=16)
  with self.assertRaises(ValueError):self.service.quote_status(e['id'])
  p['returnGoal']=100;self.service.save(p)
  with self.assertRaisesRegex(ValueError,'Promotion changed'):self.service.verify(e['id'])
 def test_restart_recovers_results_and_immutable_evaluations_remain(self):
  p=self.add();self.service.tick();old=self.service.store.latest(p['id']);second=SlateBoostService(self.parlay,self.service.store.path,clock=lambda:self.now);second.tick();self.assertEqual(second.store.latest(p['id'])['id'],old['id']);self.assertEqual(second.verify(old['id'])['entry']['gameId'],old['leaderGameId']);self.assertEqual(second.store.evaluation(old['id']),old)
 def test_changed_goal_is_a_new_evaluation_version(self):
  p=self.add();self.service.tick();old=self.service.store.latest(p['id']);p['returnGoal']=110;p=self.service.save(p);self.service.tick();new=self.service.store.latest(p['id']);self.assertNotEqual(old['id'],new['id']);self.assertEqual(new['promotionVersion'],2);self.assertEqual(self.service.store.evaluation(old['id']),old)
 def test_worker_timeout_retains_unknown_proof_and_no_banner(self):
  import subprocess
  p=self.add()
  def fail(*args):raise subprocess.TimeoutExpired('node',7)
  self.service.engine=fail;self.service.tick();e=self.service.store.latest(p['id']);self.assertEqual(e['status'],'needs-refresh');self.assertFalse(e['searchComplete']);self.assertIsNone(e['leaderGameId'])
 def test_newer_suspension_cannot_be_replaced_by_older_scanner_snapshot(self):
  p=self.add();g=self.games[0];b=board(g,'AST');b.update(finishedAt=NOW.timestamp()+2,status='error',rows=[]);self.priors['fanduel']={(g['id'],'AST'):[b]};self.service.tick();e=self.service.store.latest(p['id']);first=next(v for v in e['entries'] if v['gameId']==g['id']);self.assertFalse(first['coverageComplete']);self.assertEqual(first['coverage'][2]['status'],'unavailable')

class HttpAndProtectionTests(unittest.TestCase):
 def test_additive_private_http_contract_and_content_origin_guards(self):
  from boost_http import attach_boost
  from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
  import threading,urllib.request,urllib.error
  class Base(BaseHTTPRequestHandler):
   def send_json(self,v,code=200):
    raw=json.dumps(v).encode();self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
   def do_GET(self):self.send_json({'old':True})
   def do_POST(self):self.send_json({'old':True})
   def log_message(self,*args):pass
  with tempfile.TemporaryDirectory() as tmp:
   parlay=ParlayService(lambda:{},lambda *a:None,lambda *a:{},lambda:shutil.which('node'));handler=attach_boost(Base,parlay,Path(tmp),None);server=ThreadingHTTPServer(('127.0.0.1',0),handler);threading.Thread(target=server.serve_forever,daemon=True).start();self.addCleanup(server.server_close);self.addCleanup(server.shutdown);self.addCleanup(handler.boost.stop.set)
   root='http://127.0.0.1:'+str(server.server_port)
   with urllib.request.urlopen(root+'/api/slate-boost') as r:self.assertEqual(json.load(r)['promotions'],[])
   with urllib.request.urlopen(root+'/old') as r:self.assertTrue(json.load(r)['old'])
   for headers,want in [({'Content-Type':'application/json','Origin':'https://untrusted.invalid'},403),({'Content-Type':'text/plain'},415)]:
    with self.assertRaises(urllib.error.HTTPError) as c:urllib.request.urlopen(urllib.request.Request(root+'/api/slate-boost/promotions',data=b'{}',headers=headers))
    self.assertEqual(c.exception.code,want);c.exception.close()
   d={'book':'bet365','label':'Unknown API fixture','status':'unknown'}
   with urllib.request.urlopen(urllib.request.Request(root+'/api/slate-boost/promotions',data=json.dumps(d).encode(),headers={'Content-Type':'application/json'})) as r:self.assertEqual(json.load(r)['status'],'unknown')
   handler.boost.close();server.shutdown();server.server_close()
 def test_all_frozen_runtime_sources_remain_unchanged(self):
  import hashlib
  root=Path(__file__).resolve().parents[1];before=json.loads((root/'reports/slate-boost-intelligence/before/runtime.json').read_text());allowed={'README.md','web/app.js','web/points.js','web/index.html','advisor_http.py','reports/hoxbox-migration/backup.py'}
  ingestion={k:v for k,v in json.loads((root/'reports/market-coverage-audit/approved-ingestion-hashes.json').read_text()).items() if k in ('points_feed.py','fanline_feed.py','moviodds_feed.py','parlay_service.py','research_markets.py','web/mobile-markets.js')}
  for rel,h in before.items():
   h=ingestion.get(rel,h)
   # Authorized automatic-Lab integration adds an optional feedback API prefix.
   # Pin the reviewed UI adapter; all mathematical and feed sources stay frozen.
   if rel in ('web/sgp-feedback.js','server.py'):h=json.loads((root/'reports/sgp-optimization-v2/approved-interactive-hashes.json').read_text())[rel]
   if rel in ('server.py','web/automatic-lab.js','web/parlay-lab.js','web/model-health.html','web/postgame-diagnostics.html','web/mobile-shell.js'):h=json.loads((root/'reports/courtside-insights/approved-presentation-hashes.json').read_text())[rel]
   if rel in ('parlay_service.py',):h=json.loads((root/'reports/automatic-boost-refresh/approved-refresh-hashes.json').read_text())[rel]
   if rel in ('web_assets.py','server.py'):h=json.loads((root/'reports/deployment-sync/approved-source-hashes.json').read_text())[rel]
   h=json.loads((root/'docs/pregame-intelligence-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/role-monitor-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/portfolio-risk-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/data-quality-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/parlay-lab-redesign-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/adaptive-pricing-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/betlog-financial-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   # This task authorizes only the reviewed monitoring hook/presentation delta.
   h=json.loads((root/'docs/daily-briefing-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/game-lab-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/live-sgp-tracker-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/player-explorer-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/sgp-playground-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/courtside-replay-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/milestone-heatmaps-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/time-to-milestone-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/bet-log-request-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/application-stability-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/mobile-performance-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/material3-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/selected-game-timeout-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/github-setup-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/visual-refinement-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/ux-intelligence-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/automatic-pl-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   h=json.loads((root/'docs/slate-rollover-source-hashes.json').read_text())['sourceHashes'].get(rel,h)
   if rel not in allowed:self.assertEqual(hashlib.sha256(before_compact_player_rows(rel,(root/rel).read_bytes())).hexdigest(),h,rel)
