from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,os,shutil,urllib.request
root=Path('/home/lyonsjx/apps/courtside');release=root/'.postgame-20261024T1900Z';plan=json.loads((release/'plan.json').read_text());expected={**plan['expectedRuntime'],**plan['newHashes']};expected['postgame_diagnostics.py']=json.loads((release/'worker-cache-upgrade.json').read_text())['newSha256'];sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
with urllib.request.urlopen('http://127.0.0.1:8766/api/shadow/research',timeout=15) as r:d=json.load(r)
if d.get('status')!='running' or d.get('error') or d.get('activeJob') or not d.get('leaseOwned'):raise SystemExit('deferred: research not healthy and idle')
if d.get('nextWindow') and (datetime.fromisoformat(d['nextWindow'])-datetime.now(timezone.utc)).total_seconds()<180:raise SystemExit('deferred: collection window reserved')
for rel,want in expected.items():
 if sha(root/rel)!=want:raise SystemExit('Unexpected source difference: '+rel)
p=root/'postgame_runner.py';old=sha(p);shutil.copy2(p,release/'runner-initial.py');tmp=p.with_name(p.name+'.new');shutil.copy2('/tmp/courtside-postgame-runner.py',tmp);os.chmod(tmp,0o644);os.replace(tmp,p)
v={'at':datetime.now(timezone.utc).isoformat(),'oldSha256':old,'newSha256':sha(p),'reason':'Recheck full research health every five seconds within a bounded batch to reduce status-query overhead; initial health, lease, due-work and three-minute collection gate retained','mainServiceRestart':False,'sourceWrites':False};(release/'runner-upgrade.json').write_text(json.dumps(v,indent=2)+'\n');print(json.dumps(v))
