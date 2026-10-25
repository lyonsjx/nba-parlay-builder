import copy,shutil,threading,time,unittest
from datetime import datetime,timezone,timedelta
from parlay_service import ParlayService,validate,board_verified,node_optimize
NOW=datetime(2026,10,23,16,tzinfo=timezone.utc)
def game(i=1,**extra):return dict(id=f'00226000{i:02d}',status=1,startsAt='2026-10-24T01:00:00Z',statusText='Scheduled',away={'abbreviation':'DEN'},home={'abbreviation':'OKC'},**extra)
def board(g,m,book='fanduel',**extra):
 r={'id':f'{book}:{g["id"]}:101:{m}:10','book':book,'gameId':g['id'],'playerId':'101','name':'Player A','team':'DEN','gameLabel':'DEN @ OKC','metric':m,'threshold':10,'american':100,'decimal':2,'startsAt':g['startsAt'],'gameStatus':1,'checkedAt':NOW.isoformat(),'recommendation':{'status':'ready','eligible':True,'estimatedHit':85,'lower':75,'edge':35,'current':{'hits':8,'n':10},'prior':{'hits':16,'n':20},'priorGames':20,'effectiveGames':30}}
 return {**dict(status='ready',game=copy.deepcopy(g),date='2026-10-23',season='2026-27',seasonType='Regular Season',metric=m,book=book,pricesAt=NOW.isoformat(),rows=[r]),**extra}
