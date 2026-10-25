"""Guarded lean archival-read/provenance update; no app service restart."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,os,shutil,urllib.request
root=Path('/home/lyonsjx/apps/courtside');release=root/'.postgame-20261024T1900Z';plan=json.loads((release/'plan.json').read_text());target=root/'postgame_diagnostics.py';new=Path('/tmp/courtside-postgame-engine.py');sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
with urllib.request.urlopen('http://127.0.0.1:8766/api/shadow/research',timeout=15) as r:d=json.load(r)
if d.get('status')!='running' or d.get('error') or d.get('activeJob') or not d.get('leaseOwned'):raise SystemExit('deferred: research scheduler not healthy and idle')
if d.get('nextWindow') and (datetime.fromisoformat(d['nextWindow'])-datetime.now(timezone.utc)).total_seconds()<180:raise SystemExit('deferred: collection window reserved')
plan['newHashes']['postgame_diagnostics.py']=json.loads((release/'worker-upgrade.json').read_text())['newSha256']
if sha(target)!=plan['newHashes']['postgame_diagnostics.py']:raise SystemExit('Worker differs from original release')
for rel,want in {**plan['expectedRuntime'],**plan['newHashes']}.items():
 if sha(root/rel)!=want:raise SystemExit('Unexpected protected source difference: '+rel)
old=release/'engine-before-inventory-cache.py';shutil.copy2(target,old);tmp=target.with_name(target.name+'.new');shutil.copy2(new,tmp);os.chmod(tmp,0o644);os.replace(tmp,target)
result={'at':datetime.now(timezone.utc).isoformat(),'oldSha256':sha(old),'newSha256':sha(target),'reason':'Persistent derived cache for verified immutable snapshots, invalidated by appended rows or implementation SHA; no probability or settlement calculations changed','mainServiceRestart':False,'sourceWrites':False}
(release/'worker-cache-upgrade.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
