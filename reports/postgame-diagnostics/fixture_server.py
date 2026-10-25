"""Static real-snapshot replay plus existing recorded app fixture; no live writes."""
from pathlib import Path
import importlib.util
from urllib.parse import urlsplit
from http.server import ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[2];spec=importlib.util.spec_from_file_location('existing_fixture',ROOT/'reports/sgp-pricing-intelligence/fixture_server.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Handler(m.Handler):
 def translate_path(self,path):
  u=urlsplit(path).path
  if u.startswith('/postgame-data/'):
   base=ROOT/'reports/postgame-diagnostics/inputs/web';p=(base/u.lstrip('/')).resolve()
   if p.is_relative_to(base.resolve()):return str(p)
  return super().translate_path(path)
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
