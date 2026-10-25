"""Synthetic market/UI replay. No upstream calls, real runtime paths or schedulers."""
from pathlib import Path
import importlib.util,sys,json,copy
from datetime import datetime,timedelta,timezone
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
spec=importlib.util.spec_from_file_location('prior_ui',ROOT/'reports/sgp-optimization-v2/fixture_server.py');a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
from pregame_intelligence import PregameService
from test_pregame_intelligence import fixture
NOW=a.m.NOW
# Reuse synthetic fixture markets; add only independent pregame metadata.
seen={}
for key,boards in a.priors['fanduel'].items():
 for b in boards:
  for r in b['rows']:
   idx=list(seen).index(r['playerId']) if r['playerId'] in seen else len(seen)
   status=['Out','Questionable','Probable','Available','Unknown'][idx%5]
   seen[r['playerId']]={**r,'pregame':{'version':'pregame-availability-role-v1','snapshotId':'synthetic-availability','assessedAt':NOW.isoformat(),'retrievedAt':NOW.isoformat(),'identityVerified':True,'probabilitiesAdjusted':False,'availability':{'status':status,'current':status!='Unknown','conflict':False,'confirmedUnavailable':status=='Out','blockedUntil':(NOW+timedelta(minutes=20)).isoformat() if status=='Out' else None,'warnings':[] if status=='Available' else [status+' participation designation'],'evidence':[{'source':'NBA official injury report (synthetic fixture)','status':status,'reportedAt':NOW.isoformat(),'retrievedAt':NOW.isoformat()}]},'role':{'sample':10,'last5Mean':28,'last10Mean':30,'last10SD':8,'p10':15,'p90':38,'teamRestDays':0,'warnings':['Recent minutes vary substantially','Team is on a back-to-back']},'lineup':{'status':'Projected starter','confirmed':False,'warnings':['Starting lineup is projected']}}}
class Handler(a.Handler):
 def do_GET(self):
  if urlsplit(self.path).path=='/api/pregame':return self.reply({'snapshotId':'synthetic-availability','retrievedAt':NOW.isoformat(),'players':list(seen.values())})
  return super().do_GET()
 def reply(self,value,status=200):
  if isinstance(value,dict) and value.get('rows'):
   value={**value,'rows':[{**r,**({'pregame':seen[r['playerId']]['pregame']} if r.get('playerId') in seen else {})} for r in value['rows']]}
  return super().reply(value,status)
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
