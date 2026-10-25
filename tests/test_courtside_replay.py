import copy,json,sqlite3,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from courtside_replay import (clock_label,event_frames,quarter_frames,build_replay,GameReplay,ReplayStore,normalize_actions,digest,clock_seconds)

GID='0022600104';AT='2026-10-25T09:00:00Z'
NOW=1792944000

def box():
 def team(code,pid,name,points,reb,ast,threes):
  return dict(teamId=pid+1000,teamTricode=code,statistics={'points':points},players=[dict(personId=pid,firstName=name,familyName='Player',nameI=name[0]+'. Player',statistics=dict(points=points,reboundsTotal=reb,assists=ast,threePointersMade=threes))])
 return {'boxScoreTraditional':{'gameId':GID,'awayTeam':team('MIA',101,'Alpha',3,1,0,1),'homeTeam':team('CHA',102,'Beta',2,0,1,0)}}

def raw(ot=False):
 rows=[]
 def event(p,clock,kind,**kw):
  rows.append(dict(actionId=len(rows)+1,actionNumber=len(rows)+10,period=p,clock=clock,actionType=kind,subType='',personId=0,teamTricode='',description='',scoreAway='',scoreHome='')|kw)
 for p in range(1,6 if ot else 5):
  event(p,'PT12M00.00S' if p<=4 else 'PT05M00.00S','period');rows[-1]['subType']='start'
  if p==1:
   event(p,'PT11M00.00S','Made Shot',personId=101,teamTricode='MIA',playerName='Player',playerNameI='A. Player',shotResult='Made',shotValue=3,description='Player 3PT Jump Shot (3 PTS)',scoreAway='3',scoreHome='0')
   event(p,'PT10M00.00S','Rebound',personId=101,teamTricode='MIA',description='Player REBOUND (Off:0 Def:1)')
   event(p,'PT09M00.00S','Made Shot',personId=102,teamTricode='CHA',shotResult='Made',shotValue=2,description='Player Jump Shot (2 PTS) (Player 1 AST)',scoreAway='3',scoreHome='2')
  event(p,'PT00M00.00S','period',scoreAway='3',scoreHome='2');rows[-1]['subType']='end'
 return {'game':{'gameId':GID,'actions':rows}}

def ticket(**kw):
 return dict(id='recorded',book='bet365',stake=25,boostPercent=30,quotedAmerican=775,baseDecimal=8.75,priceSource='quote',settlement={'manual':False,'status':'lost'},legs=[dict(id='a',gameId=GID,gameLabel='MIA @ CHA',startsAt='2026-10-24T22:00:00Z',playerId='101',name='Alpha Player',metric='PTS',threshold=3,book='bet365')],**kw)

def official():
 return dict(id=GID,status=3,source='nba_api / NBA Stats',fetchedAt=AT,players={'101':dict(played=True,statistics=box()['boxScoreTraditional']['awayTeam']['players'][0]['statistics'])})

def evidence():return {'box':box(),'pbp':raw(),'fetchedAt':AT,'hash':'x'}

