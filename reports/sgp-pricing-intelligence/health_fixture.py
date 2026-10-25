from pathlib import Path
import sys,tempfile,copy,json
from datetime import timedelta
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from model_health import ModelHealth
from model_registry import connection
from forecast_log import ForecastStore
from shadow_forecasts import ShadowStore
from shadow_pilot import ProspectiveModels
from test_shadow_pilot import fixture,data,NOW
from test_forecast_log import selection
from test_shadow import final
from shadow_settlement import settle
from http.server import ThreadingHTTPServer
import server
folder=tempfile.TemporaryDirectory();p=Path(folder.name);h=ModelHealth(p/'f.db',p/'s.db',p/'c.db',p/'b.db',clock=lambda:NOW+timedelta(days=1));source=ForecastStore(h.store.path)
legs=[]
for i in range(24):
 for target,prob in [(2,95),(4,82),(6,68)]:
  r=selection(playerId=str(100+i),threshold=target,metric=['PTS','REB','AST','FG3M'][i%4]);r['recommendation'].update(estimatedHit=prob,evidence='Limited',priorWeight=95);source.record([r],NOW);legs.append(r)
h.store.ingest();boxes=final(legs,miss='100',dnp='101');h.store.grade(lambda g:boxes.get(g),NOW+timedelta(days=1))
s=ShadowStore(h.shadow_path);models=ProspectiveModels()
for kind,n,offset in [('original',6,0),('expanded',7,10),('outside',6,20)]:
 ls,ctx=fixture(kind,n,offset);s.archive(data(s,ls,ctx),models.original,NOW,pilot=models);record=next(r for r in s.records() if {l['playerId'] for l in r['legs']}=={l['playerId'] for l in ls});s.save_settlement(record['id'],settle(ls,final(ls),NOW+timedelta(days=1)),NOW+timedelta(days=1))
r=h.evaluate(NOW+timedelta(days=1));r['syntheticFixture']=True;h.store.put('report',r);h.store.put('backlog',False);h.store.put('lastSuccess',NOW.isoformat());server.MODEL_HEALTH=h
Path('reports/sgp-pricing-intelligence/regression-artifacts/fixture-report.json').write_text(json.dumps(h.cached(),indent=2))
http=ThreadingHTTPServer(('127.0.0.1',8767),server.Handler);print('Synthetic cached monitoring fixture at 8767',flush=True);http.serve_forever()
