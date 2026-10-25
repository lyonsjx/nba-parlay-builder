import copy,json,os,threading,time,unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch,Mock
import requests
import fanline_feed as f
import points_feed
NOW='2026-10-23T19:32:00Z';EPOCH=f.instant(NOW).timestamp()
GAME={'id':'0022600099','startsAt':'2026-10-23T20:00:00Z','status':1,'away':{'abbreviation':'CHI'},'home':{'abbreviation':'MIL'}}
def market(code='TO_SCORE_20+_POINTS',name='To Score 20+ Points',**extra):
 return {**dict(event_id='123',market_id='734.123',league='nba',category='player_prop',period='game',away_team='Chicago Bulls',home_team='Milwaukee Bucks',start_time='2026-10-23T20:10:00Z',market_type=code,market_name=name,status='OPEN',inplay=False,updated_at=NOW,selections=[{'selection_id':'12','name':'Tre Jones','american':-200,'decimal':1.5,'status':'ACTIVE'}]),**extra}
def payload(rows=None):return {'ok':True,'state':'nj','sequence':22,'markets':rows if rows is not None else [market()]}
def response(data=None,status=200):return Mock(status_code=status,ok=status==200,content=b'{}',json=Mock(return_value=payload() if data is None else data))

class FanlineTests(unittest.TestCase):
 def test_native_full_game_milestones_and_source_identity(self):
  for metric,code,label,target in [('PTS','TO_SCORE_20+_POINTS','To Score 20+ Points',20),('REB','TO_RECORD_6+_REBOUNDS','To Record 6+ Rebounds',6),('AST','TO_RECORD_4+_ASSISTS','To Record 4+ Assists',4),('FG3M','1+_MADE_THREES','1+ Made Threes',1)]:
   rows,event,present=f.normalize([market(code,label)],GAME,metric,NOW);self.assertTrue(present);self.assertEqual(event,'123');self.assertEqual(len(rows),1);r=rows[0];self.assertEqual((r['book'],r['metric'],r['threshold'],r['american']),('fanduel',metric,target,-200));self.assertEqual(r['sourceProvider'],'fanlinewire');self.assertEqual(r['checkedAt'],NOW)
 def test_rejects_periods_ou_unrequested_targets_names_and_ambiguous_events(self):
  for m in [market(period='1q'),market(category='other'),market('PLAYER_A_TOTAL_POINTS','Tre Jones - Total Points'),market('TO_SCORE_22+_POINTS','To Score 22+ Points'),market('TO_SCORE_20+_POINTS','To Score 25+ Points'),market('PLAYER_TO_SCORE_5+_POINTS_IN_EACH_QUARTER','To Score 5+ Points In Each Quarter')]:self.assertEqual(f.normalize([m],GAME,'PTS',NOW)[0],[])
  for m in [market(league='wnba'),market(away_team='Boston Celtics'),market(start_time='2026-10-24T20:10:00Z')]:
   with self.assertRaises(f.FeedError):f.normalize([m],GAME,'PTS',NOW)
  with self.assertRaises(f.FeedError):f.normalize([market(),market(event_id='456')],GAME,'PTS',NOW)
  self.assertEqual(f.normalize([market(),market(market_id='734.124')],GAME,'PTS',NOW)[0],[])
 def test_unpriced_and_invalid_selections_are_excluded_and_suspensions_are_retained_as_unavailable(self):
  for price in [None,True,1,-99,float('nan'),float('inf')]:
   m=market();m['selections'][0]['american']=price;self.assertEqual(f.normalize([m],GAME,'PTS',NOW)[0],[])
  for change in [{'status':'SUSPENDED'},{'inplay':True}]:self.assertTrue(f.normalize([market(**change)],GAME,'PTS',NOW)[0][0]['offerUnavailable'])
  m=market();m['selections'][0]['status']='SUSPENDED';self.assertTrue(f.normalize([m],GAME,'PTS',NOW)[0][0]['offerUnavailable'])
 def test_one_snapshot_is_shared_by_all_categories_and_games_and_explicit_refresh_respects_minute_floor(self):
  with TemporaryDirectory() as d,patch.object(f,'CACHE',Path(d)),patch.dict(os.environ,{'FANLINEWIRE_API_KEY':'private-test-key'}),patch.object(f.time,'time',return_value=EPOCH),patch.object(f.requests,'get',return_value=response()) as get:
   first,meter=f.snapshot();self.assertEqual(meter['appRequestsToday'],1)
   for _ in range(12):f.snapshot();f.snapshot(True)
   self.assertEqual(get.call_count,1);first['data']['markets'].clear();self.assertEqual(len(f.snapshot()[0]['data']['markets']),1)
   with patch.object(f.time,'time',return_value=EPOCH+61):f.snapshot(True)
   self.assertEqual(get.call_count,2)
   with patch.object(f.time,'time',return_value=EPOCH+601):f.snapshot()
   self.assertEqual(get.call_count,2) # 540 seconds since the explicit refresh
 def test_persistent_daily_cap_reserves_manual_requests_and_survives_restart(self):
  with TemporaryDirectory() as d,patch.object(f,'CACHE',Path(d)),patch.dict(os.environ,{'FANLINEWIRE_API_KEY':'private-test-key'}),patch.object(f.time,'time',return_value=EPOCH),patch.object(f.requests,'get',return_value=response()) as get:
   f.snapshot();p=Path(d)/'usage.json';s=json.loads(p.read_text());s['requests']=70;p.write_text(json.dumps(s));(Path(d)/'board.json').unlink()
   with self.assertRaisesRegex(f.FeedError,'reserved'):f.snapshot()
   f.snapshot(True);self.assertEqual(json.loads(p.read_text())['requests'],71)
   s=json.loads(p.read_text());s['requests']=90;p.write_text(json.dumps(s));(Path(d)/'board.json').unlink()
   with self.assertRaisesRegex(f.FeedError,'daily app'):f.snapshot(True)
   self.assertEqual(get.call_count,2)
   with patch.object(f.time,'time',return_value=EPOCH+86400):self.assertEqual(f.snapshot()[1]['appRequestsToday'],1)
 def test_concurrent_calls_share_one_request(self):
  with TemporaryDirectory() as d,patch.object(f,'CACHE',Path(d)),patch.dict(os.environ,{'FANLINEWIRE_API_KEY':'private-test-key'}),patch.object(f.time,'time',return_value=EPOCH),patch.object(f.requests,'get',return_value=response()) as get:
   threads=[threading.Thread(target=f.snapshot) for _ in range(8)]
   for t in threads:t.start()
   for t in threads:t.join()
   self.assertEqual(get.call_count,1)
 def test_rate_limits_auth_and_network_failures_back_off_without_leaking_credentials(self):
  for error in [response(status=429),response(status=401),response(status=500)]:
   with TemporaryDirectory() as d,patch.object(f,'CACHE',Path(d)),patch.dict(os.environ,{'FANLINEWIRE_API_KEY':'PRIVATE'}),patch.object(f.time,'time',return_value=EPOCH),patch.object(f.requests,'get',return_value=error) as get:
    for _ in range(2):
     with self.assertRaises(f.FeedError) as caught:f.snapshot()
     self.assertNotIn('PRIVATE',str(caught.exception))
    self.assertEqual(get.call_count,1);self.assertNotIn('PRIVATE',(Path(d)/'usage.json').read_text())
 def test_failed_refresh_preserves_cached_time_and_rows_as_stale(self):
  with TemporaryDirectory() as d,patch.object(f,'CACHE',Path(d)),patch.dict(os.environ,{'FANLINEWIRE_API_KEY':'test'}),patch.object(f.time,'time',return_value=EPOCH),patch.object(f.requests,'get',return_value=response()):
   first=f.load_prices(GAME,'2026-10-23','PTS');self.assertEqual(len(first['rows']),1)
   with patch.object(f.time,'time',return_value=EPOCH+1200),patch.object(f.requests,'get',side_effect=requests.Timeout('URL with PRIVATE')):
    saved=f.load_prices(GAME,'2026-10-23','PTS');self.assertTrue(saved['stale']);self.assertEqual(saved['fetchedAt'],first['fetchedAt']);self.assertEqual(saved['rows'],first['rows']);self.assertNotIn('PRIVATE',saved['warning'])
 def test_unsupported_combo_market_is_explicit_and_does_not_spend_a_request(self):
  with TemporaryDirectory() as d,patch.object(f,'CACHE',Path(d)),patch.object(f.requests,'get') as get:
   r=f.load_prices(GAME,'2026-10-23','PRA');self.assertFalse(r['emptyConfirmed']);self.assertIn('does not currently provide',r['warning']);get.assert_not_called()
 def test_enabled_adapter_never_automatically_spends_old_odds_api_credits(self):
  with patch.dict(os.environ,{'FANDUEL_ODDS_SOURCE':'fanlinewire'}),patch.object(f,'load_prices',return_value={'rows':[]}) as load,patch.object(points_feed,'request_feed') as old:
   self.assertEqual(points_feed.load_prices(GAME,'2026-10-23','PTS'),{'rows':[]});load.assert_called_once();old.assert_not_called();self.assertIn('FanLine Wire',points_feed.fanduel_source())
 def test_recorded_board_covers_twelve_games_and_four_exact_stat_markets(self):
  x=json.loads((Path(__file__).resolve().parents[1]/'reports/fanduel-source-recovery/all-board-recorded.json').read_text());self.assertEqual(len({m['event_id'] for m in x['markets']}),12)
  for metric in f.CORE:self.assertGreater(len(f.normalize(x['markets'],GAME,metric,'2026-10-23T19:34:00Z')[0]),0)