class DiscoveryTests(unittest.TestCase):
 def setup(self,scanner=None,prior=None,games=None,optimizer=node_optimize,**kwargs):
  self.calls=[];self.games=games or [game(1),game(2)];self.schedule={'date':'2026-10-23','season':'2026-27','fetchedAt':NOW.isoformat(),'games':self.games};self.cache=prior or {};self.active=0;self.max_active=0;self.guard=threading.Lock()
  def scan(g,m,day,season,kind,book,cfg,cancel):
   with self.guard:self.calls.append((g['id'],m,book));self.active+=1;self.max_active=max(self.max_active,self.active)
   try:time.sleep(.002);return scanner(g,m,book) if scanner else (board(g,m,book),{})
   finally:
    with self.guard:self.active-=1
  self.service=ParlayService(lambda:copy.deepcopy(self.schedule),scan,lambda day,book:self.cache,lambda:shutil.which('node'),optimizer=optimizer,clock=lambda:NOW,**kwargs)
  return self.service
 def wait(self,job):
  until=time.monotonic()+12
  while time.monotonic()<until:
   value=self.service.get(job['id'])
   if value['status']!='loading':return value
   time.sleep(.01)
  self.fail('Discovery test timed out')
 def test_shadow_hook_failure_does_not_change_selection(self):
  def fail(job):raise RuntimeError('Isolated research storage outage')
  self.setup(on_ready=fail);out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50}));self.assertEqual(out['status'],'ready');self.assertIsNotNone(out['result']['primary']);self.assertEqual(out['shadow']['status'],'unavailable')
 def test_capture_crossing_tipoff_cannot_leave_actionable_result(self):
  def capture(job):self.service.clock=lambda:NOW+timedelta(hours=10);return {'status':'saved'}
  self.setup(on_ready=capture);out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50}));self.assertIsNone(out['result']['primary']);self.assertEqual(out['result']['status'],'market-changed')
 def test_all_games_all_four_stats_both_books_and_bounded_concurrency(self):
  for book in ('fanduel','bet365'):
   self.setup();out=self.wait(self.service.submit({'book':book,'gameMode':'best-tonight','legCount':3,'returnGoal':50}));self.assertEqual(out['status'],'ready',out);self.assertEqual(len(self.calls),8);self.assertEqual({v[1] for v in self.calls},{'PTS','REB','AST','FG3M'});self.assertLessEqual(self.max_active,2);self.assertTrue(out['coverageComplete']);self.assertEqual(out['result']['primary']['legs'].__len__(),3);self.assertTrue(out['result']['search']['provenOptimal'])
 def test_cached_research_boards_reused_only_when_fresh_and_complete(self):
  cache={(g['id'],m):[board(g,m)] for g in [game(1),game(2)] for m in ('PTS','REB','AST','FG3M')};next(iter(cache.values()))[0]['upstreamOfferedContracts']=5;self.setup(prior=cache);out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50}));self.assertEqual(out['gameResults'][0]['result']['diagnostics']['funnel']['offered'],8);self.assertEqual(out['gameResults'][0]['result']['diagnostics']['upstreamIdentityExclusions'],4);self.assertEqual(self.calls,[]);self.assertTrue(all(v['reused'] for v in out['coverage']));self.assertTrue(out['coverageComplete']);cached=next(iter(self.cache.values()))[0];cached['rows'][0]['checkedAt']=(NOW-timedelta(minutes=16)).isoformat();out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50}));self.assertEqual(len(self.calls),1);self.assertTrue(out['coverageComplete'])
 def test_empty_confirmed_and_unknown_empty_remain_distinct(self):
  def empty(g,m,book):return board(g,m,book,rows=[],emptyConfirmed=m=='PTS'),{}
  self.setup(scanner=empty);out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50}));self.assertFalse(out['coverageComplete']);self.assertEqual(sum(c['status']=='empty' for c in out['coverage']),2);self.assertEqual(sum(c['status']=='unavailable' for c in out['coverage']),6);self.assertEqual(out['result']['status'],'no-offers')
 def test_missing_models_retried_and_unavailable_timeout_fails_partial_without_false_proof(self):
  def partial(g,m,book):
   if m=='AST':raise RuntimeError('Upstream timeout')
   b=board(g,m,book)
   if m=='REB' and sum(x[:2]==(g['id'],m) for x in self.calls)==1:b['rows'][0]['recommendation']['status']='loading'
   return b,{}
  self.setup(scanner=partial);out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':2,'returnGoal':50}));self.assertEqual(out['status'],'ready');self.assertFalse(out['coverageComplete']);self.assertEqual(sum(x[1]=='AST' for x in self.calls),4);self.assertEqual(sum(x[1]=='REB' for x in self.calls),4);self.assertFalse(out['result']['search']['provenOptimal']);self.assertIsNotNone(out['result']['primary']);strict=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':2,'returnGoal':50,'completeness':'full'}));self.assertIsNone(strict['result']['primary']);self.assertEqual(strict['result']['status'],'incomplete-coverage')
 def test_started_cancelled_postponed_games_excluded_and_schedule_rechecked(self):
  games=[game(1),{**game(2),'status':2},dict(game(3),statusText='Postponed')];self.setup(games=games);out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50}));self.assertEqual(len(self.calls),4);self.assertEqual(out['games'],1);self.schedule['games'][0]['status']=2
  with self.assertRaisesRegex(ValueError,'started'):self.service.verify(out['id'],out['result']['primary']['id'])
 def test_rescheduled_game_during_scan_never_claims_full_coverage(self):
  def scan(g,m,b):
   if g['id']==game(1)['id']:self.schedule['games'][0]['startsAt']='2026-10-24T02:00:00Z'
   return board(g,m,b),{}
  self.setup(scanner=scan);out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50}));self.assertFalse(out['coverageComplete']);self.assertTrue(all(l['gameId']==game(2)['id'] for l in out['result']['primary']['legs']))
 def test_concurrent_identical_requests_join_other_settings_rejected_and_cancel_supported(self):
  started=threading.Event();release=threading.Event()
  def blocked(g,m,b):started.set();release.wait(2);return board(g,m,b),{}
  self.setup(scanner=blocked);one=self.service.submit({'gameMode':'best-tonight'});started.wait(1);two=self.service.submit({'gameMode':'best-tonight'});self.assertEqual(one['id'],two['id'])
  with self.assertRaises(BlockingIOError):self.service.submit({'gameMode':'best-tonight','boost':70})
  self.service.cancel(one['id']);release.set();self.assertEqual(self.wait(one)['status'],'cancelled')
 def test_configuration_rejects_unknowns_nan_limits_arbitrary_paths_and_invalid_locks(self):
  for bad in [{'gameMode':'invalid'},{'nodePath':'/tmp/x'},{'minHit':float('nan')},{'book':'x'},{'metrics':['PTS','PTS']},{'maxRuntimeMs':20000},{'poolLimit':-1},{'positiveEdge':1},{'lockedLegs':[{'book':'bet365'}]},{'legCount':0},{'stake':True}]:
   with self.assertRaises(ValueError):validate(bad)
 def test_stale_slates_rejected_without_any_market_requests(self):
  self.setup();self.schedule['stale']=True;out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50}));self.assertEqual(out['status'],'error');self.assertEqual(self.calls,[])
 def test_copy_validation_rejects_newer_price_or_suspension(self):
  self.setup();out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50}));t=out['result']['primary'];self.assertEqual(len(self.service.verify(out['id'],t['id'])['legs']),3);l=t['legs'][0];b=board(next(g for g in self.games if g['id']==l['gameId']),l['metric']);b['pricesAt']=(NOW+timedelta(seconds=1)).isoformat();b['rows'][0]['american']=150;self.cache[(l['gameId'],l['metric'])]=[b]
  with self.assertRaisesRegex(ValueError,'newer'):self.service.verify(out['id'],t['id'])
 def test_background_schedule_refresh_is_joined_before_scanning(self):
  from unittest.mock import patch
  self.setup();old={**self.schedule,'fetchedAt':(NOW-timedelta(minutes=10)).isoformat(),'refreshing':True};counter=[0]
  def schedule():counter[0]+=1;return copy.deepcopy(old if counter[0]==1 else self.schedule)
  self.service.schedule=schedule
  with patch('parlay_service.time.sleep'):
   self.assertEqual(self.service.current_schedule()['fetchedAt'],NOW.isoformat())
  self.assertEqual(counter[0],2)
 def test_search_crossing_tipoff_or_price_expiry_cannot_return_an_actionable_ticket(self):
  def optimize(payload,node):
   r=node_optimize(payload,node)
   for g in self.schedule['games']:g['status']=2
   return r
  self.setup(optimizer=optimize);out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50}));self.assertEqual(out['result']['status'],'market-changed');self.assertIsNone(out['result']['primary']);self.assertFalse(out['result']['search']['provenOptimal'])
 def test_cached_suspension_is_not_hidden_by_older_provider_fetch_time(self):
  cache={(game(1)['id'],'PTS'):[board(game(1),'PTS'),board(game(1),'PTS',status='error',rows=[],finishedAt=NOW.timestamp()+1)]}
  self.setup(prior=cache);out=self.wait(self.service.submit({'gameMode':'best-tonight','legCount':3,'returnGoal':50}));self.assertTrue(any(c[1]=='PTS' and c[0]==game(1)['id'] for c in self.calls));self.assertEqual(out['status'],'ready')


 def test_same_game_default_only_loads_selected_game_and_copy_checks_identity(self):
  config={'gameId':game(1)['id']};self.assertEqual(validate(config)['gameMode'],'same-game')
  self.setup();out=self.wait(self.service.submit(config));self.assertEqual(out['result']['status'],'insufficient-candidates');self.assertIsNone(out['result']['primary']);self.assertEqual(len(self.calls),4);self.assertTrue(all(c[0]==game(1)['id'] for c in self.calls));self.assertTrue(out['coverageComplete'])
  out=self.wait(self.service.submit({**config,'legCount':3,'returnGoal':50}));self.assertEqual(out['result']['gameId'],game(1)['id']);t=out['result']['primary'];self.assertEqual({l['gameId'] for l in t['legs']},{game(1)['id']})
  self.assertEqual(len(self.service.verify(out['id'],t['id'])['legs']),3)
  self.service.jobs[out['id']]['result']['primary']['legs'][0]['gameId']=game(2)['id']
  with self.assertRaisesRegex(ValueError,'selected matchup'):self.service.verify(out['id'],t['id'])
 def test_conflicting_selected_game_locks_and_missing_selection_rejected_before_discovery(self):
  locks=[board(g,'PTS')['rows'][0] for g in [game(1),game(2)]]
  with self.assertRaisesRegex(ValueError,'multiple games'):validate({'gameId':game(1)['id'],'lockedLegs':locks})
  with self.assertRaisesRegex(ValueError,'Select a matchup'):validate({})
  with self.assertRaisesRegex(ValueError,'multiple games'):validate({'lockedLegs':locks,'gameMode':'best-tonight'})
 def test_unknown_started_or_finished_selected_game_never_falls_back_to_another_game(self):
  for selected,games in [(game(9)['id'],[game(1)]),(game(1)['id'],[{**game(1),'status':2},game(2)]),(game(1)['id'],[{**game(1),'status':3},game(2)])]:
   self.setup(games=games);out=self.wait(self.service.submit({'gameId':selected}));self.assertEqual(out['status'],'error');self.assertIn('selected matchup',out['error']);self.assertEqual(self.calls,[])
 def test_past_scheduled_tipoff_reports_the_specific_eastern_time_without_fetching_odds(self):
  now=datetime(2026,10,23,20,7,tzinfo=timezone.utc)
  self.setup(games=[{**game(99),'startsAt':'2026-10-23T20:00:00Z','away':{'abbreviation':'CHI'},'home':{'abbreviation':'MIL'}}])
  self.service.clock=lambda:now;self.schedule['fetchedAt']=now.isoformat()
  out=self.wait(self.service.submit({'gameId':game(99)['id']}));self.assertEqual(out['status'],'error');self.assertIn('CHI @ MIL',out['error']);self.assertIn('4:00 PM ET',out['error']);self.assertIn('do not model current totals or remaining minutes',out['error']);self.assertEqual(self.calls,[])
 def test_switching_selected_game_gets_its_own_scoped_pool(self):
  self.setup()
  for g in [game(1),game(2)]:
   out=self.wait(self.service.submit({'gameId':g['id'],'legCount':3,'returnGoal':50}));self.assertEqual(out['result']['search']['scope'],'selected-game');self.assertEqual({l['gameId'] for l in out['result']['primary']['legs']},{g['id']});self.assertEqual(out['progress']['total'],4)

 def test_quota_failure_keeps_market_reason_and_does_not_repeat_an_impossible_refresh(self):
  def scan(g,m,b):
   if m!='PTS':return board(g,m,b),{}
   out=board(g,m,b,warning='Quota exhausted',refreshError='The Odds API has no usage credits remaining.',refreshErrorCode='OUT_OF_USAGE_CREDITS');out['rows'][0]['priceStale']=True;return out,{}
  self.setup(scanner=scan);out=self.wait(self.service.submit({'gameId':game(1)['id']}));self.assertFalse(out['coverageComplete']);self.assertIsNone(out['result']['primary']);pts=next(v for v in out['coverage'] if v['metric']=='PTS');self.assertEqual(pts['errorCode'],'OUT_OF_USAGE_CREDITS');self.assertIn('no usage credits',pts['error']);self.assertEqual(pts['attempts'],1);self.assertEqual(out['progress']['verified'],3)

