"""Isolated, immutable Bulls–Bucks pregame replay; no provider requests or production writes."""
from pathlib import Path
import importlib.util,json,copy
from datetime import datetime,timezone
from http.server import ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('base_fixture',ROOT/'reports/automatic-exact-parlay/fixture_server.py');base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
RAW=json.loads((Path(__file__).parent/'chi-mil-snapshot.json').read_text())
base.NOW=datetime.fromisoformat(RAW[0]['checkedAt'])
game={'id':'0022600099','startsAt':RAW[0]['startsAt'],'status':1,'statusText':'Scheduled','away':{'abbreviation':'CHI','name':'Bulls','score':None},'home':{'abbreviation':'MIL','name':'Bucks','score':None}}
base.GAMES=[game]
def board(g,m,b):
 rows=[{**copy.deepcopy(r),'id':f'{r["gameId"]}:{r["playerId"]}:{r["metric"]}:{r["threshold"]}','sourceProvider':'fanlinewire'} for r in RAW if r['metric']==m]
 return {'status':'ready','game':copy.deepcopy(game),'date':'2026-10-23','season':'2026-27','seasonType':'Regular Season','metric':m,'book':b,'rows':rows,'pricesAt':RAW[0]['checkedAt'],'sourceProvider':'fanlinewire','source':'FanDuel New Jersey via FanLine Wire'}
base.board=board
for b in base.old.DATA['players']['sportsbooks']:
 if b['key']=='fanduel':b['source']='FanDuel New Jersey via FanLine Wire'
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8768),base.Handler).serve_forever()
