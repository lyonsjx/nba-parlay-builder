"""Isolated recorded prices, synthetic history, temporary journal. No live calls."""
from pathlib import Path
import importlib.util,json,tempfile,sys,copy
from urllib.parse import urlsplit
from http.server import ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
spec=importlib.util.spec_from_file_location('pricing_fixture',ROOT/'reports/sgp-pricing-intelligence/fixture_server.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
from betslip_advisor import AdvisorService
service=m.m.service
folder=tempfile.TemporaryDirectory(prefix='courtside-advisor-qa-')
advisor=AdvisorService(service,Path(folder.name)/'advisor.sqlite3',clock=service.clock)
# Locate the recorded board/schedule entry through its fixture module.
base=m.m.base.base.base.base
class Handler(m.Handler):
 def do_GET(self):
  if urlsplit(self.path).path.startswith('/api/parlay/advisor/jobs/'):
   try:return self.reply(advisor.get(self.path.rsplit('/',1)[-1]))
   except KeyError:return self.reply({'error':'Expired'},404)
  if urlsplit(self.path).path=='/fixture/advisor-slip':
   g=base.GAMES[0];boards=[service.scanner(g,metric,base.DAY,'2026-27','Regular Season','fanduel',{'marketTimeoutSeconds':10},lambda:False)[0] for metric in ('PTS','REB','AST','FG3M')]
   ls=[]
   for b in boards:
    for l in b['rows']:
     if l['recommendation'].get('estimatedHit',0)>=65 and not any(r['playerId']==l['playerId'] for r in ls):ls.append(l);break
   return self.reply({'legs':ls[:3],'now':service.clock().isoformat()})
  if urlsplit(self.path).path=='/fixture/advisor-journal':
   with advisor.connect() as db:return self.reply({'analyses':db.execute('SELECT count(*) FROM advisor_analyses').fetchone()[0],'actions':[r[0] for r in db.execute('SELECT action FROM advisor_interactions ORDER BY rowid')]})
  return super().do_GET()
 def do_POST(self):
  p=urlsplit(self.path).path
  if p.startswith('/api/parlay/advisor'):
   try:
    d=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
    if p.endswith('/verify'):return self.reply(advisor.verify(d['analysisId'],d['proposalId'],d['snapshot']))
    if p.endswith('/feedback'):return self.reply(advisor.feedback(d['analysisId'],d.get('proposalId'),d['action']))
    if p.endswith('/cancel'):return self.reply(advisor.cancel(d['analysisId']))
    return self.reply(advisor.submit(d),202)
   except (ValueError,RuntimeError,KeyError,BlockingIOError) as e:return self.reply({'error':str(e)},400)
  return super().do_POST()
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
