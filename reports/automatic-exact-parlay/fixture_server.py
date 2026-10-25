"""Isolated real interactive service/Node; recorded prices/models, no upstream/production DB."""
from pathlib import Path
import sys,importlib.util,copy,json,time,shutil
from urllib.parse import urlsplit,parse_qs
from datetime import datetime,timezone
from http.server import ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
spec=importlib.util.spec_from_file_location('old_fixture',ROOT/'reports/mobile-redesign/fixture_server.py');old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
from parlay_service import ParlayService,node_optimize
NOW=datetime(2026,10,23,16,tzinfo=timezone.utc);DAY='2026-10-23';mode={};calls=[];requests=[]
BASE=next(iter(old.BOARDS.values()))['game'];GAMES=[{**copy.deepcopy(BASE),'id':id,'startsAt':'2026-10-24T01:30:00Z','status':1} for id in ['0022600007','0022600010']]
def board(g,m,b):
 raw=copy.deepcopy(old.BOARDS['0022600007|'+b+'|'+m]);raw.update(game=copy.deepcopy(g),date=DAY,pricesAt=NOW.isoformat(),season='2026-27',seasonType='Regular Season')
 for r in raw['rows']:
  r.update(gameId=g['id'],id=r['id'].replace('0022600007',g['id']),startsAt=g['startsAt'],checkedAt=NOW.isoformat(),updatedAt=NOW.isoformat(),gameStatus=1,priceStale=False,offerUnavailable=False)
  r['recommendation']['asOfDate']=DAY
 return raw
schedule=lambda:{**old.DATA['tonight'],'date':DAY,'season':'2026-27','games':copy.deepcopy(GAMES),'fetchedAt':NOW.isoformat(),'stale':False}
def scan(g,m,day,season,kind,b,cfg,cancel):
 calls.append({'gameId':g['id'],'metric':m,'book':b});time.sleep(mode.get('delay',.03))
 if mode.get('outage')==m:raise RuntimeError('Isolated upstream outage')
 v=board(g,m,b)
 if mode.get('empty')==m:v.update(rows=[],emptyConfirmed=mode.get('confirmed',False))
 return v,{}
def optimize(payload,node):
 if mode.get('forceTimeout'):payload['maxNodes']=1
 return node_optimize(payload,node)
service=ParlayService(schedule,scan,lambda day,b:{},lambda:shutil.which('node'),clock=lambda:NOW,optimizer=optimize)
class Handler(old.Handler):
 def do_GET(self):
  u=urlsplit(self.path);q=parse_qs(u.query);requests.append(('GET',u.path))
  if u.path=='/fixture/status':return self.reply({'calls':calls,'requests':requests})
  if u.path=='/api/tonight':return self.reply(schedule())
  if u.path.startswith('/api/parlay/jobs/'):
   try:return self.reply(service.get(u.path.rsplit('/',1)[-1]))
   except KeyError:return self.reply({'error':'Unknown job'},404)
  if u.path=='/api/prop-board':
   get=lambda key,default='':q.get(key,[default])[0];g=next((g for g in GAMES if g['id']==get('game')),GAMES[0]);return self.reply(board(g,get('metric','PTS'),get('book','fanduel')))
  return super().do_GET()
 def do_POST(self):
  path=urlsplit(self.path).path
  if path.startswith('/api/parlay/') or path=='/fixture/config':
   requests.append(('POST',path));d=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))) or '{}')
   try:
    if path=='/fixture/config':mode.clear();mode.update(d);service.cache.clear();calls.clear();requests.clear();return self.reply({'ok':True})
    if path=='/api/parlay/optimize':return self.reply(service.submit(d),202)
    if path=='/api/parlay/cancel':return self.reply(service.cancel(d['jobId']))
    if path=='/api/parlay/verify':return self.reply(service.verify(d['jobId'],d['ticketId']))
   except BlockingIOError as e:return self.reply({'error':str(e)},429)
   except (ValueError,RuntimeError) as e:return self.reply({'error':str(e)},400)
  return super().do_POST()
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
