import unittest,tempfile,uuid,copy
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from duplicate_bets import GuardedJournalStore,DuplicateBet
# These cases use an isolated journal and never alter the real journal.
class DuplicateTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.store=GuardedJournalStore(Path(self.tmp.name)/'bets.sqlite3')
 def tearDown(self):self.tmp.cleanup()
 def data(self):
  return {'requestId':str(uuid.uuid4()),'stake':25,'boostPercent':0,'quotedAmerican':'+775','legs':[{'id':'0022600007:1:PTS:10','book':'fanduel','gameId':'0022600007','playerId':'1','name':'Player','gameLabel':'AAA @ BBB','startsAt':'2026-10-24T00:00:00Z','metric':'PTS','threshold':10,'american':-200}]}
 def test_refreshed_odds_quote_and_order_do_not_bypass_review(self):
  d=self.data();a=self.store.create(d);b=self.data();b['quotedAmerican']='+800';b['legs'][0]['american']=-250
  with self.assertRaises(DuplicateBet) as e:self.store.create(b)
  self.assertEqual(e.exception.bets[0]['id'],a['id']);self.assertEqual(len(self.store.list()),1)
 def test_override_is_explicit_and_retry_idempotent(self):
  a=self.store.create(self.data());d=self.data();d.update(allowDuplicate=True,duplicateOf=a['id']);b=self.store.create(d);self.assertEqual(self.store.create(d)['id'],b['id']);self.assertEqual(b['duplicateOf'],a['id']);self.assertEqual(len(self.store.list()),2)
 def test_archived_different_book_funding_or_target_not_duplicates(self):
  a=self.store.create(self.data());self.store.archive(a['id'],True);self.store.create(self.data());d=self.data();d['legs'][0]['threshold']=15;self.store.create(d);d=self.data();d['funding']='bonus';self.store.create(d)
 def test_race_creates_one_ticket_and_one_review(self):
  def create(_):
   try:return self.store.create(self.data())['id']
   except DuplicateBet:return 'review'
  with ThreadPoolExecutor(max_workers=2) as pool:r=list(pool.map(create,range(2)))
  self.assertEqual(r.count('review'),1);self.assertEqual(len(self.store.list()),1)
 def test_unreviewed_override_is_rejected(self):
  d=self.data();d.update(allowDuplicate=True,duplicateOf=str(uuid.uuid4()))
  with self.assertRaisesRegex(ValueError,'no longer matches'):self.store.create(d)
 def test_http_duplicate_response_and_override(self):
  from http.server import ThreadingHTTPServer
  from unittest.mock import patch
  from types import SimpleNamespace
  import threading,urllib.request,urllib.error,json,server
  with patch.object(server,'BET_STORE',self.store),patch.object(server,'BET_CHECKER',SimpleNamespace(kick=lambda **kwargs:None)):
   http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start();url='http://127.0.0.1:'+str(http.server_port)
   def post(data):
    req=urllib.request.Request(url+'/api/bets',data=json.dumps(data).encode(),headers={'Content-Type':'application/json','Origin':url});return json.load(urllib.request.urlopen(req))
   try:
    a=post(self.data())['bet'];d=self.data()
    with self.assertRaises(urllib.error.HTTPError) as e:post(d)
    self.assertEqual(e.exception.code,409);error=json.load(e.exception);self.assertEqual(error['code'],'DUPLICATE_BET');self.assertEqual(error['duplicates'][0]['id'],a['id']);d.update(allowDuplicate=True,duplicateOf=a['id']);self.assertNotEqual(post(d)['bet']['id'],a['id'])
   finally:http.shutdown();http.server_close();thread.join()