class ReplayTests(unittest.TestCase):
 def test_order_and_accumulation(self):
  a=raw();a['game']['actions'].reverse();f,p,t,bad=event_frames(a,box(),GID)
  self.assertEqual(f[-1]['values']['101'],dict(PTS=3,REB=1,AST=0,FG3M=1));self.assertFalse(bad);self.assertEqual(f[1]['label'],'Q1 · 11:00');self.assertEqual(clock_label(22.9),'0:22.9')
 def test_and_one_description_counter_does_not_credit_free_throw_early(self):
  a=raw();shot=a['game']['actions'][1];shot.update(shotValue=2,description='Player Layup (3 PTS)')
  ft={**shot,'actionId':3,'actionType':'Free Throw','shotValue':0,'shotResult':'','description':'Player Free Throw 1 of 1 (3 PTS)'}
  for e in a['game']['actions'][2:]:e['actionId']+=1
  a['game']['actions'].insert(2,ft);b=box();b['boxScoreTraditional']['awayTeam']['players'][0]['statistics']['threePointersMade']=0
  f,_,_,bad=event_frames(a,b,GID);self.assertEqual(f[1]['values']['101']['PTS'],2);self.assertEqual(f[2]['values']['101']['PTS'],3);self.assertNotIn(('101','PTS'),bad)
 def test_shared_action_number_is_not_a_duplicate_event(self):
  a=raw();a['game']['actions'][2]['actionNumber']=a['game']['actions'][1]['actionNumber'];self.assertTrue(event_frames(a,box(),GID)[0])
 def test_conflicting_event_id_is_rejected(self):
  a=raw();a['game']['actions'].append({**a['game']['actions'][1],'description':'conflicting revision'})
  with self.assertRaises(ValueError):event_frames(a,box(),GID)
 def test_clock_conflict_and_bad_clock(self):
  a=raw();a['game']['actions'][2]['clock']='PT11M30.00S'
  with self.assertRaises(ValueError):event_frames(a,box(),GID)
  for s in ['bad','PT05M60S','PT06M00S']:
   with self.assertRaises(ValueError):clock_seconds(s,5)
 def test_overtime(self):
  f,*_=event_frames(raw(True),box(),GID);self.assertEqual(f[-1]['label'],'End 1OT');self.assertEqual(f[-1]['period'],5)
 def test_incomplete_periods_are_not_replayed(self):
  a=raw();a['game']['actions'].pop()
  with self.assertRaises(ValueError):event_frames(a,box(),GID)
 def test_final_mismatch_withholds_only_that_stat(self):
  b=box();b['boxScoreTraditional']['awayTeam']['players'][0]['statistics']['reboundsTotal']=2
  f,_,_,bad=event_frames(raw(),b,GID);self.assertIn(('101','REB'),bad);self.assertIsNone(f[-1]['values']['101']['REB']);self.assertEqual(f[-1]['values']['101']['PTS'],3)
 def test_counter_jump_is_not_precise_achievement(self):
  a=raw();a['game']['actions'][1]['description']='Player 3PT (6 PTS)';b=box();b['boxScoreTraditional']['awayTeam']['players'][0]['statistics']['points']=6
  f,_,_,bad=event_frames(a,b,GID);self.assertIn(('101','PTS'),bad)
 def test_ambiguous_assist_identity_does_not_guess(self):
  b=box();b['boxScoreTraditional']['homeTeam']['players'].append(dict(personId=103,firstName='Gamma',familyName='Player',nameI='G. Player',statistics=dict(points=0,reboundsTotal=0,assists=0,threePointersMade=0)))
  _,_,_,bad=event_frames(raw(),b,GID);self.assertIn(('102','AST'),bad)
 def test_corrections_can_remove_a_previously_achieved_leg(self):
  a=raw();r=copy.deepcopy(a['game']['actions'][2]);r.update(actionId=4,clock='PT09M30.00S',description='Player REBOUND (Off:0 Def:0)');
  for e in a['game']['actions'][3:]:e['actionId']+=1
  a['game']['actions'].insert(3,r);b=box();b['boxScoreTraditional']['awayTeam']['players'][0]['statistics']['reboundsTotal']=0
  t=ticket();t['legs'][0].update(metric='REB',threshold=1);f=official();f['players']['101']['statistics']['reboundsTotal']=0
  r=build_replay(t,f,dict(box=b,pbp=a,fetchedAt=AT),NOW);self.assertTrue(r['achievements'][0]['laterRevised']);self.assertEqual(r['nbaOutcome'],'lost');self.assertTrue(any(v.get('corrections') for v in r['frames']))
 def test_quarter_only_has_no_clock(self):
  f,p,teams,_=event_frames(raw(),box(),GID)
  q={'gameId':GID,'source':'nba_api BoxScoreTraditionalV3 periods','periods':[{'period':x['period'],'values':x['values'],'score':x['score']} for x in f if x['kind']=='period']}
  frames,*_=quarter_frames(q,box(),GID);self.assertTrue(all(x['clock'] is None for x in frames))
  r=build_replay(ticket(),official(),dict(box=box(),quarters=q,fetchedAt=AT),NOW);self.assertEqual(r['mode'],'period-only');self.assertEqual(r['achievements'][0]['at'],'End Q1')
  q['periods'].pop();
  with self.assertRaises(ValueError):quarter_frames(q,box(),GID)
 def test_missing_pbp_is_honest_final_only_no_achievement_clock(self):
  r=build_replay(ticket(),official(),{},NOW);self.assertEqual(r['mode'],'final-only');self.assertEqual(len(r['frames']),1);self.assertIsNone(r['achievements'][0]['index']);self.assertEqual(r['nbaOutcome'],'won')
 def test_final_grading_reuses_tracker_and_does_not_mutate(self):
  t=ticket();before=digest(t);r=build_replay(t,official(),evidence(),NOW)
  self.assertEqual(digest(t),before);self.assertEqual(r['frames'][-1]['legs'][0]['status'],'hit');self.assertFalse(r['ticket']['cashConfirmed']);self.assertEqual(r['ticket']['quotedAmerican'],775)
 def test_unknown_identity_withholds_timing(self):
  t=ticket();t['legs'][0]['name']='Wrong Player';r=build_replay(t,official(),evidence(),NOW);self.assertIsNone(r['achievements'][0]['at']);self.assertTrue(r['issues'])
 def test_same_game_and_final_required(self):
  t=ticket();t['legs'].append({**t['legs'][0],'gameId':'0022600000'})
  with self.assertRaises(ValueError):build_replay(t,official(),evidence(),NOW)
  with self.assertRaises(ValueError):build_replay(ticket(),{**official(),'status':2},evidence(),NOW)
 def test_bookmaker_confirmation_is_separate(self):
  t=ticket();t['settlement'].update(manual=True,confirmed=True,status='won',returned=276.87,settledAt=AT)
  r=build_replay(t,official(),evidence(),NOW);self.assertEqual(r['ticket']['settlement']['returned'],276.87);self.assertTrue(r['ticket']['cashConfirmed'])
 def test_background_shared_fetch_failure_backoff_and_vintages(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);(root/'data').mkdir();(root/'.cache/nba').mkdir(parents=True)
   (root/'.cache/nba'/f'bet_result_{GID}.json').write_text(json.dumps(official()))
   with sqlite3.connect(root/'data/postgame_diagnostics.sqlite3') as db:db.execute('CREATE TABLE pg_meta(key TEXT PRIMARY KEY,payload TEXT NOT NULL)')
   calls=[];gate=__import__('threading').Event()
   def load(gid):calls.append(gid);gate.wait(1);return evidence()
   s=GameReplay(root,lambda:[ticket()],loader=load,clock=lambda:NOW)
   self.assertTrue(s.report('recorded')['loading']);self.assertTrue(s.report('recorded')['loading']);gate.set();s.pool.shutdown(wait=True)
   self.assertEqual(calls,[GID]);self.assertEqual(s.report('recorded')['mode'],'play-by-play')
   store=ReplayStore(root);value=store.get(GID);store.put(GID,value)
   with sqlite3.connect(store.path) as db:self.assertEqual(db.execute('select count(*) from pg_meta').fetchone()[0],2)
 def test_failed_retrieval_does_not_spin(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);(root/'data').mkdir();(root/'.cache/nba').mkdir(parents=True);(root/'.cache/nba'/f'bet_result_{GID}.json').write_text(json.dumps(official()))
   class Store:
    def get(self,g):return {}
   calls=[]
   def fail(g):calls.append(g);raise RuntimeError('offline')
   s=GameReplay(root,lambda:[ticket()],loader=fail,clock=lambda:NOW,store=Store());s.report('recorded');s.pool.shutdown(wait=True);r=s.report('recorded');self.assertEqual(calls,[GID]);self.assertFalse(r['loading']);self.assertIsNotNone(r['collectionError'])
 def test_period_range_fallback_validates_line_scores(self):
  from courtside_replay import nba_evidence
  from types import SimpleNamespace as NS
  from nba_api.stats.endpoints import boxscoretraditionalv3,boxscoresummaryv3,playbyplayv3
  b=box();q=copy.deepcopy(b);summary={'boxScoreSummary':dict(gameId=GID,gameStatus=3,period=4,awayTeam={'periods':[{'period':i,'score':3 if i==1 else 0} for i in range(1,5)]},homeTeam={'periods':[{'period':i,'score':2 if i==1 else 0} for i in range(1,5)]})}
  params=[]
  def load(gid,**kw):params.append(kw);return NS(get_dict=lambda:q)
  with patch.object(boxscoretraditionalv3,'BoxScoreTraditionalV3',side_effect=load),patch.object(boxscoresummaryv3,'BoxScoreSummaryV3',return_value=NS(get_dict=lambda:summary)),patch.object(playbyplayv3,'PlayByPlayV3',side_effect=ValueError()):
   r=nba_evidence(GID);self.assertEqual(len(r['quarters']['periods']),4);self.assertEqual(params[1]['range_type'],2);self.assertEqual(params[1]['end_range'],7200)

