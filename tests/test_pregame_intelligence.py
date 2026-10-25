"""Availability fixtures are synthetic and pre-tip; no provider or wager writes."""
import copy,json,tempfile,threading,time,unittest
from pathlib import Path
from datetime import datetime,timedelta,timezone
from pregame_sources import official_records,official_url,espn_records,PublicSources
from pregame_intelligence import PregameService,classify,role_summary,blocked,lineup_changes
NOW=datetime(2026,10,24,21,tzinfo=timezone.utc)
GAME={'id':'0022600100','status':1,'startsAt':'2026-10-24T23:00:00Z','away':{'id':'1','abbreviation':'BOS'},'home':{'id':'2','abbreviation':'NYK'}}
ROW={'playerId':'100','name':'Sample Player','team':'BOS','teamId':'1','gameId':GAME['id'],'gameStatus':1,'startsAt':GAME['startsAt'],'recommendation':{'estimatedHit':85,'lower':70,'eligible':True}}
def record(status='Out',**kw):return dict(name='Sample Player',team='BOS',status=status,source='NBA official injury report',sourceUrl='https://official.nba.com/',reportedAt=(NOW-timedelta(minutes=5)).isoformat(),retrievedAt=NOW.isoformat(),gameDate='2026-10-24',matchup='BOS@NYK',confirmed=True,gameScoped=True,**kw)
def fixture(status='Out'):
 return {'snapshotId':'one','retrievedAt':NOW.isoformat(),'sources':[{'source':'NBA official injury report','records':[record(status)]}], 'rosters':{GAME['id']:{'teams':[{'team':GAME['away'],'players':[{'id':'100','name':'Sample Player'}],'fetchedAt':NOW.isoformat()}]}}}
