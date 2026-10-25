from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timezone
import unittest,json,hashlib,threading,urllib.request,urllib.error
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from game_lab_data import valid,prepare_history,GameLabInputs
from game_lab_http import attach_game_lab
from recommendations import posterior_parameters
NOW=datetime(2026,10,25,12,tzinfo=timezone.utc)
def game(i=0,**kw):return {'id':str(2240000000+i).zfill(10),'date':'2025-03-'+str(i+1).zfill(2),'team':'BOS','MIN':30.,'PTS':20,'REB':5,'AST':4,'FG3M':2,**kw}
def write(r,p,v):q=r/p;q.parent.mkdir(parents=True,exist_ok=True);q.write_text(json.dumps(v))
def fixture(r):
 g={'id':'0022600112','status':1,'away':{'id':1,'abbreviation':'BOS'},'home':{'id':2,'abbreviation':'NYK'}}
 write(r,'.cache/nba/schedule_2026-10-25.json',{'date':'2026-10-25','season':'2026-27','games':[g]})
 for tid,team,pid in ((1,'BOS','101'),(2,'NYK','102')):
  write(r,f'.cache/nba/roster_{tid}_2026-27.json',{'season':'2026-27','players':[{'id':pid,'name':'Sample '+pid}],'fetchedAt':NOW.isoformat()})
  for season in ('2025-26','2026-27'):write(r,f'.cache/nba/{pid}_{season}_Regular_Season.json',{'season':season,'player':{'id':pid},'games':[game(i,team=team) for i in range(12)] if season=='2025-26' else [],'fetchedAt':NOW.isoformat()})
 write(r,'web/game-lab-model-v1.json',{'version':'game-lab-count-copula-v1','trainedThrough':'2025-04-13'})
 return g
class GameLabTests(unittest.TestCase):
 def test_valid_counts_and_threes_cannot_exceed_points(self):
  self.assertTrue(valid(game()));
  for g in [game(PTS=5),game(MIN=0),game(REB=-1),game(AST=1.5),game(PTS=float('nan')),game(FG3M=True)]:self.assertFalse(valid(g))
 def test_history_is_strictly_earlier_and_duplicates_removed(self):
  gs=[game(i) for i in range(12)];rows,w,m=prepare_history([game(22,date='2026-10-25')],gs+gs,'2026-10-25','BOS');self.assertEqual(len(rows),12);self.assertEqual(m['currentN'],0);self.assertAlmostEqual(sum(w),1);self.assertTrue(all(g['date']<'2026-10-25' for g in rows))
 def test_role_weight_uses_production_parameters_without_modification(self):
  c=[game(i,MIN=10,date='2026-10-'+str(i+1).zfill(2)) for i in range(3)];p=[game(i) for i in range(12)];rows,w,m=prepare_history(c,p,'2026-10-25','BOS');self.assertTrue(m['roleChanged']);self.assertEqual(m['priorStrength'],5);self.assertAlmostEqual(sum(w[:3]),3/8)
 def test_missing_history_does_not_become_zero_performance(self):
  with self.assertRaises(ValueError):prepare_history([],[],'2026-10-25','BOS')
 def test_pack_is_cached_read_only_and_excludes_target_day(self):
  with TemporaryDirectory() as td:
   r=Path(td);fixture(r);before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in r.rglob('*.json')};s=GameLabInputs(r,lambda:NOW);a=s.get('0022600112');self.assertIs(a,s.get('0022600112'));self.assertEqual(len(a['players']),2);self.assertTrue(a['cachedOnly']);self.assertEqual(before,{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in r.rglob('*.json')})
 def test_missing_player_or_wrong_game_refuses_without_filtering(self):
  with TemporaryDirectory() as td:
   r=Path(td);fixture(r);s=GameLabInputs(r,lambda:NOW)
   for gid,ids in [('0022600999',()),('0022600112',('999',)),('../secret',())]:
    with self.assertRaises(ValueError):s.get(gid,ids)
 def test_missing_current_cache_is_not_assumed_empty(self):
  with TemporaryDirectory() as td:
   r=Path(td);fixture(r);(r/'.cache/nba/101_2026-27_Regular_Season.json').unlink();a=GameLabInputs(r,lambda:NOW).get('0022600112',('101',));self.assertEqual(a['unsupportedRequestedPlayers'],['101']);self.assertFalse(any(p['id']=='101' for p in a['players']))
 def test_conflicting_roster_assignment_and_future_artifact_refused(self):
  with TemporaryDirectory() as td:
   r=Path(td);fixture(r);write(r,'.cache/nba/roster_2_2026-27.json',{'season':'2026-27','players':[{'id':'101'}]})
   with self.assertRaises(ValueError):GameLabInputs(r,lambda:NOW).get('0022600112')
   fixture(r);write(r,'web/game-lab-model-v1.json',{'version':'game-lab-count-copula-v1','trainedThrough':'2026-10-25'})
   with self.assertRaises(ValueError):GameLabInputs(r,lambda:NOW).get('0022600112')
 def test_resource_and_bad_identity_limits(self):
  with TemporaryDirectory() as td:
   r=Path(td);fixture(r);s=GameLabInputs(r,lambda:NOW)
   for ids in [tuple(str(i) for i in range(17)),('../',)]:
    with self.assertRaises(ValueError):s.get('0022600112',ids)
 def test_http_is_private_read_only_and_other_routes_delegate(self):
  class Base(BaseHTTPRequestHandler):
   def do_GET(self):self.send_json({'delegated':True})
   def log_message(self,*a):pass
   def send_json(self,v,status=200):raw=json.dumps(v).encode();self.send_response(status);self.end_headers();self.wfile.write(raw)
  with TemporaryDirectory() as td:
   r=Path(td);fixture(r);server=ThreadingHTTPServer(('127.0.0.1',0),attach_game_lab(Base,r));threading.Thread(target=server.serve_forever,daemon=True).start();url='http://127.0.0.1:'+str(server.server_port)
   try:
    with urllib.request.urlopen(url+'/else') as response:self.assertTrue(json.load(response)['delegated'])
    for path,host,expected in [('/api/game-lab?game=bad',None,422),('/api/game-lab?game=0022600112','external.example',403)]:
     req=urllib.request.Request(url+path,headers={'Host':host} if host else {})
     with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(req)
     self.assertEqual(e.exception.code,expected);e.exception.close()
   finally:server.shutdown();server.server_close()
if __name__=='__main__':unittest.main()
