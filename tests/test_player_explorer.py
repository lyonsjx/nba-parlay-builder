from playground_audit import before_playground
import copy,json,hashlib,sqlite3,threading,unittest
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.request import urlopen,Request
from urllib.error import HTTPError
from player_explorer import PlayerExplorer,history,market_view
NOW=datetime(2026,10,25,15,tzinfo=timezone.utc)
GAME={'id':'0022600012','status':1,'startsAt':'2026-10-25T23:00:00Z','away':{'id':1,'abbreviation':'BOS'},'home':{'id':2,'abbreviation':'NYK'}}
PLAYERS=[{'id':101,'full_name':'Player One'},{'id':102,'full_name':'Player Two'}]
def write(root,name,data):
 p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(data))
def game(i,**kw):return dict(id=f'{i:010}',date=f'2026-10-{i+1:02d}',team='BOS',opponent='NYK',venue='home' if i%2 else 'away',result='W',PTS=10+i,REB=4,AST=3,FG3M=2,MIN=25+i,**kw)
def fixture(root):
 c=root/'.cache/nba';write(root,'.cache/nba/schedule_2026-10-25.json',dict(season='2026-27',date='2026-10-25',games=[GAME],fetchedAt=NOW.isoformat()))
 for pid,team in [(101,1),(102,2)]:
  write(root,f'.cache/nba/roster_{team}_2026-27.json',dict(season='2026-27',source='nba_api / NBA Stats',fetchedAt=NOW.isoformat(),players=[dict(id=str(pid),name=PLAYERS[pid-101]['full_name'])]))
  for season,gs in [('2026-27',[game(i) for i in range(1,5)]),('2025-26',[{**game(i),'date':f'2026-03-{i:02d}'} for i in range(5,22)])]:
   write(root,f'.cache/nba/{pid}_{season}_Regular_Season.json',dict(player={'id':pid},season=season,source='NBA Stats via nba_api',fetchedAt=NOW.isoformat(),games=gs))
 write(root,'web/player-explorer-context-v1.json',dict(fields=['pace','defRating'],games=[dict(id='x',team='NYK',season='2025-26',date='2026-04-01',values=[101,110]),dict(id='future',team='NYK',season='2026-27',date='2026-10-26',values=[999,999])],definition='proxy',sourceHashes={}))
 write(root,'docs/courtside-insights-evidence.json',{'studies':{}})
def row(**kw):
 r=dict(id='offer',book='fanduel',gameId=GAME['id'],playerId='101',name='Player One',team='BOS',metric='PTS',threshold=15,american=-150,checkedAt=NOW.isoformat(),recommendation=dict(version='season-blend-v1',status='ready',asOfDate='2026-10-25',estimatedHit=77.5,lower=63.2,upper=88.2,evidence='Moderate'))
 r.update(kw);return r