class AvailabilityTests(unittest.TestCase):
 def test_out_blocks_without_mutating_probability_or_market(self):
  with tempfile.TemporaryDirectory() as f:
   s=PregameService(f,None,lambda *a:None,clock=lambda:NOW);s.snapshot=fixture();s.games[GAME['id']]=GAME;r=s.annotate(ROW)
   self.assertTrue(blocked(r,NOW));self.assertEqual(r['recommendation'],ROW['recommendation']);self.assertNotIn('pregame',ROW);self.assertTrue(r['pregame']['identityVerified'])
 def test_all_designations_are_distinct_and_only_confirmed_out_blocks(self):
  for status in ('Out','Doubtful','Questionable','Probable','Available'):
   a=classify([record(status)],GAME,NOW);self.assertEqual(a['status'],status);self.assertEqual(a['confirmedUnavailable'],status=='Out')
 def test_missing_report_never_means_available(self):
  a=classify([],GAME,NOW);self.assertEqual(a['status'],'Unknown');self.assertFalse(a['current']);self.assertFalse(a['confirmedUnavailable'])
 def test_conflict_is_exposed_and_current_official_out_is_conservative(self):
  x=record('Available');x['source']='ESPN';x['confirmed']=False;x['gameScoped']=False
  a=classify([record(),x],GAME,NOW);self.assertTrue(a['conflict']);self.assertTrue(a['confirmedUnavailable']);self.assertEqual(a['status'],'Unknown')
 def test_stale_publication_or_retrieval_cannot_exclude(self):
  for field in ('reportedAt','retrievedAt'):
   r=record();r[field]=(NOW-timedelta(hours=2)).isoformat();self.assertFalse(classify([r],GAME,NOW)['confirmedUnavailable'])
 def test_future_and_posttip_records_are_not_pregame(self):
  for field in ('reportedAt','retrievedAt'):
   r=record();r[field]=(NOW+timedelta(hours=4)).isoformat();self.assertFalse(classify([r],GAME,NOW)['current'])
  self.assertFalse(classify([record()],{**GAME,'status':2},NOW)['current'])
  self.assertFalse(classify([record()],GAME,NOW+timedelta(hours=3))['current'])
 def test_wrong_day_or_opponent_never_matches(self):
  for field,value in [('gameDate','2026-10-25'),('matchup','BOS@MIA')]:
   r=record();r[field]=value;self.assertFalse(classify([r],GAME,NOW)['current'])
 def test_espn_out_is_crosscheck_not_confirmed_game_absence(self):
  r=record();r.update(confirmed=False,gameScoped=False,source='ESPN');a=classify([r],GAME,NOW);self.assertEqual(a['status'],'Out');self.assertFalse(a['confirmedUnavailable'])
 def test_identity_and_assignment_must_be_current_and_unique(self):
  with tempfile.TemporaryDirectory() as f:
   for change in ('id','team','stale','duplicate','rosterAge','teamId'):
    s=PregameService(f,None,lambda *a:None,clock=lambda:NOW);s.snapshot=fixture();row=copy.deepcopy(ROW);side=s.snapshot['rosters'][GAME['id']]['teams'][0]
    if change=='id':row['playerId']=None
    if change=='team':row['team']='NYK'
    if change=='teamId':row['teamId']='other'
    if change=='stale':side['stale']=True
    if change=='duplicate':side['players'].append({'id':'101','name':'Sample Player'})
    if change=='rosterAge':side['fetchedAt']=(NOW-timedelta(hours=2)).isoformat()
    self.assertFalse(blocked(s.annotate(row,GAME),NOW),change)
 def test_late_scratch_refresh_changes_evidence_not_model(self):
  with tempfile.TemporaryDirectory() as f:
   s=PregameService(f,None,lambda *a:None,clock=lambda:NOW);s.snapshot=fixture('Available');a=s.annotate(ROW,GAME);s.snapshot=fixture('Out');s.snapshot['snapshotId']='two';b=s.annotate(ROW,GAME)
   self.assertFalse(blocked(a,NOW));self.assertTrue(blocked(b,NOW));self.assertEqual(a['recommendation'],b['recommendation'])
 def test_lineups_require_explicit_confirmation_pretip_and_nba_team_id(self):
  with tempfile.TemporaryDirectory() as f:
   for status,game_status,expected in [('Confirmed',1,'Confirmed starter'),('Projected',1,'Projected starter'),('Confirmed',3,'Unknown')]:
    s=PregameService(f,None,lambda *a:None,clock=lambda:NOW);s.snapshot=fixture('Probable');s.snapshot['lineups']={'games':[{'gameId':GAME['id'],'gameStatus':game_status,'awayTeam':{'teamId':'1','players':[{'personId':100,'teamId':'1','lineupStatus':status,'timestamp':'2026-10-24T16:50:00'}]}}]}
    p=s.annotate(ROW,GAME)['pregame'];self.assertEqual(p['lineup']['status'],expected);self.assertEqual(p['availability']['status'],'Probable')
 def test_unavailable_evidence_expires_without_changing_probabilities(self):
  a=classify([record()],GAME,NOW);row={**ROW,'pregame':{'availability':a}}
  self.assertTrue(blocked(row,NOW));self.assertFalse(blocked(row,NOW+timedelta(minutes=25)))
class RoleTests(unittest.TestCase):
 def games(self):return [{'date':f'2026-10-{23-i:02d}','MIN':m,'team':'BOS','id':str(i)} for i,m in enumerate([35,36,34,36,35,15,14,16,14,15])]
 def test_today_minutes_and_invalid_values_excluded(self):
  gs=self.games();expected=role_summary(gs,[],'2026-10-24','BOS');a=role_summary(gs+[{'date':'2026-10-24','MIN':80,'id':'target','team':'BOS'},{'date':'2026-10-22','MIN':float('nan'),'team':'BOS'}],[],'2026-10-24','BOS');self.assertEqual(a,expected);self.assertGreater(a['recentChange'],15);self.assertGreater(a['last10SD'],9)
 def test_new_team_and_recent_signing_stay_descriptive(self):
  a=role_summary([],self.games(),'2026-10-24','NYK');self.assertTrue(a['roleIndicators']['teamChanged']);self.assertEqual(a['currentTeamAppearances'],0);self.assertTrue(a['warnings'])
  b=role_summary([],[],'2026-10-24','NYK');self.assertEqual(b['sample'],0);self.assertIsNone(b['last10Mean']);self.assertTrue(b['warnings'])
 def test_b2b_uses_prior_completed_team_game_and_fresh_source_only(self):
  schedule=[{'startsAt':'2026-10-23T23:00:00Z','teams':['1','2'],'status':3},{'startsAt':GAME['startsAt'],'teams':['1'],'status':3}]
  a=role_summary(self.games(),[],'2026-10-24','BOS',schedule,'1',True);self.assertTrue(a['backToBack']);self.assertEqual(a['teamRestDays'],0)
  self.assertIsNone(role_summary(self.games(),[],'2026-10-24','BOS',schedule,'1',False)['backToBack'])
