"""Atomic final slip-adapter cleanup; no backend restart or database writes."""
from pathlib import Path
import hashlib,json,os,shutil,subprocess,urllib.request
root=Path('/home/lyonsjx/apps/courtside');plan=json.loads(Path('/tmp/slate-boost-plan.json').read_text());before={**plan['expectedRuntime'],**plan['newHashes']};rel='web/points.js';stage=Path('/tmp/slate-boost-points.js');sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for f,h in before.items():
 if sha(root/f)!=h:raise RuntimeError('Runtime changed: '+f)
pid=subprocess.check_output(['systemctl','--user','show','courtside.service','-p','MainPID','--value'],text=True).strip()
backup=root/'.slate-boost-intelligence-20261024/rollback-final/web';backup.mkdir(parents=True,exist_ok=True);shutil.copy2(root/rel,backup/'points.js')
tmp=(root/rel).with_suffix('.boost-final');shutil.copy2(stage,tmp);os.replace(tmp,root/rel)
if sha(root/rel)!=sha(stage):raise RuntimeError('Static hash mismatch')
if subprocess.check_output(['systemctl','--user','show','courtside.service','-p','MainPID','--value'],text=True).strip()!=pid:raise RuntimeError('Service unexpectedly changed')
print(json.dumps({'status':'deployed','file':rel,'sha256':sha(root/rel),'restart':False,'pid':pid,'reason':'Explicit Advisor and Parlay Lab copies clear any prior capped-promotion association before applying their own terms','databaseWrites':0}))
