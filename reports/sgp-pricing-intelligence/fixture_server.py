"""Recorded markets and temporary quote/journal DBs; no production writes."""
from pathlib import Path
from datetime import timedelta
import itertools
import sys,importlib.util,json
from urllib.parse import urlsplit
from http.server import ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
spec=importlib.util.spec_from_file_location('compat_fixture',ROOT/'reports/sgp-compatibility/fixture_server.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
from sgp_pricing_intelligence import quick_quote,collect,report
counter=itertools.count(1)
class Handler(m.Handler):
 def do_GET(self):
  if urlsplit(self.path).path=='/api/parlay/pricing-intelligence':return self.reply(report(collect(m.store.path,m.store.path.parent/'empty_bets.db',m.store.path.parent/'empty_shadow.db')))
  return super().do_GET()
 def do_POST(self):
  if urlsplit(self.path).path=='/api/parlay/quote':
   try:
    data=json.loads(self.rfile.read(int(self.headers['Content-Length'])));return self.reply(quick_quote(data,m.store,m.service,clock=lambda:m.store.clock()+timedelta(seconds=next(counter))),201)
   except (ValueError,KeyError) as e:return self.reply({'error':str(e)},400)
  return super().do_POST()
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