class SourceTests(unittest.TestCase):
 def test_multiline_pdf_and_page_shift_never_bleed_team_or_date(self):
  text='Injury Report: 10/24/26 04:45 PM\nGame Date  Game Time  Matchup  Team  Player Name  Current Status  Reason\n10/24/2026  07:00 (ET)  BOS@NYK  Boston Celtics  Player, Sample  Out  Injury\n Page 1 of 2\n Injury Report: 10/24/26 04:45 PM\n  New York Knicks  Other, Player  Questionable\n10/25/2026  08:00 (ET)  BOS@MIA  Miami Heat  Another, Name  Probable  Rest\n'
  r=official_records(text,'url',NOW.isoformat())['records'];self.assertEqual(len(r),3);self.assertEqual([x['team'] for x in r],['BOS','NYK','MIA']);self.assertEqual(r[2]['gameDate'],'2026-10-25');self.assertEqual(r[0]['name'],'Sample Player')
 def test_unknown_espn_day_to_day_is_not_questionable(self):
  p={'injuries':[{'displayName':'Boston Celtics','injuries':[{'status':'Day-To-Day','date':NOW.isoformat(),'athlete':{'displayName':'Sample Player'}}]}]};self.assertFalse(espn_records(p,NOW.isoformat())['records'])
 def test_public_url_is_one_published_quarter_not_unbounded_probing(self):
  url=official_url(NOW);self.assertTrue(url.endswith('2026-10-24_04_45PM.pdf'))
 def test_official_cache_does_not_relabel_retrieval_time(self):
  from unittest.mock import patch
  s=PublicSources();calls=[]
  s.get=lambda *args:calls.append(args) or b'%PDF-fixture'
  with patch('pregame_sources.pdf_text',return_value='Injury Report: 10/24/26 04:45 PM\n10/24/2026  07:00 (ET)  BOS@NYK  Boston Celtics  Player, Sample  Out'):
   a=s.official(NOW);b=s.official(NOW+timedelta(seconds=30));self.assertEqual(a,b);self.assertEqual(len(calls),1)
 def test_singleflight_reuses_scheduler_refresh_and_preserves_failed_source(self):
  event=threading.Event();calls=[]
  class Fake:
   def fetch(self,now):calls.append(1);event.wait(2);return {'retrievedAt':now.isoformat(),'sources':[],'errors':[{'source':'official'}]}
  with tempfile.TemporaryDirectory() as f:
   s=PregameService(f,lambda *a:fixture()['rosters'][GAME['id']],lambda *a:None,Fake(),lambda:NOW);s.snapshot=fixture();s.request({'games':[GAME]});s.request({'games':[GAME]});event.set()
   until=time.monotonic()+3
   while s.active and time.monotonic()<until:time.sleep(.01)
   self.assertEqual(len(calls),1);self.assertTrue(s.snapshot['sources']);self.assertEqual(s.snapshot['sources'][0]['records'][0]['retrievedAt'],NOW.isoformat());self.assertEqual(len(list((Path(f)/'data/pregame-intelligence').glob('*.json'))),2)
 def test_historical_model_hashes_remain_pinned(self):
  import hashlib
  root=Path(__file__).resolve().parents[1]
  for p,h in json.loads((root/'deploy/artifacts.json').read_text())['frozenFiles'].items():self.assertEqual(hashlib.sha256((root/p).read_bytes()).hexdigest(),h,p)
