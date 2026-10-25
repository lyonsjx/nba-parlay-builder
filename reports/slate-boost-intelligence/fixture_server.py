"""Temporary isolated UI/engine replay; no provider calls or live writes."""
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit
from datetime import timedelta
import importlib.util,json,tempfile,sys,copy,shutil
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
spec=importlib.util.spec_from_file_location('selected_fixture',ROOT/'reports/selected-game-suggestions/fixture_server.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
for g in m.games:
 for side in ('away','home'):
  ids={'MIA':'1610612748','CHA':'1610612766','BKN':'1610612751','CLE':'1610612739','MIL':'1610612749','PHI':'1610612755'};g[side]['id']=ids[g[side]['abbreviation']];g[side]['nickname']=g[side]['abbreviation']
from slate_boost import SlateBoostService
from parlay_service import ParlayService
from test_slate_boost import promo
folder=tempfile.TemporaryDirectory(prefix='courtside-boost-ui-')
def board(g,metric,book,season,kind):
 b=m.board(g,metric,book,season,kind);b['sourceProvider']='fanlinewire'
 for i,r in enumerate(b['rows']):
  r['threshold']={'PTS':10,'REB':4,'AST':4,'FG3M':1}[metric];r['id']=f'{book}:{g["id"]}:{r["playerId"]}:{metric}:{r["threshold"]}';r['gameStatus']=1
  r['recommendation']['estimatedHit']=93 if (book=='fanduel' and g['id']==m.games[0]['id']) or (book=='bet365' and g['id']==m.games[1]['id']) else 85
 return b
priors={book:{(g['id'],metric):[board(g,metric,book,'2026-27','Regular Season')] for g in m.games for metric in ('PTS','REB','AST','FG3M')} for book in ('fanduel','bet365')}
parlay=ParlayService(lambda:{**m.m.base.schedule(),'games':copy.deepcopy(m.games)},lambda *a:(_ for _ in ()).throw(RuntimeError('No fixture network calls permitted')),lambda day,book:copy.deepcopy(priors[book]),lambda:shutil.which('node'),clock=lambda:m.NOW)
service=SlateBoostService(parlay,Path(folder.name)/'boost.db',clock=lambda:m.NOW)
# Synthetic confirmed offers exist ONLY in this disposable fixture database.
for book in ('fanduel','bet365'):
 p=promo(book);p.update(label='Synthetic '+book+' QA offer',minLegs=6,maxLegs=8,legCounts=[6,7],returnGoal=200,minHit=80,boostPercent=50 if book=='fanduel' else 70);service.save(p)
service.tick()
original_priors=copy.deepcopy(priors)
class Handler(m.Handler):
 def do_GET(self):
  if urlsplit(self.path).path=='/api/slate-boost':return self.reply(service.report())
  if urlsplit(self.path).path=='/fixture/boost':return self.reply({'now':m.NOW.isoformat(),'promotions':service.store.list()})
  return super().do_GET()
 def do_POST(self):
  p=urlsplit(self.path).path
  if p.startswith('/api/slate-boost/') or p.startswith('/fixture/boost/'):
   try:
    d=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
    if p.endswith('/reset'):
     from boost_store import BoostStore
     import uuid
     priors.clear();priors.update(copy.deepcopy(original_priors));service.store=BoostStore(Path(folder.name)/(str(uuid.uuid4())+'.db'),clock=lambda:m.NOW);service.retry.clear();service.last_attempt.clear()
     for book in ('fanduel','bet365'):
      pr=promo(book);pr.update(label='Synthetic '+book+' QA offer',minLegs=6,maxLegs=8,legCounts=[6,7],returnGoal=200,minHit=80,boostPercent=50 if book=='fanduel' else 70);service.save(pr)
     service.tick();return self.reply(service.report())
    if p.endswith('/promotions'):v=service.save(d);service.tick();return self.reply(v)
    if p.endswith('/verify'):return self.reply(service.verify(d['evaluationId']))
    if p.endswith('/quote-status'):return self.reply(service.quote_status(d['evaluationId']))
    if p.endswith('/quote'):return self.reply(service.save_quote(d))
    if p.endswith('/use'):return self.reply(service.use(d))
    if p.endswith('/same-winner'):
     priors['bet365']=copy.deepcopy(priors['fanduel'])
     for bs in priors['bet365'].values():
      b=bs[0];b['book']='bet365'
      for r in b['rows']:r['book']='bet365';r['id']='bet365:'+r['id']
     service.tick();return self.reply(service.report())
    if p.endswith('/price-change'):
     g=m.games[0]
     for metric in ('PTS','REB','AST','FG3M'):
      b=priors['fanduel'][(g['id'],metric)][0];b['finishedAt']=m.NOW.timestamp()+1;b['rows'][0]['american']=-180;b['rows'][0]['decimal']=1+100/180
     return self.reply({'changed':True})
    return self.reply({'error':'Unknown fixture action'},404)
   except (KeyError,ValueError,RuntimeError) as e:return self.reply({'error':str(e)},400)
  return super().do_POST()
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
