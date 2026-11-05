import unittest,tempfile,copy,shutil,threading,time,json,uuid
from pathlib import Path
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from selected_game_lab import SelectedGameLab,settings_config
from parlay_service import ParlayService
from sgp_feedback import CompatibilityStore
from sgp_pricing_intelligence import quick_quote
from test_parlay_service import NOW,game,board

class SelectedLabTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.now=NOW;self.games=[game(1),game(2)];self.schedule={'date':'2026-10-23','season':'2026-27','fetchedAt':NOW.isoformat(),'games':self.games};self.priors={};self.scans=[]
  for book in ('fanduel','bet365'):self.priors[book]={(g['id'],m):[{**board(g,m,book),'sourceProvider':'fanlinewire'}] for g in self.games for m in ('PTS','REB','AST','FG3M')}
  self.compat=CompatibilityStore(self.root/'compat.db',clock=lambda:self.now)
  def scan(g,m,day,season,kind,book,cfg,cancel):self.scans.append((g['id'],m,book,cfg));return copy.deepcopy(self.priors[book][(g['id'],m)][0]),{}
  self.parlay=ParlayService(lambda:self.schedule,scan,lambda day,book:copy.deepcopy(self.priors[book]),lambda:shutil.which('node'),clock=lambda:self.now,evidence_loader=self.compat.list)
  self.lab=SelectedGameLab(self.parlay,self.root/'auto.db',lambda:self.schedule,self.compat,clock=lambda:self.now)
 def select(self,book='fanduel',index=0):self.lab.select(book,self.games[index]['id']);self.lab.maintain();return self.lab.report(book,self.games[index]['id'])
 def test_new_frontier_captures_minutes_shadow_but_unchanged_view_does_not(self):
  from exact_shadow import ExactShadow
  from test_shadow import history,final
  from recommendations import assess_leg,model_context
  cur,prior=history()
  for boards in self.priors['fanduel'].values():
   for b in boards:
    for row in b['rows']:
     row['breakEven']=100/row['decimal'];row['threshold']={'PTS':20,'REB':6,'AST':4,'FG3M':2}[row['metric']]
     row['recommendation']=assess_leg(row,model_context(self.schedule['date'],b['game']),cur,prior,now=self.now)
  shadow=ExactShadow(self.root/'exact.db',lambda pid,s,k:cur if s=='2026-27' else prior,lambda *a:None,clock=lambda:self.now)
  self.parlay.on_ready=shadow.capture
  first=self.select();self.assertIsNone(first['error']);self.assertTrue(first['run']['primary'])
  capture=first['run']['shadow'];self.assertEqual(capture['status'],'saved',capture);self.assertGreater(capture['stored'],0)
  records=shadow.store.records();self.assertEqual(len(records),capture['stored']);self.assertTrue(all(r['commitReceipt']['eligible'] for r in records))
  self.assertTrue(all(r['cohort']['captureSource']=='selected-game-lab-v1' for r in records))
  self.assertTrue(all('selected_game_lab.py' in r['cohort']['sourceHashes'] for r in records))
  before={r['id']:r['baseline'] for r in records};self.select()
  self.assertEqual({r['id']:r['baseline'] for r in shadow.store.records()},before)
  self.now+=timedelta(seconds=5);self.schedule['fetchedAt']=self.now.isoformat()
  for boards in self.priors['fanduel'].values():
   for b in boards:
    b['pricesAt']=self.now.isoformat()
    for row in b['rows']:row['checkedAt']=self.now.isoformat()
  fresh=self.select();self.assertNotEqual(fresh['run']['id'],first['run']['id']);self.assertGreater(len(shadow.store.records()),len(before))
 def test_capture_failure_is_durable_visible_and_does_not_change_ticket(self):
  def fail(job):raise RuntimeError('synthetic archive unavailable')
  self.parlay.on_ready=fail
  out=self.select();self.assertTrue(out['run']['primary']);self.assertEqual(out['run']['shadow']['status'],'failed')
  with self.lab.db() as db:stored=json.loads(db.execute('SELECT payload FROM runs WHERE id=?',(out['run']['id'],)).fetchone()[0])
  self.assertIn('synthetic archive unavailable',stored['shadow']['errors'])
 def test_capture_cap_is_not_reported_as_saved(self):
  self.parlay.on_ready=lambda job:{'receipts':[{'status':'daily-cap'}]}
  out=self.select();self.assertEqual(out['run']['shadow']['status'],'capped');self.assertEqual(out['run']['shadow']['stored'],0)
 def test_capture_crossing_tipoff_never_publishes_actionable_frontier(self):
  def capture(job):self.now+=timedelta(days=1);return {'receipts':[]}
  self.parlay.on_ready=capture;out=self.select();self.assertIsNone(out['run']);self.assertIn('changed during comparison',self.lab.progress['message'])
 def test_no_implicit_slate_optimization_and_readonly_get(self):
  self.lab.maintain();self.assertIsNone(self.lab.report('fanduel')['run']);self.assertEqual(self.scans,[])
  r=self.select();self.assertIsNone(self.lab.last_error,r);self.assertEqual(len(r['run']['games']),1);self.assertEqual(r['gameId'],game(1)['id']);self.assertTrue(all(l['gameId']==r['gameId'] for t in [r['run']['primary'],*r['run']['games'][0]['result']['alternatives']] if t for l in t['legs']));self.assertFalse(r['stale']);self.assertEqual(self.scans,[])
 def test_selected_game_never_loads_unrelated_research_payloads(self):
  from unittest.mock import Mock
  expected=self.select()['run']['primary']
  calls=[]
  def scoped(day,book,gid):
   calls.append((day,book,gid))
   return {k:copy.deepcopy(v) for k,v in self.priors[book].items() if k[0]==gid}
  self.parlay.scoped_prior=scoped
  self.parlay.prior=Mock(side_effect=AssertionError('Selected-game view loaded the entire slate'))
  self.parlay.cache[(self.schedule['date'],'fanduel',game(2)['id'],'PTS')]=Mock(__deepcopy__=Mock(side_effect=AssertionError('Copied an unrelated UI board')))
  report=self.select()
  self.assertIsNone(report['error']);self.assertFalse(report['stale'])
  self.assertEqual(report['run']['primary']['id'],expected['id'])
  self.assertEqual(report['run']['primary']['probability'],expected['probability'])
  self.lab.verify(report['run']['id'],report['run']['primary']['id'])
  self.assertTrue(calls);self.assertTrue(all(gid==game(1)['id'] for _,_,gid in calls))
  self.parlay.prior.assert_not_called()
 def test_http_lab_uses_current_schedule_without_mutating_research_snapshot(self):
  from automatic_http import attach_automatic
  from types import SimpleNamespace
  old={**copy.deepcopy(self.schedule),'fetchedAt':(NOW-timedelta(minutes=8)).isoformat()}
  research=SimpleNamespace(schedule=old,maintenance=None,health={},state=SimpleNamespace(owns=lambda _:True),owner='fixture')
  handler=attach_automatic(type('Base',(),{}),self.parlay,self.root,research)
  self.addCleanup(handler.automatic_executor.shutdown)
  lab=handler.automatic;lab.clock=lambda:self.now
  lab.select('fanduel',game(1)['id']);lab.future.result(5)
  self.assertIsNone(lab.last_error);self.assertTrue(lab.report('fanduel',game(1)['id'])['run']['primary'])
  self.assertIs(research.schedule,old);self.assertEqual(self.scans,[])
  # The same boundary still rejects genuinely stale current input.
  self.schedule['fetchedAt']=old['fetchedAt'];lab.select('fanduel',game(1)['id']);lab.future.result(5)
  self.assertIn('refreshing',lab.last_error);self.assertTrue(lab.progress['terminal'])
 def test_book_game_cache_keys_and_switch_back_reuses_search(self):
  a=self.select();b=self.select(index=1);c=self.select('bet365',index=1);self.assertNotEqual(a['run']['inputHash'],b['run']['inputHash']);self.assertNotEqual(c['run']['inputHash'],b['run']['inputHash']);again=self.select();self.assertEqual(again['run']['id'],a['run']['id']);self.assertTrue(self.lab.progress['cached']);self.assertEqual(self.lab.report('bet365',game(1)['id'])['run'],None)
 def test_changed_odds_invalidates_and_fresh_copy_revalidates(self):
  r=self.select();t=r['run']['primary'];self.assertTrue(t);self.lab.verify(r['run']['id'],t['id']);l=t['legs'][0];self.priors['fanduel'][(l['gameId'],l['metric'])][0]['rows'][0]['american']=-125
  self.assertTrue(self.lab.report('fanduel',game(1)['id'])['stale'])
  with self.assertRaises(ValueError):self.lab.verify(r['run']['id'],t['id'])
 def test_automatic_selected_category_refresh_and_cooldown(self):
  self.priors['fanduel'][(game(1)['id'],'AST')][0]['pricesAt']=(NOW-timedelta(minutes=20)).isoformat()
  self.priors['fanduel'][(game(1)['id'],'AST')][0]['rows'][0]['checkedAt']=(NOW-timedelta(minutes=20)).isoformat()
  self.select();self.assertEqual([(g,m,b) for g,m,b,c in self.scans],[(game(1)['id'],'AST','fanduel')]);self.assertTrue(self.scans[0][3]['automatic']);self.lab.maintain();self.assertEqual(len(self.scans),1)
 def test_another_viewer_does_not_cancel_first_game(self):
  import selected_game_worker
  from unittest.mock import patch
  original=selected_game_worker.solve
  def changed(rows,c,node,remaining,cancel):self.lab.select('fanduel',game(2)['id']);return original(rows,c,node,remaining,lambda:False)
  self.lab.select('fanduel',game(1)['id'])
  with patch('selected_game_worker.solve',side_effect=changed):self.lab.maintain()
  self.assertTrue(self.lab.report('fanduel',game(1)['id'])['run']);self.lab.maintain();self.assertTrue(self.lab.report('fanduel',game(2)['id'])['run'])
 def test_started_game_and_saved_lock_other_game_not_actionable(self):
  self.games[0]['status']=2;r=self.select();self.assertIsNone(r['run']);self.assertIn('pregame',r['error'])
  self.games[0]['status']=1;lock=self.priors['fanduel'][(game(2)['id'],'PTS')][0]['rows'][0];self.lab.save('fanduel',{'lockedLegs':[lock]});r=self.select();self.assertIn('another game',r['error'])
 def test_quote_feedback_records_exact_identity_without_wager_writes(self):
  r=self.select();t=r['run']['primary'];self.assertTrue(t)
  q=quick_quote({'jobId':r['run']['id'],'ticketId':t['id'],'requestId':str(uuid.uuid4()),'american':775,'allLegsAccepted':True},self.compat,self.lab,clock=lambda:self.now)
  self.assertEqual(q['observation']['gameId'],game(1)['id']);self.assertEqual(len(self.lab.report('fanduel',game(1)['id'])['evidence']),1);self.assertFalse((self.root/'bets.sqlite3').exists())
  self.assertFalse(self.lab.report('fanduel',game(1)['id'])['stale'],'A quote-only acceptance must not disable or recompute unchanged recommendations')
 def test_guard_preserves_cache_no_work_and_settings_validation(self):
  r=self.select();self.lab.guard=lambda:'collection';self.lab.select('fanduel',game(2)['id']);self.lab.maintain();self.assertIsNone(self.lab.report('fanduel',game(2)['id'])['run']);self.assertEqual(self.lab.report('fanduel',game(1)['id'])['run']['id'],r['run']['id'])
  for d in ({'minimumReturn':float('nan')},{'higherPayoutMinProbability':101},{'maxRuntimeMs':30001},{'minimumReturn':True}):self.assertRaises(ValueError,settings_config,d)
 def test_reuses_existing_single_executor_and_coalesces_requests(self):
  pool=ThreadPoolExecutor(max_workers=1);self.addCleanup(pool.shutdown);barrier=threading.Event();started=threading.Event()
  def occupied():started.set();barrier.wait(2)
  pool.submit(occupied);started.wait(1);self.lab.dispatch=pool.submit
  self.lab.select('fanduel',game(1)['id']);self.lab.select('bet365',game(2)['id']);self.lab.select('fanduel',game(2)['id']);barrier.set();self.lab.future.result(5)
  self.assertTrue(self.lab.report('fanduel',game(2)['id'])['run']);self.assertTrue(self.lab.report('fanduel',game(1)['id'])['run']);self.assertTrue(self.lab.report('bet365',game(2)['id'])['run'])
 def test_late_scratch_invalidates_cached_search_without_adjusting_probability(self):
  r=self.select();t=r['run']['primary'];pid=t['legs'][0]['playerId'];original=t['legs'][0]['recommendation']['estimatedHit']
  def context(row,game=None):
   row=copy.deepcopy(row)
   if row.get('playerId')==pid:row['pregame']={'availability':{'confirmedUnavailable':True,'blockedUntil':(NOW+timedelta(hours=2)).isoformat()}}
   return row
  self.parlay.context=context;self.assertTrue(self.lab.report('fanduel',game(1)['id'])['stale'])
  with self.assertRaisesRegex(ValueError,'Out'):self.lab.verify(r['run']['id'],t['id'])
  self.lab.select('fanduel',game(1)['id']);self.lab.maintain();run=self.lab.report('fanduel',game(1)['id'])['run'];self.assertTrue(all(l['playerId']!=pid for candidate in [run['primary'],*run['games'][0]['result']['alternatives']] if candidate for l in candidate['legs']));self.assertEqual(t['legs'][0]['recommendation']['estimatedHit'],original)
 def test_transport_context_checks_do_not_append_research_runs(self):
  r=self.select();self.parlay.context=lambda row,game=None:{**row,'pregame':{'assessedAt':self.now.isoformat(),'availability':{'status':'Unknown'}}};self.now+=timedelta(seconds=1);self.lab.select('fanduel',game(1)['id']);self.lab.maintain()
  self.assertIsNone(self.lab.last_error);self.assertEqual(self.lab.progress['outcome'],'ready');self.assertTrue(self.lab.progress['cached'])
  self.assertEqual(self.lab.report('fanduel',game(1)['id'])['run']['id'],r['run']['id'])
  self.assertEqual(self.lab.report('fanduel',game(1)['id'])['run']['primary']['legs'][0]['pregame']['availability']['status'],'Unknown')
 def test_fresh_observation_reuses_search_after_old_price_stamp_ages(self):
  from unittest.mock import patch
  r=self.select();self.now+=timedelta(minutes=16);self.schedule['fetchedAt']=self.now.isoformat()
  for boards in self.priors['fanduel'].values():
   for b in boards:
    b['pricesAt']=self.now.isoformat()
    for row in b['rows']:row['checkedAt']=self.now.isoformat()
  self.lab.select('fanduel',game(1)['id'])
  with patch('selected_game_worker.solve',side_effect=AssertionError('Unchanged decision inputs should reuse search')):self.lab.maintain()
  current=self.lab.report('fanduel',game(1)['id']);self.assertIsNone(current['error']);self.assertFalse(current['stale']);self.assertTrue(self.lab.progress['cached'])
  self.assertEqual(current['run']['primary']['id'],r['run']['primary']['id']);self.assertEqual(current['run']['primary']['probability'],r['run']['primary']['probability'])
  self.assertNotEqual(current['run']['id'],r['run']['id']);self.assertTrue(all(l['checkedAt']==self.now.isoformat() for l in current['run']['primary']['legs']))
  self.lab.verify(current['run']['id'],current['run']['primary']['id'])
 def test_cached_result_cannot_substitute_a_different_model_or_contract(self):
  r=self.select()
  with self.lab.db() as db:
   key,payload=db.execute("SELECT key,payload FROM game_cache WHERE key LIKE 'frontier:%'").fetchone()
   altered=json.loads(payload);altered['primary']['legs'][0]['recommendation']['estimatedHit']=99
   db.execute('UPDATE game_cache SET payload=? WHERE key=?',(json.dumps(altered),key))
  self.lab.select('fanduel',game(1)['id']);self.lab.maintain();self.assertEqual(self.lab.progress['status'],'failed');self.assertIn('snapshot',self.lab.last_error)
  self.assertEqual(self.lab.report('fanduel',game(1)['id'])['run']['id'],r['run']['id'])
 def test_expired_prices_without_new_observation_cannot_reuse_ticket(self):
  r=self.select();self.assertTrue(r['run']['primary']);self.now+=timedelta(minutes=16);self.schedule['fetchedAt']=self.now.isoformat()
  self.lab.select('fanduel',game(1)['id']);self.lab.maintain();current=self.lab.report('fanduel',game(1)['id'])
  self.assertIsNone(current['error']);self.assertIsNone(current['run']['primary']);self.assertFalse(self.lab.progress['cached'])
  self.assertTrue(all(row['checkedAt']==NOW.isoformat() for boards in self.priors['fanduel'].values() for b in boards for row in b['rows']))
 def test_partial_incumbent_is_validated_and_published_with_bounded_startup_allowance(self):
  import selected_game_worker
  from unittest.mock import patch
  original=selected_game_worker.solve;seen=[]
  def partial(rows,c,node,remaining,cancel):
   seen.append(remaining);result=original(rows,c,node,remaining,cancel);result['status']='timed-out';result['search'].update(timedOut=True,proven=False,checkpointUsed=True);return result
  with patch('selected_game_worker.solve',side_effect=partial):r=self.select()
  self.assertIsNone(r['error']);self.assertTrue(r['run']['primary']);self.assertFalse(r['run']['searchProven']);self.assertEqual(self.lab.progress['outcome'],'ready');self.assertIn('Best available',self.lab.progress['message']);self.assertGreater(seen[0],5.5);self.assertLessEqual(seen[0],14.5)
 def test_partial_empty_search_does_not_claim_infeasibility(self):
  from unittest.mock import patch
  result={'status':'timed-out','primary':None,'alternatives':[],'search':{'proven':False,'timedOut':True}}
  with patch('selected_game_worker.solve',return_value=result):r=self.select()
  self.assertIsNone(r['error']);self.assertIsNotNone(r['run']);self.assertEqual(self.lab.progress['outcome'],'search-limited');self.assertIn('does not establish',self.lab.progress['message'])
 def test_partial_invalid_ticket_cannot_publish(self):
  import selected_game_worker
  from unittest.mock import patch
  original=selected_game_worker.solve
  def corrupt(rows,c,node,remaining,cancel):
   r=original(rows,c,node,remaining,cancel);r['primary']['legs'][0]['gameId']=game(2)['id'];r['search']['checkpointUsed']=True;return r
  with patch('selected_game_worker.solve',side_effect=corrupt):r=self.select()
  self.assertIsNone(r['run']);self.assertEqual(self.lab.progress['status'],'failed')