if __name__=='__main__':unittest.main()

class HttpTests(unittest.TestCase):
 def test_private_endpoint_and_full_market_preservation(self):
  from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
  from types import SimpleNamespace
  from urllib.request import urlopen,Request
  from urllib.error import HTTPError
  from pregame_http import attach_pregame
  class Base(BaseHTTPRequestHandler):
   def log_message(self,*a):pass
   def send_json(self,payload,status=200):
    raw=json.dumps(payload).encode();self.send_response(status);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
   def do_GET(self):self.send_json({'game':GAME,'rows':[ROW]})
  with tempfile.TemporaryDirectory() as f:
   parlay=SimpleNamespace(schedule=lambda:{'games':[GAME]});handler=attach_pregame(Base,Path(f),parlay,None,None,lambda *a:None)
   handler.pregame.clock=lambda:NOW;handler.pregame.request=lambda schedule:None;handler.pregame.snapshot=fixture();handler.pregame.games[GAME['id']]=GAME
   http=ThreadingHTTPServer(('127.0.0.1',0),handler);t=threading.Thread(target=http.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{http.server_port}'
   try:
    with urlopen(url+'/api/prop-board') as r:board=json.load(r)
    self.assertEqual(len(board['rows']),1);self.assertEqual(board['rows'][0]['recommendation'],ROW['recommendation']);self.assertTrue(blocked(board['rows'][0],NOW))
    with urlopen(url+'/api/pregame') as r:report=json.load(r)
    self.assertFalse(report['probabilitiesAdjusted']);self.assertTrue(report['players'])
    with self.assertRaises(HTTPError) as r:urlopen(Request(url+'/api/pregame',headers={'Host':'evil.example'}))
    self.assertEqual(r.exception.code,403)
   finally:http.shutdown();http.server_close();t.join()

class LineupChangeTests(unittest.TestCase):
 def test_complete_announcements_changed_but_final_or_partial_feed_is_not_pregame_evidence(self):
  def snapshot(ids,state=1):return {'retrievedAt':NOW.isoformat(),'lineups':{'games':[{'gameId':GAME['id'],'gameStatus':state,'awayTeam':{'teamId':'1','players':[{'personId':i,'teamId':'1','lineupStatus':'Confirmed'} for i in ids]}}]}}
  old=snapshot(range(1,6));old['retrievedAt']=(NOW-timedelta(minutes=5)).isoformat();new=snapshot(range(2,7))
  changes=lineup_changes(old,new,[GAME],NOW);self.assertEqual(len(changes),1);self.assertEqual(changes[0]['playerIds'],['1','6'])
  self.assertEqual(lineup_changes(old,snapshot(range(2,6)),[GAME],NOW),[])
  self.assertEqual(lineup_changes(old,snapshot(range(2,7),3),[GAME],NOW),[])

class ExpiryBoundaryTests(unittest.TestCase):
 def test_shared_annotation_cache_never_extends_source_freshness(self):
  clock=[NOW]
  with tempfile.TemporaryDirectory() as f:
   s=PregameService(f,None,lambda *a:None,clock=lambda:clock[0]);s.snapshot=fixture();s.snapshot['sources'][0]['records'][0]['retrievedAt']=(NOW-timedelta(seconds=1199)).isoformat()
   a=s.annotate(ROW,GAME);self.assertTrue(a['pregame']['availability']['current']);self.assertTrue(blocked(a,NOW))
   clock[0]=NOW+timedelta(seconds=3);b=s.annotate(ROW,GAME);self.assertFalse(b['pregame']['availability']['current']);self.assertFalse(blocked(b,clock[0]));self.assertEqual(a['recommendation'],b['recommendation'])
