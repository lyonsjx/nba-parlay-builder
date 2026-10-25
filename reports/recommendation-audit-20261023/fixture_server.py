from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit
import importlib.util,json
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('ui_fixture',ROOT/'reports/mobile-redesign/fixture_server.py');base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
class Handler(base.Handler):
 def do_GET(self):
  if urlsplit(self.path).path=='/api/shadow/report':return self.reply(json.loads((Path(__file__).parent/'audit-dashboard.json').read_text()))
  return super().do_GET()
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
