import unittest,copy,json,threading
from datetime import datetime,timezone
from types import SimpleNamespace
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from playground_http import playground_inputs,verify_scenario,attach_playground
NOW=datetime(2026,10,25,15,tzinfo=timezone.utc);GID='0022600112'
def leg(**extra):return dict(id='101-PTS-10',book='fanduel',gameId=GID,playerId='101',metric='PTS',threshold=10,american=-200,startsAt='2026-10-25T23:00:00+00:00',checkedAt=NOW.isoformat(),**extra)
class Fixture:
 def __init__(self):
  self.calls=[];self.rows=[leg()];self.age=NOW.isoformat();self.stale=False;self.fingerprint='same';self.parlay=SimpleNamespace(node=lambda:'node',schedule=lambda:self.schedule())
 def clock(self):return NOW
 def schedule(self):return {'date':'2026-10-25','fetchedAt':self.age,'stale':self.stale,'games':[]}
 def selected_pool(self,s,book,c,gid):
  self.calls.append((book,c,gid));return {'game':{'id':gid},'rows':copy.deepcopy(self.rows),'evidence':[],'coverage':[],'fingerprint':self.fingerprint,'marketSnapshot':'snapshot'}
class PlaygroundTests(unittest.TestCase):
 def setUp(self):self.service=Fixture();self.payload={'book':'fanduel','gameId':GID,'legs':[leg()]};self.engine=lambda *a:{'blocked':False,'status':'unknown','conflictingObservations':False}
 def test_cache_only_scope_limits_and_no_worker_or_database(self):
  self.assertTrue(playground_inputs(self.service,'fanduel',GID)['readOnly']);self.assertEqual(self.service.calls,[('fanduel',{'lockedLegs':[]},GID)])
  for b,g in [('other',GID),('fanduel','../')]:
   with self.assertRaises(ValueError):playground_inputs(self.service,b,g)
 def test_missing_and_stale_schedule_not_healthy(self):
  self.service.age='2026-10-24T12:00:00Z'
  self.assertFalse(playground_inputs(self.service,'fanduel',GID)['scheduleCurrent'])
  with self.assertRaises(ValueError):playground_inputs(self.service,'fanduel',GID,strict=True)
  self.service.age=NOW.isoformat();self.service.stale=True
  self.assertFalse(playground_inputs(self.service,'fanduel',GID)['scheduleCurrent'])
  with self.assertRaises(ValueError):playground_inputs(self.service,'fanduel',GID,strict=True)
 def test_explicit_verify_returns_current_contract_without_writes(self):
  before=copy.deepcopy(self.payload);v=verify_scenario(self.service,self.payload,self.engine);self.assertEqual(v['legs'],self.service.rows);self.assertEqual(v['databaseWrites'],0);self.assertEqual(self.payload,before)
 def test_mixed_games_books_duplicate_player_stat_and_invalid_contract(self):
  for field,value in [('book','bet365'),('gameId','0022600113'),('threshold',0),('playerId','bad'),('metric','bad')]:
   p=copy.deepcopy(self.payload);p['legs'][0][field]=value
   with self.assertRaises(ValueError):verify_scenario(self.service,p,self.engine)
  p=copy.deepcopy(self.payload);p['legs']*=2
  with self.assertRaises(ValueError):verify_scenario(self.service,p,self.engine)
 def test_missing_stale_withdrawn_and_changed_prices_rejected(self):
  for rows in [[],[{**leg(),'priceStale':True}],[{**leg(),'offerUnavailable':True}],[{**leg(),'checkedAt':'2026-10-24T12:00:00Z'}],[{**leg(),'american':-150}]]:
   self.service.rows=rows
   with self.assertRaises(ValueError):verify_scenario(self.service,self.payload,self.engine)
 def test_invalid_odds_rejected_even_if_client_matches_bad_cache(self):
  self.service.rows=[{**leg(),'american':0}];self.payload['legs']=copy.deepcopy(self.service.rows)
  with self.assertRaises(ValueError):verify_scenario(self.service,self.payload,self.engine)
 def test_compatibility_rejection_and_conflict_fail_closed(self):
  for result in ({'blocked':True},{'conflictingObservations':True}):
   with self.assertRaises(ValueError):verify_scenario(self.service,self.payload,lambda *a:result)
 def test_confirmed_invalid_data_and_unknown_compatibility_do_not_copy(self):
  self.service.rows=[{**leg(),'dataQuality':{'modelBlocked':True,'issues':[{'confirmed':True}]}}]
  with self.assertRaises(ValueError):verify_scenario(self.service,self.payload,self.engine)
  self.service.rows=[leg()]
  with self.assertRaises(ValueError):verify_scenario(self.service,self.payload,lambda *a:{})
 def test_mid_validation_market_change_prevents_copy(self):
  def engine(*a):self.service.fingerprint='changed';return {'blocked':False,'status':'unknown'}
  with self.assertRaises(ValueError):verify_scenario(self.service,self.payload,engine)
 def test_bounded_inputs_and_malformed_requests(self):
  for p in ({},None,{**self.payload,'extra':1},{**self.payload,'legs':[]},{**self.payload,'legs':[leg()]*9}):
   with self.assertRaises(ValueError):verify_scenario(self.service,p,self.engine)
 def test_http_private_routes_and_get_only_cache_access(self):
  service=self.service
  class Base(BaseHTTPRequestHandler):
   automatic=service
   def log_message(self,*a):pass
   def do_GET(self):self.send_json({'legacy':True})
   def do_POST(self):self.send_json({'legacy':True})
   def send_json(self,v,status=200):self.send_response(status);self.end_headers();self.wfile.write(json.dumps(v).encode())
  server=ThreadingHTTPServer(('127.0.0.1',0),attach_playground(Base));threading.Thread(target=server.serve_forever,daemon=True).start();url='http://127.0.0.1:'+str(server.server_port)
  try:
   with urlopen(url+'/api/playground?game='+GID) as r:self.assertTrue(json.load(r)['readOnly'])
   with self.assertRaises(HTTPError) as err:urlopen(Request(url+'/api/playground?game='+GID,headers={'Host':'evil.example'}))
   self.assertEqual(err.exception.code,403);err.exception.close()
   with self.assertRaises(HTTPError) as err:urlopen(Request(url+'/api/playground/verify',data=b'{}',headers={'Content-Type':'application/json','Origin':'https://evil.example'}))
   self.assertEqual(err.exception.code,403);err.exception.close()
  finally:server.shutdown();server.server_close()
if __name__=='__main__':unittest.main()
