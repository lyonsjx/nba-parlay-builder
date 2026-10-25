import unittest
import time
from unittest.mock import patch
from datetime import datetime,timezone
from points import PROP_CATEGORIES,canonical_name,normalize_milestones,match_players,screen_milestone,decimal_odds

NOW=datetime(2026,10,21,22,tzinfo=timezone.utc)

class MilestoneTests(unittest.TestCase):
 def test_only_fanduel_points_half_lines_map_to_exact_x_plus(self):
  outcomes=[{'name':'Over','description':'Player','point':19.5,'price':-110},{'name':'Under','description':'Player','point':19.5,'price':-110},{'name':'Over','description':'Player','point':20,'price':100},{'name':'Over','description':'Player','point':24.5,'price':0}]
  payload={'bookmakers':[{'key':'fanduel','markets':[{'key':'player_points_alternate','outcomes':outcomes}]},{'key':'draftkings','markets':[{'key':'player_points_alternate','outcomes':[{'name':'Over','description':'Other','point':14.5,'price':100}]}]}]}
  rows=normalize_milestones(payload)
  self.assertEqual(len(rows),1);self.assertEqual(rows[0]['threshold'],20)
  self.assertAlmostEqual(rows[0]['breakEven'],52.38095238)

 def test_accent_suffix_matching_is_exact_and_ambiguous_names_are_unmatched(self):
  self.assertEqual(canonical_name('Luka Dončić'),canonical_name('Luka Doncic'))
  self.assertEqual(canonical_name('Jimmy Butler III'),canonical_name('Jimmy Butler'))
  team={'id':'1','abbreviation':'LAL'}
  members=[{'id':'1','name':'Luka Dončić'},{'id':'2','name':'Gary Payton II'},{'id':'3','name':'Gary Payton'}]
  rows=match_players([{'name':'Luka Doncic'},{'name':'Gary Payton'}],[{'team':team,'players':members}])
  self.assertEqual(rows[0]['playerId'],'1');self.assertIsNone(rows[1]['playerId'])

 def test_points_only_keep_five_point_milestones(self):
  outcomes=[{'name':'Over','description':'Player','point':target-0.5,'price':-110} for target in range(1,51)]
  payload={'bookmakers':[{'key':'fanduel','markets':[{'key':'player_points_alternate','outcomes':outcomes}]}]}
  rows=normalize_milestones(payload)
  self.assertEqual([r['threshold'] for r in rows],list(range(5,51,5)))
  self.assertTrue(all(r['metric']=='PTS' for r in rows))

 def test_rebounds_threes_and_assists_only_keep_the_requested_milestones(self):
  expected={'REB':[2,4,6,8,10,12,14,16],'FG3M':list(range(1,9)),'AST':[2,4,6,8,10,12,14]}
  for metric,targets in expected.items():
   with self.subTest(metric=metric):
    outcomes=[{'name':'Over','description':'Player','point':target-0.5,'price':-110} for target in range(1,31)]
    payload={'bookmakers':[{'key':'fanduel','markets':[{'key':PROP_CATEGORIES[metric]['market'],'outcomes':outcomes}]}]}
    self.assertEqual([row['threshold'] for row in normalize_milestones(payload,metric)],targets)

 def test_each_category_only_uses_its_own_market_and_preserves_offered_targets(self):
  for metric,category in PROP_CATEGORIES.items():
   with self.subTest(metric=metric):
    point=19.5 if metric=='PTS' else 1.5
    payload={'bookmakers':[{'key':'fanduel','markets':[
     {'key':category['market'],'outcomes':[{'name':'Over','description':'Player','point':point,'price':150}]},
     {'key':'unrelated_market','outcomes':[{'name':'Over','description':'Wrong','point':9.5,'price':150}]},
    ]}]}
    rows=normalize_milestones(payload,metric)
    self.assertEqual(len(rows),1);self.assertEqual(rows[0]['metric'],metric)
    self.assertEqual(rows[0]['threshold'],20 if metric=='PTS' else 2)

 def test_all_split_hit_rates_use_the_selected_stat_including_combos(self):
  for metric,threshold in [('AST',6),('FG3M',3),('REB',8),('PRA',35),('PR',30),('PA',25),('RA',10),('STL',2),('BLK',2),('TOV',3)]:
   with self.subTest(metric=metric):
    row={'metric':metric,'threshold':threshold,'breakEven':50,'decimal':2,'team':'LAL','updatedAt':'2026-10-21T21:59:00Z'}
    games=[{'PTS':99,metric:threshold-1,'team':'LAL','date':'2026-10-20','venue':'home','opponent':'GSW'},
           {'PTS':0,metric:threshold,'team':'LAL','date':'2026-10-19','venue':'away','opponent':'BOS'}]
    result=screen_milestone(row,games,'GSW','home',NOW)
    for split in ('season','l5','l10','l20'):
     self.assertEqual(result[split],{'hits':1,'n':2,'pct':50})
    self.assertEqual(result['opponent']['hits'],0);self.assertEqual(result['venue']['hits'],0)

 def test_threshold_is_inclusive_and_low_samples_are_not_signals(self):
  row={'threshold':20,'breakEven':50,'decimal':2,'team':'LAL','updatedAt':'2026-10-21T21:59:00Z'}
  games=[{'PTS':20,'team':'LAL','date':'2026-10-20','venue':'home','opponent':'GSW'},{'PTS':19,'team':'LAL','date':'2026-10-19','venue':'away','opponent':'BOS'}]
  r=screen_milestone(row,games,'GSW','home',NOW)
  self.assertEqual(r['season'],{'hits':1,'n':2,'pct':50});self.assertEqual(r['opponent']['n'],1)
  self.assertEqual(r['tier'],'Small sample')

 def test_historical_value_compares_lower_bound_with_actual_break_even(self):
  row={'threshold':20,'breakEven':50,'decimal':2,'team':'LAL','updatedAt':'2026-10-21T21:59:00Z'}
  games=[{'PTS':25 if i<90 else 10,'team':'LAL','date':'2026-10-20','venue':'home','opponent':'GSW'} for i in range(100)]
  r=screen_milestone(row,games,'GSW','home',NOW)
  self.assertEqual(r['tier'],'Historical signal');self.assertGreater(r['conservativeEdge'],30)
  self.assertEqual(r['historicalEdge'],40);self.assertEqual(round(r['historicalROI']),80)
  r=screen_milestone({**row,'updatedAt':'2026-10-21T20:00:00Z'},games,'GSW','home',NOW)
  self.assertEqual(r['tier'],'Stale price')
  r=screen_milestone({**row,'team':'TOR'},games,'GSW','home',NOW)
  self.assertEqual(r['tier'],'Review');self.assertIn('Team changed since sample',r['flags'])

 def test_no_history_is_missing_not_zero_or_positive_value(self):
  row={'threshold':20,'breakEven':50,'decimal':2,'team':'LAL','updatedAt':'2026-10-21T21:59:00Z'}
  r=screen_milestone(row,[],'GSW','home',NOW)
  self.assertIsNone(r['historicalEdge']);self.assertIsNone(r['historicalROI']);self.assertEqual(r['tier'],'No history')

 def test_price_freshness_uses_the_last_successful_feed_check(self):
  row={'threshold':20,'breakEven':50,'decimal':2,'team':'LAL','updatedAt':'2026-10-21T18:00:00Z','checkedAt':'2026-10-21T21:59:00Z'}
  games=[{'PTS':25,'team':'LAL','date':'2026-10-20','venue':'home','opponent':'GSW'} for _ in range(30)]
  self.assertEqual(screen_milestone(row,games,'GSW','home',NOW)['tier'],'Historical signal')
  self.assertEqual(screen_milestone({**row,'priceStale':True},games,'GSW','home',NOW)['tier'],'Stale price')
  self.assertEqual(screen_milestone({**row,'checkedAt':'2026-10-21T18:00:00Z'},games,'GSW','home',NOW)['tier'],'Stale price')

 def test_decimal_odds_reject_invalid_values(self):
  self.assertAlmostEqual(decimal_odds(-200),1.5);self.assertEqual(decimal_odds(150),2.5)
  for value in (0,99,-99,float('nan'),float('inf')):
   with self.assertRaises(ValueError):decimal_odds(value)

 def test_board_polling_uses_a_snapshot_without_reloading_nba_data(self):
  import points_feed
  key='2026-10-21:game:2025-26:Regular Season:PTS'
  job={'status':'loading','rows':[],'finishedAt':time.time()}
  with patch.dict(points_feed.JOBS,{key:job},clear=True):
   result=points_feed.peek_board('game','2026-10-21','2025-26','Regular Season')
   self.assertEqual(result['status'],'loading')
   result['rows'].append({'changed':True})
   self.assertEqual(points_feed.JOBS[key]['rows'],[])
   self.assertIsNone(points_feed.peek_board('game','2026-10-22','2025-26','Regular Season'))
   self.assertIsNone(points_feed.peek_board('game','2026-10-21','2025-26','Regular Season','AST'))

 def test_feed_requests_and_caches_one_category_without_reusing_another(self):
  import points_feed
  from tempfile import TemporaryDirectory
  from pathlib import Path
  game={'id':'g','home':{'abbreviation':'LAL'},'away':{'abbreviation':'GSW'},'startsAt':'2026-10-22T02:00:00Z'}
  events=[{'id':'e','home_team':'Los Angeles Lakers','away_team':'Golden State Warriors','commence_time':game['startsAt']}]
  calls=[]
  def feed(path,params):
   if path.endswith('/events'):return events,'100'
   calls.append(params)
   return {'bookmakers':[{'key':'fanduel','markets':[{'key':params['markets'],'outcomes':[{'name':'Over','description':'Player','point':1.5,'price':-110}]}]}]},'99'
  with TemporaryDirectory() as directory,patch.object(points_feed,'CACHE',Path(directory)),patch.object(points_feed,'request_feed',side_effect=feed):
   assists=points_feed.load_prices(game,'2026-10-21','AST')
   threes=points_feed.load_prices(game,'2026-10-21','FG3M')
   self.assertEqual(assists['rows'][0]['metric'],'AST');self.assertEqual(threes['rows'][0]['metric'],'FG3M')
   self.assertEqual(points_feed.load_prices(game,'2026-10-21','AST'),assists)
  self.assertEqual([call['markets'] for call in calls],['player_assists_alternate','player_threes_alternate'])
  self.assertTrue(all(call['bookmakers']=='fanduel' for call in calls))

 def test_old_cached_prices_obey_new_rules_even_when_the_feed_is_unavailable(self):
  import points_feed,json
  from tempfile import TemporaryDirectory
  from pathlib import Path
  for metric,valid,invalid in [('PTS',20,22),('REB',16,18),('AST',14,16),('FG3M',8,9)]:
   with self.subTest(metric=metric),TemporaryDirectory() as directory,patch.object(points_feed,'CACHE',Path(directory)),patch.object(points_feed,'request_feed',side_effect=RuntimeError('Feed unavailable')) as feed:
    saved={'cachedAt':time.time(),'rows':[{'metric':metric,'threshold':valid},{'metric':metric,'threshold':invalid}]}
    path=Path(directory)/f'2026-10-21_g_{metric}_v2.json'
    path.write_text(json.dumps(saved))
    current=points_feed.load_prices({'id':'g'},'2026-10-21',metric)
    self.assertEqual([row['threshold'] for row in current['rows']],[valid]);feed.assert_not_called()
    saved['cachedAt']-=900;path.write_text(json.dumps(saved))
    fallback=points_feed.load_prices({'id':'g'},'2026-10-21',metric)
    self.assertTrue(fallback['stale']);self.assertEqual([row['threshold'] for row in fallback['rows']],[valid])

 def test_live_cache_uses_short_ttl_and_suspended_markets_keep_saved_contracts(self):
  import points_feed,json
  from tempfile import TemporaryDirectory
  from pathlib import Path
  game={'id':'g','status':2,'startsAt':'2020-01-01T00:00:00Z','home':{'abbreviation':'LAL'},'away':{'abbreviation':'GSW'}}
  self.assertEqual(points_feed.board_ttl(game),60)
  self.assertEqual(points_feed.board_ttl({**game,'status':3}),300)
  saved={'cachedAt':time.time()-120,'fetchedAt':'2026-10-22T02:00:00Z','rows':[{'metric':'AST','threshold':4,'american':150}]}
  event={'id':'e','home_team':'Los Angeles Lakers','away_team':'Golden State Warriors','commence_time':game['startsAt']}
  with TemporaryDirectory() as directory,patch.object(points_feed,'CACHE',Path(directory)),patch.object(points_feed,'request_feed',side_effect=[([event],None),({'bookmakers':[]},None)]) as feed:
   path=Path(directory)/'2026-10-21_g_AST_v2.json';path.write_text(json.dumps(saved))
   result=points_feed.load_prices(game,'2026-10-21','AST')
   self.assertTrue(result['marketUnavailable']);self.assertTrue(result['stale'])
   self.assertEqual(result['fetchedAt'],saved['fetchedAt'])
   self.assertEqual(result['rows'],saved['rows'])
   self.assertEqual(json.loads(path.read_text())['rows'],saved['rows'])
   self.assertEqual(feed.call_count,2)

if __name__=='__main__':unittest.main()