class PrivateApiTests(unittest.TestCase):
 def test_private_origin_validation_job_routes_body_limits_and_concurrency(self):
  import server,urllib.request,urllib.error,json
  from http.server import ThreadingHTTPServer
  from unittest.mock import patch
  fake=type('Fake',(),{'submit':lambda self,c:{'id':'00000000-0000-4000-8000-000000000001','status':'loading'},'get':lambda self,id:{'id':id,'status':'ready'},'verify':lambda self,id,ticket:{'legs':[]}})()
  http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start();base=f'http://127.0.0.1:{http.server_port}'
  def request(path,data=None,headers=None):
   h={'Content-Type':'application/json',**(headers or {})};req=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers=h)
   try:
    with urllib.request.urlopen(req) as r:return r.status,json.load(r)
   except urllib.error.HTTPError as r:return r.code,json.load(r)
  try:
   with patch.object(server,'PARLAY',fake):
    self.assertEqual(request('/api/parlay/optimize',{})[0],202)
    self.assertEqual(request('/api/parlay/optimize',{},headers={'Origin':'https://untrusted.example'})[0],403)
    self.assertEqual(request('/api/parlay/jobs/not-a-uuid')[0],400)
    self.assertEqual(request('/api/parlay/jobs/00000000-0000-4000-8000-000000000001')[0],200)
    self.assertEqual(request('/api/parlay/verify',{'jobId':'bad','ticketId':'x'})[0],400)
    with patch.object(fake,'submit',side_effect=BlockingIOError('Busy')):self.assertEqual(request('/api/parlay/optimize',{})[0],429)
    self.assertEqual(request('/api/parlay/optimize',{'extra':'x'*66000})[0],400)
  finally:http.shutdown();http.server_close();thread.join()
