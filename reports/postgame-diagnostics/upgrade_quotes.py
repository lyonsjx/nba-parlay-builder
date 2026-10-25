from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,os,shutil,urllib.request
root=Path('/home/lyonsjx/apps/courtside');release=root/'.postgame-20261024T1900Z';plan=json.loads((release/'plan.json').read_text());expected={**plan['expectedRuntime'],**plan['newHashes']};expected['postgame_diagnostics.py']=json.loads((release/'worker-cache-upgrade.json').read_text())['newSha256'];expected['postgame_runner.py']=json.loads((release/'runner-upgrade.json').read_text())['newSha256'];sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
with urllib.request.urlopen('http://127.0.0.1:8766/api/shadow/research',timeout=15) as r:d=json.load(r)
if d.get('status')!='running' or d.get('error') or d.get('activeJob') or not d.get('leaseOwned'):raise SystemExit('deferred: research not healthy and idle')
if d.get('nextWindow') and (datetime.fromisoformat(d['nextWindow'])-datetime.now(timezone.utc)).total_seconds()<180:raise SystemExit('deferred: collection window reserved')
for rel,want in expected.items():
 if sha(root/rel)!=want:raise SystemExit('Unexpected source difference: '+rel)
files={}
for rel,staged in [('postgame_diagnostics.py','/tmp/courtside-postgame-engine-quotes.py'),('web/postgame-diagnostics.js','/tmp/courtside-postgame-ui-quotes.js')]:
 p=root/rel;old=sha(p);dest=release/'before-quote-upgrade'/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest);tmp=p.with_name(p.name+'.new');shutil.copy2(staged,tmp);os.chmod(tmp,0o644);os.replace(tmp,p);files[rel]={'before':old,'after':sha(p)}
v={'at':datetime.now(timezone.utc).isoformat(),'files':files,'reason':'Associate legacy exact-contract quote journal entries with timestamp and entry settings, watch new quote events and enrich near-miss exports; no financial settlement, model or optimization changes','mainServiceRestart':False,'sourceWrites':False};(release/'quote-upgrade.json').write_text(json.dumps(v,indent=2)+'\n');print(json.dumps(v))
