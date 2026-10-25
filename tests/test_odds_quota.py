import json,time,unittest,copy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch,Mock
import points_feed

class OddsQuotaTests(unittest.TestCase):
 def test_zero_credits_is_distinguished_from_invalid_authorization_without_echoing_provider_text(self):
  response=Mock(ok=False,status_code=401);response.json.return_value={'error_code':'OUT_OF_USAGE_CREDITS','message':'https://private.example/?apiKey=SECRET'}
  with patch.object(points_feed,'api_key',return_value='SECRET'),patch.object(points_feed.requests,'get',return_value=response):
   with self.assertRaises(points_feed.OddsFeedError) as caught:points_feed.request_feed('test',{})
   self.assertEqual(caught.exception.code,'OUT_OF_USAGE_CREDITS');self.assertIn('no usage credits',str(caught.exception));self.assertNotIn('SECRET',str(caught.exception))
  response.json.return_value={'message':'https://private.example/?apiKey=SECRET'}
  with patch.object(points_feed,'api_key',return_value='SECRET'),patch.object(points_feed.requests,'get',return_value=response):
   with self.assertRaisesRegex(RuntimeError,'could not authorize') as caught:points_feed.request_feed('test',{})
   self.assertNotIn('SECRET',str(caught.exception))
 def test_cached_prices_remain_stale_with_original_timestamp_and_quota_cause(self):
  saved={'cachedAt':time.time()-1200,'fetchedAt':'2026-10-23T18:00:00Z','rows':[{'metric':'PTS','threshold':20,'american':-300}]}
  with TemporaryDirectory() as directory,patch.object(points_feed,'CACHE',Path(directory)),patch.object(points_feed,'request_feed',side_effect=points_feed.OddsFeedError('The Odds API has no usage credits remaining.','OUT_OF_USAGE_CREDITS')):
   path=Path(directory)/'2026-10-23_g_PTS_v2.json';path.write_text(json.dumps(saved));r=points_feed.load_prices({'id':'g'},'2026-10-23','PTS')
   self.assertEqual(r['refreshErrorCode'],'OUT_OF_USAGE_CREDITS');self.assertIn('no usage credits',r['warning']);self.assertTrue(r['stale']);self.assertEqual(r['fetchedAt'],saved['fetchedAt']);self.assertEqual(r['rows'],saved['rows']);self.assertEqual(json.loads(path.read_text()),saved)
 def test_uncached_quota_failure_reaches_board_diagnostics(self):
  key='quota-test'
  with patch.dict(points_feed.JOBS,{key:{}},clear=True),patch.object(points_feed,'load_prices',side_effect=points_feed.OddsFeedError('The Odds API has no usage credits remaining.','OUT_OF_USAGE_CREDITS')):
   points_feed.run_board(key,{'id':'0022600099'},'2026-10-23','2026-27','Regular Season','PTS',Mock(),Mock(),'',True)
   r=points_feed.JOBS[key];self.assertEqual(r['status'],'error');self.assertEqual(r['refreshErrorCode'],'OUT_OF_USAGE_CREDITS');self.assertIn('no usage credits',r['error'])
