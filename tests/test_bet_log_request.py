"""Exercise the compact browser payload against the unchanged private journal API."""
import json,subprocess,tempfile,threading,unittest,uuid
from pathlib import Path
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import Request,urlopen
from duplicate_bets import GuardedJournalStore

class LogRequestTests(unittest.TestCase):
 def test_seven_and_eight_leg_quotes_fit_and_log_idempotently(self):
  import server
  from sgp_feedback import ticket_id
  with tempfile.TemporaryDirectory() as folder:
   store=GuardedJournalStore(Path(folder)/'journal.db')
   with patch.object(server,'BET_STORE',store),patch.object(server,'BET_CHECKER',SimpleNamespace(kick=lambda **kw:None)):
    http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);worker=threading.Thread(target=http.serve_forever,daemon=True);worker.start();url=f'http://127.0.0.1:{http.server_port}'
    try:
     for n in (7,8):
      legs=[dict(id=f'0022600116:{n*100+i}:PTS:10',gameId='0022600116',playerId=str(n*100+i),name=f'Player {i}',gameLabel='AAA @ BBB',startsAt='2026-10-25T23:00:00Z',metric='PTS',threshold=10,american=-200,decimal=1.5,book='bet365',recommendation={'analysis':'x'*20000}) for i in range(n)]
      q=dict(ticketId=ticket_id(legs),book='bet365',american=550,observedAt='2026-10-25T18:00:00Z',sourceType='user-observation',allLegsAccepted=True,needsCheck=False,terms=dict(stake=25,boost=30,funding='cash',bonusStakeReturned=False),legs=legs)
      draft=dict(legs=legs,stake=25,boostPercent=30,quotedAmerican='+550',quoteObservation=q,funding='cash',bonusStakeReturned=False,requestId=str(uuid.uuid4()))
      self.assertGreater(len(json.dumps(draft)),65536)
      script="import {betLogRequest} from './web/bet-log-request.mjs';let s='';for await(const c of process.stdin)s+=c;process.stdout.write(JSON.stringify(betLogRequest(JSON.parse(s))));"
      body=subprocess.check_output(['node','--input-type=module','-e',script],input=json.dumps(draft).encode(),cwd=Path(__file__).resolve().parents[1]);self.assertLess(len(body),6000)
      def post():
       with urlopen(Request(url+'/api/bets',data=body,headers={'Content-Type':'application/json','Origin':url})) as response:return json.load(response)['bet']
      bet=post();self.assertEqual(post()['id'],bet['id']);self.assertEqual(len(bet['legs']),n);self.assertEqual(bet['stake'],25);self.assertEqual(bet['boostPercent'],30);self.assertEqual(bet['quoteObservation']['american'],550);self.assertNotIn('legs',bet['quoteObservation'])
     self.assertEqual(len(store.list()),2)
    finally:http.shutdown();http.server_close();worker.join()