if __name__=='__main__':unittest.main()

class ReplayHttpTests(unittest.TestCase):
 def test_private_directory_and_missing_ticket_are_read_only(self):
  from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
  from courtside_replay_http import attach_replay
  import threading,urllib.request,urllib.error
  class Base(BaseHTTPRequestHandler):
   def send_json(self,value,status=200):
    self.send_response(status);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(json.dumps(value).encode())
   def do_GET(self):self.send_json({'original':True})
   def log_message(self,*args):pass
  with tempfile.TemporaryDirectory() as root:
   h=attach_replay(Base,root,lambda:[]);s=ThreadingHTTPServer(('127.0.0.1',0),h);thread=threading.Thread(target=s.serve_forever,daemon=True);thread.start();url='http://127.0.0.1:'+str(s.server_port)
   try:
    self.assertEqual(json.load(urllib.request.urlopen(url+'/api/game-replay'))['tickets'],[])
    self.assertTrue(json.load(urllib.request.urlopen(url+'/elsewhere'))['original'])
    with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(url+'/api/game-replay?ticket=missing')
    self.assertEqual(error.exception.code,422)
    with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(urllib.request.Request(url+'/api/game-replay',headers={'Host':'public.example'}))
    self.assertEqual(error.exception.code,403)
    self.assertFalse((Path(root)/'data').exists())
   finally:s.shutdown();s.server_close();h.game_replay.pool.shutdown(wait=True);thread.join()

class ReplayScopeTests(unittest.TestCase):
 def test_exact_links_and_http_adapter_are_only_changes_to_prior_sources(self):
  from replay_audit_guard import before_replay
  root=Path(__file__).resolve().parents[1];audit=json.loads((root/'docs/courtside-replay-source-hashes.json').read_text())
  for rel in audit['sourceReversals']:
   original=before_replay(rel,(root/rel).read_bytes());self.assertEqual(__import__('hashlib').sha256(original).hexdigest(),audit['priorHashes'][rel])
