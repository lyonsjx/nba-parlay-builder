"""One source-equivalent request; outputs status/counts only, never URLs or credentials."""
import os,json,re
from pathlib import Path
import requests
cache=json.loads(Path('.cache/fanduel/2026-10-23_0022600099_PTS_v2.json').read_text())
try:
 r=requests.get('https://api.the-odds-api.com/v4/sports/basketball_nba/events/'+cache['eventId']+'/odds',params={'apiKey':os.environ['THE_ODDS_API_KEY'],'bookmakers':'fanduel','markets':'player_points_alternate','oddsFormat':'american'},timeout=20)
 try:data=r.json()
 except ValueError:data={}
 code=data.get('error_code') if isinstance(data,dict) else None
 if code and not re.fullmatch('[A-Z_0-9]+',str(code)):code='unrecognized'
 print(json.dumps({'httpStatus':r.status_code,'errorCode':code,'remainingCredits':r.headers.get('x-requests-remaining'),'bookmakers':len(data.get('bookmakers',[])) if isinstance(data,dict) else None,'marketKeys':[m.get('key') for b in data.get('bookmakers',[]) for m in b.get('markets',[])] if isinstance(data,dict) else []}))
except requests.RequestException as error:print(json.dumps({'transportError':type(error).__name__}))
