"""Automatic boost recovery, without price/model or optimizer changes."""
import copy,json,time,unittest
from unittest.mock import patch
from datetime import timedelta
from slate_boost import market_problem
from parlay_service import shared_board_loader
import test_slate_boost as fixtures

class RefreshTests(unittest.TestCase):
 setUp=fixtures.ServiceTests.setUp
 add=fixtures.ServiceTests.add
 def test_old_persisted_loading_does_not_mask_completed_job(self):
  g=self.games[0];old=self.scan(g,'PTS','2026-10-23','2026-27','Regular Season','fanduel',{},lambda:False)[0];old['status']='loading';old['pricesAt']=(self.now-timedelta(hours=1)).isoformat();old['finishedAt']-=3600
  self.service.store.board('2026-10-23','fanduel',g['id'],'PTS',old);p=self.add();self.service.tick()
  e=self.service.store.latest(p['id']);self.assertTrue(e['coverageComplete']);self.assertIsNotNone(e['leaderGameId'])
 def test_partial_jobs_not_persisted_and_completion_adopted_without_another_scan(self):
  scan=self.scan
  def loading(*args):
   b,d=scan(*args);b['status']='loading';return b,{'error':'Market loading timed out or was cancelled'}
  self.parlay.scanner=loading;p=self.add();self.service.tick();self.assertFalse(self.service.store.boards('2026-10-23','fanduel'))
  for g in self.games:
   for m in ('PTS','REB','AST','FG3M'):
    b,_=scan(g,m,'2026-10-23','2026-27','Regular Season','fanduel',{},lambda:False);self.priors.setdefault('fanduel',{})[(g['id'],m)]=[b]
  self.calls.clear();self.service.tick();self.assertFalse(self.calls);self.assertTrue(self.service.store.latest(p['id'])['coverageComplete'])
 def test_automatic_configuration_does_not_use_manual_reserve(self):
  seen=[]
  def scan(*args):seen.append(args[6]);return self.scan(*args)
  self.parlay.scanner=scan;self.add();self.service.tick();self.assertTrue(seen);self.assertTrue(all(c['automatic'] is True for c in seen))
 def test_shared_loader_passes_automatic_budget_to_existing_feed(self):
  loader=shared_board_loader(None,None)
  with patch('points_feed.get_board',return_value={'status':'ready'}) as get:
   loader(self.games[0],'PTS','2026-10-23','2026-27','Regular Season','fanduel',{'marketTimeoutSeconds':1,'automatic':True},lambda:False)
   self.assertIs(get.call_args.kwargs['refresh'],False)
   loader(self.games[0],'PTS','2026-10-23','2026-27','Regular Season','fanduel',{'marketTimeoutSeconds':1},lambda:False)
   self.assertIs(get.call_args.kwargs['refresh'],True)
 def test_provider_failure_retries_without_user_action_and_respects_cooldown(self):
  self.mode={'missing':'AST'};p=self.add();self.service.tick();first=self.service.store.latest(p['id']);count=len(self.calls);self.service.tick();self.assertEqual(len(self.calls),count)
  self.mode={};self.service.retry={k:0 for k in self.service.retry};self.service.tick();self.assertGreater(len(self.calls),count);self.assertTrue(self.service.store.latest(p['id'])['coverageComplete']);self.assertEqual(self.service.store.evaluation(first['id']),first)
 def test_incomplete_exhausted_evaluation_is_not_cached_forever(self):
  self.mode={'missing':'AST'};p=self.add(returnGoal=1e6);self.service.tick();first=self.service.store.latest(p['id']);self.assertTrue(first['searchComplete']);self.assertFalse(first['coverageComplete'])
  self.service.last_attempt[p['id']]=time.monotonic()-301;self.service.tick();self.assertNotEqual(self.service.store.latest(p['id'])['id'],first['id'])
 def test_report_names_automatic_wait_and_never_calls_provider(self):
  self.add();self.busy=True;self.service.tick();r=self.service.report();self.assertIn('resume automatically',r['updates']['fanduel']['message']);self.assertFalse(self.calls)
 def test_report_distinguishes_prices_history_and_provider_limits(self):
  self.add();self.mode={'stale':'AST'};self.service.tick();r=self.service.report();self.assertEqual(r['updates']['fanduel']['state'],'prices');self.assertIn('prop prices',r['updates']['fanduel']['message'])
  self.assertEqual(market_problem({'pricesAt':self.now.isoformat(),'rows':[{'playerId':1,'recommendation':{'status':'loading'}}]},None,self.now)['kind'],'history')
  self.assertEqual(market_problem({'refreshErrorCode':'FANLINE_RATE_LIMIT'},None,self.now)['kind'],'provider-delay')
 def test_daily_quota_waits_for_reset_and_names_the_limit(self):
  reset=(self.now+timedelta(hours=2)).isoformat()
  def quota(*args):
   b,_=self.scan(*args);b.update(status='error',refreshErrorCode='FANLINE_DAILY_LIMIT',feedUsage={'resetAt':reset});return b,{}
  self.parlay.scanner=quota;self.add();self.service.tick();r=self.service.report();self.assertEqual(r['updates']['fanduel']['state'],'daily-limit');self.assertEqual(r['updates']['fanduel']['nextRetryAt'],reset);self.assertTrue(all(v>time.monotonic()+7100 for v in self.service.retry.values()))
 def test_no_games_gets_a_definitive_automatic_status(self):
  self.games=[];self.add();self.service.tick();self.assertEqual(self.service.report()['updates']['fanduel']['state'],'complete')
 def test_active_status_names_the_work(self):
  self.add();self.service.active=True;self.service.health={'phase':'markets','book':'fanduel'}
  self.assertIn('prices and player history',self.service.report()['updates']['fanduel']['message'])
 def test_newer_suspension_stays_unusable(self):
  self.add();g=self.games[0];b,_=self.scan(g,'PTS','2026-10-23','2026-27','Regular Season','fanduel',{},lambda:False);b.update(status='error',rows=[],finishedAt=self.now.timestamp()+100);self.priors['fanduel']={(g['id'],'PTS'):[b]};self.service.tick();self.assertFalse(self.service.store.latest(self.service.store.list()[0]['id'])['coverageComplete'])
if __name__=='__main__':unittest.main()
