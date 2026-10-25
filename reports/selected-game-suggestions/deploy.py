"""Atomic static-only release. No restart, provider request or database writes."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,os,shutil,subprocess,tarfile,urllib.request
ROOT=Path('/home/lyonsjx/apps/courtside');plan=json.loads(Path('/tmp/selected-suggestions-plan.json').read_text());release=ROOT/('.'+plan['releaseId']);stage=release/'stage';rollback=release/'rollback';stage.mkdir(parents=True,exist_ok=True);rollback.mkdir(exist_ok=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def service():return {k:subprocess.check_output(['systemctl','--user','show','courtside.service','-p',k,'--value'],text=True).strip() for k in ('MainPID','ActiveState','NRestarts')}
def read(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=30) as r:return r.status,r.headers.get('Cache-Control'),r.read()
def health():
 s=json.loads(read('/api/shadow/research')[2]);return {k:s.get(k) for k in ('status','error','activeJob','nextWindow','leaseOwned')}
before=service();h0=health()
if before['ActiveState']!='active' or not h0['leaseOwned']:raise RuntimeError('Active app and research lease required')
for f,w in plan['expectedRuntime'].items():
 if sha(ROOT/f)!=w:raise RuntimeError('Protected runtime changed: '+f)
with tarfile.open('/tmp/selected-suggestions-source.tar.gz') as tar:
 if {m.name for m in tar.getmembers()}!=set(plan['newHashes']) or any(not m.isfile() or not m.name.startswith('web/') or '..' in Path(m.name).parts for m in tar.getmembers()):raise RuntimeError('Invalid static archive')
 for m in tar.getmembers():
  p=stage/m.name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(tar.extractfile(m).read())
for f,w in plan['newHashes'].items():
 if sha(stage/f)!=w:raise RuntimeError('Staged hash mismatch')
 if (ROOT/f).exists():
  if f not in plan['expectedRuntime']:raise RuntimeError('Unexpected existing file')
  p=rollback/f;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/f,p)
changed=[]
try:
 for f in sorted(plan['newHashes'],key=lambda f:f in plan['expectedRuntime']):
  p=ROOT/f;tmp=p.with_name(p.name+'.suggestions-new');shutil.copy2(stage/f,tmp);os.replace(tmp,p);changed.append(f)
 want={**plan['expectedRuntime'],**plan['newHashes']}
 if not all(sha(ROOT/f)==w for f,w in want.items()):raise RuntimeError('Runtime hash mismatch')
 status,cache,body=read('/points.js')
 if status!=200 or b'suggestion-context.mjs?v=' not in body:raise RuntimeError('Versioned suggestion module not served')
 status2,cache2,body2=read('/suggestion-context.mjs')
 if status2!=200 or b'b.game?.id===state.game' not in body2:raise RuntimeError('Scope helper not served')
 after=service();h1=health()
 if before!=after or not h1['leaseOwned']:raise RuntimeError('Service or research lease changed')
 result={'status':'deployed','completedAt':datetime.now(timezone.utc).isoformat(),'files':plan['newHashes'],'allRuntimeHashesMatch':True,'filesVerified':len(want),'serviceBefore':before,'serviceAfter':after,'serviceRestarts':0,'researchBefore':h0,'researchAfter':h1,'rollback':str(rollback),'cacheControl':{'points.js':cache,'suggestion-context.mjs':cache2},'databaseWrites':0,'providerPricingRequests':0}
 (release/'deployment.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
except Exception:
 for f in reversed(changed):
  if (rollback/f).exists():shutil.copy2(rollback/f,ROOT/f)
  else:(ROOT/f).unlink()
 raise
