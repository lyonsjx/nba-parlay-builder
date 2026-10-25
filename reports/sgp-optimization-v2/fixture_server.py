"""Isolated synthetic UI replay. No providers, production files, bets or forecasts."""
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
import importlib.util,json,tempfile,sys,copy,shutil
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
spec=importlib.util.spec_from_file_location('selected_fixture',ROOT/'reports/selected-game-suggestions/fixture_server.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
from automatic_parlay import AutomaticParlay
from parlay_service import ParlayService
from sgp_feedback import CompatibilityStore
from sgp_pricing_intelligence import quick_quote,safe_context
folder=tempfile.TemporaryDirectory(prefix='automatic-lab-qa-');root=Path(folder.name)
priors={book:{(g['id'],metric):[{**m.board(g,metric,book,'2026-27','Regular Season'),'sourceProvider':'fanlinewire'}] for g in m.games for metric in ('PTS','REB','AST','FG3M')} for book in ('fanduel','bet365')}
schedule={**m.m.base.schedule(),'games':m.games}
compat=CompatibilityStore(root/'compat.db',clock=lambda:m.NOW)
parlay=ParlayService(lambda:schedule,lambda *a:(_ for _ in ()).throw(AssertionError('No fixture provider calls')),lambda day,book:copy.deepcopy(priors[book]),lambda:shutil.which('node'),evidence_loader=compat.list)
auto=AutomaticParlay(parlay,root/'automatic.db',lambda:schedule,compat,clock=lambda:m.NOW)
for book in ('fanduel','bet365'):auto.select(book);auto.maintain()
auto.select('fanduel')
class Handler(m.Handler):
 def do_GET(self):
  u=urlsplit(self.path);q=parse_qs(u.query)
  if u.path=='/api/parlay/automatic':return self.reply(auto.report(q.get('book',['fanduel'])[0]))
  if u.path=='/api/parlay/automatic/compatibility':return self.reply({'evidence':compat.list(q['book'][0],q['game'][0])})
  if u.path=='/fixture/automatic':return self.reply({'now':m.NOW.isoformat(),'progress':auto.progress})
  return super().do_GET()
 def do_POST(self):
  p=urlsplit(self.path).path
  if p.startswith('/api/parlay/automatic/') or p.startswith('/fixture/automatic/'):
   d=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
   try:
    if p.endswith('/select'):return self.reply(auto.select(d['book']))
    if p.endswith('/settings'):r=auto.save(d['book'],d['settings']);auto.maintain();return self.reply(r)
    if p.endswith('/verify'):return self.reply(auto.verify(d['jobId'],d['ticketId']))
    if p.endswith('/quote'):return self.reply(quick_quote(d,compat,auto,clock=lambda:m.NOW),201)
    if p.endswith('/feedback'):
     t,c=auto.generated(d['jobId'],d['ticketId']);r=compat.record(d,t['legs'],c);return self.reply({'observation':r,'evidence':compat.list(r['book'],r['gameId'])})
    if p.endswith('/progress'):auto.progress={'status':'searching','book':'fanduel','gamesCompleted':1,'gamesDiscovered':3,'currentGame':m.games[1]['id'],'legCounts':[3,8],'elapsedMs':12000,'etaSeconds':None};return self.reply({'ok':True})
    if p.endswith('/stale'):auto.save('fanduel',{'returnGoal':350});return self.reply({'ok':True})
    if p.endswith('/reset'):
     for b in ('fanduel','bet365'):auto.select(b);auto.save(b,{});auto.maintain()
     auto.select('fanduel');return self.reply({'ok':True})
   except Exception as e:return self.reply({'error':str(e)},400)
  return super().do_POST()
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
