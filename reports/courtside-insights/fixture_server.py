"""Isolated full-application UI with captured production evidence, synthetic markets.
No production writes or providers. All mutable state is under TemporaryDirectory.
"""
from pathlib import Path
import importlib.util,sys,json,sqlite3,tempfile
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
spec=importlib.util.spec_from_file_location('automatic_fixture',ROOT/'reports/sgp-optimization-v2/fixture_server.py');a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
from insights_http import attach_insights
from insights import Insights
from datetime import datetime,timezone
folder=tempfile.TemporaryDirectory(prefix='insights-ui-');root=Path(folder.name);(root/'data').mkdir();(root/'docs').mkdir();(root/'web/postgame-data').mkdir(parents=True)
d=json.loads((ROOT/'reports/courtside-insights/deployment-evidence.json').read_text())
with sqlite3.connect(root/'data/forecasts.sqlite3') as db:
 db.execute('CREATE TABLE mh_meta(key TEXT,payload TEXT)');db.execute('INSERT INTO mh_meta VALUES (?,?)',('report',json.dumps(d['health']['report'])))
for name in ['summary.json','index.json','worker-status.json']:(root/'web/postgame-data'/name).write_text(json.dumps(d[name]))
for name in ['courtside-insights-evidence.json','courtside-influence-map.json']:(root/'docs'/name).write_bytes((ROOT/'docs'/name).read_bytes())
for c in json.loads((ROOT/'docs/courtside-influence-map.json').read_text())['components']:
 for name in c['sourceFiles']:
  p=root/name;p.parent.mkdir(parents=True,exist_ok=True)
  if not p.exists():p.symlink_to(ROOT/name)
class Handler(attach_insights(a.Handler,root)):
 def send_json(self,value,status=200):return self.reply(value,status)
 def do_GET(self):
  p=urlsplit(self.path).path
  if p=='/api/model-health':return self.reply(d['health'])
  if p.startswith('/postgame-data/'):
   name=p.split('/')[-1]
   if name in ('summary.json','index.json','worker-status.json'):return self.reply(d[name])
  return super().do_GET()
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
