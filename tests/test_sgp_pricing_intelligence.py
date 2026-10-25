"""New quote workflow and read-only research boundaries; temporary DBs only."""
from pathlib import Path
from contextlib import closing
from datetime import timedelta
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import tempfile,json,uuid,unittest,sqlite3,threading,urllib.request,urllib.error
from sgp_feedback import CompatibilityStore,ticket_id
from sgp_pricing_intelligence import quick_quote,capture_context,context_path,collect,report,read_rows,archived_contexts
from test_forecast_log import selection,NOW

class PricingTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.store=CompatibilityStore(self.root/'compat.sqlite3',clock=lambda:NOW)
  self.legs=[selection(book='fanduel',playerId=str(100+i),metric=m,threshold=t) for i,(m,t) in enumerate([('PTS',15),('REB',6),('AST',4)])]
  self.terms={'stake':25,'boost':30,'funding':'cash','bonusStakeReturned':False};self.ticket={'id':ticket_id(self.legs),'legs':self.legs,'compatibility':{'status':'unknown'}}
  self.service=SimpleNamespace(generated=lambda j,t:(self.ticket,self.terms));self.body={'jobId':str(uuid.uuid4()),'ticketId':self.ticket['id'],'requestId':str(uuid.uuid4()),'american':'+775','allLegsAccepted':True}
 def tearDown(self):self.tmp.cleanup()
 def save(self,data=None):return quick_quote(data or self.body,self.store,self.service,clock=lambda:NOW)
 def test_two_action_quote_is_exact_preboost_and_append_only(self):
  out=self.save();q=out['observation']['quote'];self.assertEqual(q['american'],775);self.assertTrue(q['allLegsAccepted']);self.assertEqual(q['ticketId'],ticket_id(self.legs));self.assertEqual(q['terms']['boost'],30);self.assertEqual(out['observation']['sourceType'],'user-observation')
  rows,_=read_rows(context_path(self.store.path),'quote_context','payload');self.assertEqual(len(rows),1);self.assertIsNotNone(json.loads(rows[0]['payload'])['probability'])
 def test_retries_reuse_original_observation_time(self):
  first=self.save();second=quick_quote(self.body,self.store,self.service,clock=lambda:NOW+timedelta(minutes=5));self.assertEqual(first['observation'],second['observation']);self.assertEqual(len(self.store.list('fanduel',self.legs[0]['gameId'])),1)
 def test_concurrent_retries_are_idempotent(self):
  with ThreadPoolExecutor(2) as pool:out=list(pool.map(lambda _:self.save(),range(2)))
  self.assertEqual(out[0]['observation']['id'],out[1]['observation']['id'])
 def test_changed_odds_cannot_reuse_request(self):
  self.save();self.assertRaises(ValueError,self.save,{**self.body,'american':'+800'})
 def test_invalid_untrusted_values_and_unconfirmed_inclusion(self):
  for change in ({'allLegsAccepted':False},{'allLegsAccepted':1},{'american':'boosted +775'},{'american':'775.3'},{'american':'NaN'},{'american':'0'},{'american':True},{'legs':self.legs},{'sourceType':'sportsbook-response'},{'scope':'pair'}):
   self.assertRaises(ValueError,self.save,{**self.body,**change})
  self.assertEqual(self.store.list('fanduel',self.legs[0]['gameId']),[])
 def test_comma_formatted_odds(self):self.assertEqual(self.save({**self.body,'american':'+1,778'})['observation']['quote']['american'],1778)
 def test_unavailable_job_does_not_record(self):
  bad=SimpleNamespace(generated=lambda *a:(_ for _ in ()).throw(ValueError('expired')));self.assertRaises(ValueError,quick_quote,self.body,self.store,bad);self.assertEqual(self.store.list('fanduel',self.legs[0]['gameId']),[])
 def test_context_failure_preserves_successful_quote(self):
  with patch('sgp_pricing_intelligence.capture_context',side_effect=OSError('disk')):out=self.save()
  self.assertTrue(out['researchWarning']);self.assertEqual(len(self.store.list('fanduel',self.legs[0]['gameId'])),1)
 def test_historical_advanced_feedback_does_not_backfill_current_probability(self):
  record=self.store.record({'requestId':str(uuid.uuid4()),'status':'accepted','american':775,'observedAt':(NOW-timedelta(days=1)).isoformat()},self.legs,self.terms)
  value=capture_context(self.store,record,self.ticket);self.assertIsNone(value['probability'])
 def test_context_is_immutable(self):
  out=self.save();changed=json.loads(json.dumps(self.ticket));changed['legs'][0]['recommendation']['estimatedHit']=40
  self.assertRaises(ValueError,capture_context,self.store,out['observation'],changed,True)
 def test_readers_do_not_create_missing_databases(self):
  missing=self.root/'missing.sqlite3';self.assertEqual(read_rows(missing,'bets'),([],False));self.assertFalse(missing.exists())
 def test_new_writes_are_separate_from_bets_and_shadow(self):
  self.save()
  with closing(sqlite3.connect(context_path(self.store.path))) as db:self.assertEqual({r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")},{'quote_context'})
  self.assertFalse((self.root/'bets.sqlite3').exists())
 def test_collection_has_no_notes_or_settlement_data(self):
  with closing(sqlite3.connect(self.root/'bets.sqlite3')) as db:
   db.execute('CREATE TABLE bets(id,created_at,archived,payload,settlement)');db.execute('INSERT INTO bets VALUES(?,?,?,?,?)',('1',NOW.isoformat(),0,json.dumps({'notes':'private','legs':self.legs,'quotedAmerican':775}),'{"private":true}'));db.commit()
  d=collect(self.store.path,self.root/'bets.sqlite3',self.root/'missing.db');self.assertNotIn('private',json.dumps(d));self.assertEqual(len(d['bets']),1)
 def test_read_only_analysis_never_trains_or_prices_a_bet(self):
  self.save();d=collect(self.store.path,self.root/'bets.db',self.root/'shadow.db');out=report(d);self.assertFalse(out['model']['trained']);self.assertFalse(out['safeguards']['optimizerPayoutMathChanged']);self.assertFalse(out['safeguards']['wagersPlaced'])
 def archive(self,age=1,version='baseline',missing=False):
  path=self.root/'forecasts.sqlite3'
  with closing(sqlite3.connect(path)) as db:
   db.execute('CREATE TABLE IF NOT EXISTS forecasts(id,recorded_at,probability,model_version,book,game_id,player_id,metric,threshold)')
   for i,l in enumerate(self.legs[:-1] if missing else self.legs):
    db.execute('INSERT INTO forecasts VALUES(?,?,?,?,?,?,?,?,?)',(str(uuid.uuid4()),(NOW-timedelta(minutes=age)).isoformat(),.8,version if i else 'baseline',l['book'],l['gameId'],l['playerId'],l['metric'],l['threshold']))
   db.commit()
  return path
 def historical(self,path,limit=200):
  return archived_contexts({'compatibility':[self.save()['observation']]},path,limit)
 def test_archive_uses_complete_earlier_same_model_marginals_only(self):
  path=self.archive();before=path.read_bytes();rows,cap=self.historical(path)
  self.assertFalse(cap);self.assertEqual(len(rows),1);self.assertAlmostEqual(rows[0]['probability'],.512);self.assertEqual(len(rows[0]['forecastIds']),3);self.assertEqual(path.read_bytes(),before)
 def test_future_or_old_marginals_cannot_fill_probability(self):
  for age in (-1,16):
   path=self.archive(age);self.assertEqual(self.historical(path)[0],[]);path.unlink()
 def test_missing_or_mixed_model_marginals_are_withheld(self):
  for opts in ({'missing':True},{'version':'different'}):
   path=self.archive(**opts);self.assertEqual(self.historical(path)[0],[]);path.unlink()
 def test_archive_search_is_bounded_without_modifying_forecasts(self):
  path=self.archive();rows,cap=self.historical(path,limit=0);self.assertEqual(rows,[]);self.assertTrue(cap)
 def test_archive_handles_timestamp_offsets_chronologically(self):
  path=self.archive()
  with closing(sqlite3.connect(path)) as db:db.execute('UPDATE forecasts SET recorded_at=?',((NOW-timedelta(minutes=2)).astimezone(__import__('datetime').timezone(timedelta(hours=-4))).isoformat(),));db.commit()
  self.assertEqual(len(self.historical(path)[0]),1)
 def test_bad_archive_reports_unavailability_without_repairing_it(self):
  path=self.root/'forecasts.sqlite3';path.write_bytes(b'unavailable database')
  self.assertRaises(RuntimeError,collect,self.store.path,self.root/'bets.db',self.root/'shadow.db');self.assertEqual(path.read_bytes(),b'unavailable database')
 def test_analysis_timeout_preserves_input_and_reports_unavailability(self):
  import subprocess
  d={'capturedAt':NOW.isoformat()};before=json.dumps(d)
  with patch('sgp_pricing_intelligence.subprocess.run',side_effect=subprocess.TimeoutExpired('node',30)):self.assertRaises(RuntimeError,report,d)
  self.assertEqual(json.dumps(d),before)
 def test_private_quick_quote_api_uses_server_generated_ticket(self):
  from http.server import ThreadingHTTPServer
  import server
  with patch.object(server,'COMPATIBILITY',self.store),patch.object(server,'PARLAY',self.service):
   http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start();base='http://127.0.0.1:'+str(http.server_port)
   try:
    req=urllib.request.Request(base+'/api/parlay/quote',data=json.dumps(self.body).encode(),headers={'Content-Type':'application/json','Origin':base});out=json.load(urllib.request.urlopen(req));self.assertEqual(out['observation']['legs'][0]['playerId'],self.legs[0]['playerId'])
    req.headers['Origin']='https://untrusted.example'
    with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(req)
    self.assertEqual(e.exception.code,403)
   finally:http.shutdown();http.server_close();thread.join()
if __name__=='__main__':unittest.main()
