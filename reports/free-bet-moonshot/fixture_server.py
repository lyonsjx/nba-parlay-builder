"""Recorded markets plus a temporary journal, isolated from production and provider APIs."""
from pathlib import Path
import importlib.util,tempfile,json
from urllib.parse import urlsplit
from http.server import ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('base_fixture',ROOT/'reports/automatic-exact-parlay/fixture_server.py');base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
from betlog import BetStore
folder=tempfile.TemporaryDirectory(prefix='courtside-moonshot-test-');store=BetStore(Path(folder.name)/'bets.sqlite3')
class Handler(base.Handler):
 def do_GET(self):
  if urlsplit(self.path).path=='/api/bets':return self.reply({'bets':store.list(),'check':{'running':False,'unavailableGames':0,'lastFinishedAt':None}})
  return super().do_GET()
 def do_POST(self):
  p=urlsplit(self.path).path
  if p in ('/api/bets','/fixture/settle'):
   d=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))) or '{}')
   try:
    if p=='/api/bets':return self.reply({'bet':store.create(d)},201)
    store.settle_manually(d['id'],d);return self.reply({'ok':True})
   except ValueError as e:return self.reply({'error':str(e)},400)
  return super().do_POST()
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
