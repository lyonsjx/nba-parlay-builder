"""Temporary compatibility DB and recorded markets; no live sportsbook feedback."""
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
import importlib.util,json
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('sgp_fixture',ROOT/'reports/sgp-optimizer/fixture_server.py');base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
from sgp_feedback import CompatibilityStore
store=CompatibilityStore(Path(base.base.folder.name)/'compatibility.sqlite3',clock=lambda:base.base.base.base.NOW)
service=base.base.base.base.service;service.evidence=store.list
class Handler(base.base.Handler):
 def do_GET(self):
  u=urlsplit(self.path);q=parse_qs(u.query)
  if u.path=='/api/parlay/compatibility':return self.reply({'evidence':store.list(q['book'][0],q['game'][0]),'patterns':store.patterns()})
  return super().do_GET()
 def do_POST(self):
  u=urlsplit(self.path)
  if u.path=='/api/parlay/feedback':
   d=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))))
   try:
    t,c=service.generated(d['jobId'],d['ticketId']);r=store.record(d,t['legs'],c);return self.reply({'observation':r,'evidence':store.list(r['book'],r['gameId'])},201)
   except (ValueError,KeyError) as e:return self.reply({'error':str(e)},400)
  if u.path=='/fixture/reset-compatibility':
   self.rfile.read(int(self.headers.get('Content-Length','0')))
   with store.connect() as db:db.execute('DELETE FROM observations')
   return self.reply({'ok':True})
  return super().do_POST()
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
