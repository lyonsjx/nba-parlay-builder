"""Lightweight read-only production check. No collection/selection POSTs."""
from pathlib import Path
import json,subprocess
OUT=Path(__file__).resolve().parent
code=r'''import json,urllib.request,subprocess,hashlib
from pathlib import Path
from datetime import datetime,timezone
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=45) as r:return json.load(r)
i=get('/api/insights');b=get('/api/bets');s=get('/api/shadow/report')
print(json.dumps({'at':datetime.now(timezone.utc).isoformat(),'service':{k:subprocess.check_output(['systemctl','--user','show','courtside.service','-p',k,'--value'],text=True).strip() for k in ('MainPID','ActiveState','NRestarts')},'operations':i['operations'],'auditVerified':i['auditVerified'],'settlement':{'bets':b['check'],'shadow':s.get('settlementService'),'exact':s.get('exactOptimizer',{}).get('settlement')},'frozenChecks':{f:hashlib.sha256((Path('/home/lyonsjx/apps/courtside')/f).read_bytes()).hexdigest()==h for f,h in frozen.items()}}))
'''
root=OUT.parents[1];code='frozen='+repr(json.loads((root/'deploy/artifacts.json').read_text())['frozenFiles'])+'\n'+code
r=subprocess.run(['ssh','hoxbox','python3 -'],input=code,capture_output=True,text=True,timeout=150)
if r.returncode:raise RuntimeError(r.stderr)
d=json.loads(r.stdout);(OUT/'operations-after.json').write_text(json.dumps(d,indent=2)+'\n')
print(d['service'],'scheduler',d['operations']['status'],'error',d['operations'].get('error'),'frozen',all(d['frozenChecks'].values()))
