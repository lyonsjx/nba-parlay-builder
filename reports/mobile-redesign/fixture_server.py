"""Isolated UI replay. No credentials, database handles, workers or upstream calls."""
from pathlib import Path
import sys,json,copy
from urllib.parse import urlsplit,parse_qs
from http.server import ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from web_assets import AppAssetHandler
from analytics import analyze
DATA=json.loads((Path(__file__).parent/'fixtures/recorded.json').read_text())
BOARDS={k:v['board'] for k,v in DATA['boards'].items()}
class Handler(AppAssetHandler):
 def __init__(self,*args,**kw):super().__init__(*args,directory=str(ROOT/'web'),**kw)
 def log_message(self,*a):pass
 def reply(self,data,code=200):
  raw=json.dumps(data).encode();self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
 def do_GET(self):
  u=urlsplit(self.path); q=parse_qs(u.query); one=lambda k,d='':q.get(k,[d])[0]
  if not u.path.startswith('/api/'):return super().do_GET()
  if u.path=='/api/players':return self.reply(DATA['players'])
  if u.path=='/api/tonight':
   d=copy.deepcopy(DATA['tonight']);d['games']=[copy.deepcopy(next(iter(BOARDS.values()))['game'])];return self.reply(d)
  if u.path=='/api/prop-board':
   b=copy.deepcopy(BOARDS.get(one('game')+'|'+one('book','fanduel')+'|'+one('metric','PTS')))
   if not b:b={'status':'ready','rows':[],'game':{'id':one('game')},'metric':one('metric'),'book':one('book')}
   b.update(season=one('season','2025-26'),seasonType=one('type','Regular Season'));return self.reply(b)
  if u.path=='/api/game-roster':
   b=next(iter(BOARDS.values()));g=b['game'];rows={r['playerId']:r for r in b['rows']}
   return self.reply({'game':g,'season':'2026-27','date':'2026-10-22','source':'Recorded NBA fixture','teams':[{'side':s,'team':g[s],'players':[{'id':id,'name':r['name'],'position':'','number':''} for id,r in rows.items() if r['team']==g[s]['abbreviation']]} for s in ['home','away']]})
  if u.path=='/api/live-game':return self.reply({'error':'Recorded pregame fixture; live feed intentionally unavailable'},503)
  if u.path=='/api/analyze':
   d=copy.deepcopy(DATA['logs'].get(one('player')) or next(iter(DATA['logs'].values())))
   return self.reply({**d,**analyze(d['games'],one('metric','PTS'),float(one('line')) if one('line') else None,one('venue','all'),one('opponent'),int(one('window','10')),one('compareOpponent'))})
  if u.path=='/api/bets':return self.reply(DATA['bets'])
  if u.path=='/api/shadow/report':return self.reply(DATA['shadow'])
  if u.path=='/api/shadow/config':return self.reply(DATA['shadowConfig'])
  if u.path=='/api/shadow/diagnostics.csv':return self.reply({'fixture':True})
  return self.reply({'error':'Fixture route unavailable'},404)
 def do_POST(self):
  n=int(self.headers.get('Content-Length','0'));d=json.loads(self.rfile.read(n) or '{}')
  if self.path=='/api/shadow/context':return self.reply({'contextId':'fixture-only','sampleLimit':12},201)
  if self.path=='/api/shadow/archive':return self.reply({'stored':len(d.get('tickets',[])),'duplicates':0,'eligible':len(d.get('tickets',[])),'unavailableDependency':0,'warnings':[]},201)
  if self.path=='/api/shadow/quote':return self.reply({'quoteId':'fixture-only'},201)
  return self.reply({'error':'Mutating production actions disabled in UI replay'},403)
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