class ExplorerTests(unittest.TestCase):
 def setUp(self):self.tmp=TemporaryDirectory();self.root=Path(self.tmp.name);fixture(self.root)
 def tearDown(self):self.tmp.cleanup()
 def service(self,rows=None):return PlayerExplorer(self.root,PLAYERS,lambda *a:rows or [],clock=lambda:NOW)
 def get(self,**kw):return self.service(kw.pop('rows',None)).get(kw.pop('ids',['101']),GAME['id'],**kw)
 def test_two_players_stable_ids_and_current_roster_teams(self):
  v=self.get(ids=['101','102']);self.assertEqual([p['team'] for p in v['profiles']],['BOS','NYK']);self.assertEqual([p['opponent'] for p in v['profiles']],['NYK','BOS']);self.assertEqual(v['book'],'fanduel')
 def test_team_changes_preserve_historical_labels(self):
  p=self.root/'.cache/nba/101_2026-27_Regular_Season.json';v=json.loads(p.read_text());v['games'][0]['team']='LAL';p.write_text(json.dumps(v));v=self.get()['profiles'][0];self.assertEqual(v['team'],'BOS');self.assertIn('LAL',{g['team'] for g in v['current']});self.assertTrue(v['role']['roleIndicators']['currentTeamChanged'])
 def test_missing_rosters_do_not_infer_team_from_last_game(self):
  (self.root/'.cache/nba/roster_1_2026-27.json').unlink();p=self.get()['profiles'][0];self.assertIsNone(p['team']);self.assertIsNone(p['opponent']);self.assertIsNone(p['role']['roleIndicators']['teamChanged'])
 def test_conflicting_roster_assignment_never_guessed(self):
  p=self.root/'.cache/nba/roster_2_2026-27.json';v=json.loads(p.read_text());v['players'].append({'id':'101','name':'Player One'});p.write_text(json.dumps(v));p=self.get()['profiles'][0];self.assertEqual(p['identityStatus'],'conflict');self.assertIsNone(p['team'])
 def test_missing_history_remains_missing(self):
  (self.root/'.cache/nba/101_2026-27_Regular_Season.json').unlink();p=self.get()['profiles'][0];self.assertEqual(p['current'],[]);self.assertFalse(p['historySources'][0]['available']);self.assertTrue(p['previous'])
 def test_wrong_player_season_and_future_source_refused(self):
  path=self.root/'.cache/nba/101_2026-27_Regular_Season.json';original=json.loads(path.read_text())
  for change in [{'player':{'id':102}},{'season':'2025-26'},{'fetchedAt':'2026-10-26T00:00:00Z'},{'source':'Unverified provider'}]:
   path.write_text(json.dumps({**original,**change}));self.assertEqual(self.get()['profiles'][0]['current'],[])
 def test_game_day_future_dnp_and_invalid_values_excluded(self):
  d={'player':{'id':101},'season':'2026-27','games':[game(1),{**game(2),'date':'2026-10-25'},{**game(3),'date':'2026-10-26'},{**game(4),'MIN':0},{**game(5),'PTS':None},{**game(6),'result':None},{**game(7),'PTS':1}]}
  gs,_=history(d,'101','2026-27','2026-10-25');self.assertEqual(len(gs),1)
 def test_identical_duplicate_once_conflicting_duplicate_excluded(self):
  a=game(1);b=game(2);d={'player':{'id':101},'season':'2026-27','games':[a,a,b,{**b,'PTS':99}]};gs,warning=history(d,'101','2026-27','2026-10-25');self.assertEqual([g['id'] for g in gs],[a['id']]);self.assertIn('Conflicting',warning)
 def test_cross_season_duplicates_count_once(self):
  p=self.root/'.cache/nba/101_2025-26_Regular_Season.json';v=json.loads(p.read_text());v['games'].append(game(1));p.write_text(json.dumps(v));p=self.get()['profiles'][0];ids=[g['id'] for g in p['current']+p['previous']];self.assertEqual(len(ids),len(set(ids)))
 def test_opponent_context_uses_only_prior_complete_games(self):
  c=self.get()['profiles'][0]['opponentContext'];self.assertEqual(c['last20']['n'],1);self.assertEqual(c['last20']['values']['pace'],101);self.assertFalse(c['currentSeasonAvailable']);self.assertFalse(c['predictiveAdjustmentApplied'])
 def test_outside_matchup_comparison_does_not_inherit_wrong_opponent(self):
  players=PLAYERS+[{'id':103,'full_name':'Player Three'}]
  write(self.root,'.cache/nba/roster_1610612747_2026-27.json',dict(season='2026-27',source='nba_api / NBA Stats',fetchedAt=NOW.isoformat(),players=[dict(id='103',name='Player Three')]))
  p=PlayerExplorer(self.root,players,clock=lambda:NOW).get(['101','103'],GAME['id'])['profiles'][1]
  self.assertEqual(p['team'],'LAL');self.assertIsNone(p['opponent'])
  self.assertEqual(market_view(row(playerId='103',team='LAL'),'fanduel',GAME,'103','LAL',NOW)['priceState'],'identity-review')
 def test_pregame_price_is_saved_after_tipoff(self):
  at=datetime(2026,10,25,23,1,tzinfo=timezone.utc)
  r=row(checkedAt='2026-10-25T22:59:00Z')
  self.assertEqual(market_view(r,'fanduel',{**GAME,'status':2},'101','BOS',at)['priceState'],'saved')
 def test_missing_context_not_zero(self):
  (self.root/'web/player-explorer-context-v1.json').unlink();c=self.get()['profiles'][0]['opponentContext'];self.assertEqual(c['last20']['n'],0);self.assertIsNone(c['season'])
 def test_current_saved_withdrawn_invalid_and_other_book_prices(self):
  for kwargs,state in [({},'current'),({'checkedAt':'2026-10-24T00:00:00Z'},'saved'),({'priceStale':True},'saved'),({'offerUnavailable':True},'unavailable'),({'american':0},'invalid'),({'team':'LAL'},'identity-review')]:
   self.assertEqual(market_view(row(**kwargs),'fanduel',GAME,'101','BOS',NOW)['priceState'],state)
  self.assertIsNone(market_view(row(book='bet365'),'fanduel',GAME,'101','BOS',NOW));self.assertIsNone(market_view(row(gameId='0022600999'),'fanduel',GAME,'101','BOS',NOW))
 def test_model_estimate_verbatim_and_never_recomputed(self):
  r=row();before=copy.deepcopy(r);p=self.get(rows=[r])['profiles'][0];self.assertEqual(p['markets'][0]['productionEstimate'],r['recommendation']);self.assertEqual(r,before)
  p=self.get(rows=[row(recommendation={})])['profiles'][0];self.assertIsNone(p['markets'][0]['productionEstimate'])
 def test_wrong_cutoff_or_model_is_not_comparable(self):
  for rec in [{**row()['recommendation'],'asOfDate':'2026-10-24'},{**row()['recommendation'],'version':'experiment'}]:
   self.assertIsNone(self.get(rows=[row(recommendation=rec)])['profiles'][0]['markets'][0]['productionEstimate'])
 def test_read_only_get_has_no_filesystem_changes(self):
  before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob('*') if p.is_file()};v=self.get(rows=[row()]);after={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob('*') if p.is_file()};self.assertEqual(before,after);self.assertTrue(v['readOnly']);self.assertFalse(v['probabilitiesAdjusted']);self.assertFalse(v['experimentalModelsActive'])
 def test_invalid_request_limits(self):
  s=self.service()
  for ids,book in [([], 'fanduel'),(['101']*2,'fanduel'),(['101','102','103'],'fanduel'),(['../'],'fanduel'),(['999'],'fanduel'),(['101'],'x')]:
   with self.assertRaises(ValueError):s.get(ids,GAME['id'],book)
 def test_presentation_reversals_preserve_original_selection_and_accounting_code(self):
  root=Path(__file__).resolve().parents[1];audit=json.loads((root/'docs/player-explorer-source-hashes.json').read_text())
  for rel,patches in audit['sourceReversals'].items():
   raw=before_playground(rel,(root/rel).read_text())
   self.assertEqual(hashlib.sha256(raw.encode()).hexdigest(),audit['sourceHashes'][rel])
   for patch in patches:
    self.assertEqual(raw.count(patch['addedText']),patch['count']);raw=raw.replace(patch['addedText'],patch['priorText'])
   self.assertEqual(hashlib.sha256(raw.encode()).hexdigest(),audit['priorHashes'][rel])
 def test_newer_empty_market_board_does_not_revive_old_offers(self):
  from player_explorer_http import cached_market_rows
  old=dict(book='fanduel',metric='PTS',game=GAME,status='ready',finishedAt=100,rows=[row()])
  new={**old,'finishedAt':200,'rows':[]}
  self.assertEqual(cached_market_rows([old,new],GAME['id'],'fanduel',['101'],NOW),[])
  error={**old,'finishedAt':300,'status':'error'}
  self.assertTrue(cached_market_rows([old,error],GAME['id'],'fanduel',['101'],NOW)[0]['priceStale'])
 def test_http_private_and_get_does_not_start_provider_or_models(self):
  from player_explorer_http import attach_player_explorer
  class Base(BaseHTTPRequestHandler):
   def log_message(self,*a):pass
   def do_GET(self):self.send_json({'legacy':True})
   def send_json(self,v,status=200):self.send_response(status);self.end_headers();self.wfile.write(json.dumps(v).encode())
  h=attach_player_explorer(Base,self.root,PLAYERS);http=ThreadingHTTPServer(('127.0.0.1',0),h);threading.Thread(target=http.serve_forever,daemon=True).start();base='http://127.0.0.1:'+str(http.server_port)
  try:
   # No game means no market cache import or history/odds provider request.
   with urlopen(base+'/api/player-explorer?players=101') as f:self.assertTrue(json.load(f)['readOnly'])
   with urlopen(base+'/other') as f:self.assertTrue(json.load(f)['legacy'])
   with self.assertRaises(HTTPError) as err:urlopen(Request(base+'/api/player-explorer?players=101',headers={'Host':'public.example'}))
   self.assertEqual(err.exception.code,403);err.exception.close()
  finally:http.shutdown();http.server_close()
if __name__=='__main__':unittest.main()
