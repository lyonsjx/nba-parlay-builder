"""Guarded code-only deployment on hoxbox. No database writes or provider calls."""
from pathlib import Path
import hashlib,json,os,shutil,subprocess,sys,tarfile,time,urllib.request,py_compile
from datetime import datetime,timezone
root=Path('/home/lyonsjx/apps/courtside');archive=Path(sys.argv[1]);plan=json.loads(Path(sys.argv[2]).read_text());release=root/('.'+plan['releaseId']);release.mkdir(exist_ok=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for rel,want in plan['expectedRuntime'].items():
 if sha(root/rel)!=want:raise SystemExit('Preexisting runtime changed: '+rel)
new=plan['newHashes'];stage=release/'stage';backup=release/'rollback';stage.mkdir(exist_ok=True);backup.mkdir(exist_ok=True)
with tarfile.open(archive) as tar:
 members=tar.getmembers()
 if {m.name for m in members}!=set(new) or any(not m.isfile() or m.name.startswith('/') or '..' in Path(m.name).parts for m in members):raise SystemExit('Invalid code archive')
 for m in members:
  target=stage/m.name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(tar.extractfile(m).read())
for rel,want in new.items():
 if sha(stage/rel)!=want:raise SystemExit('Staged hash mismatch: '+rel)
 if (root/rel).exists():
  if rel not in plan['expectedRuntime']:raise SystemExit('Unexpected new-file collision: '+rel)
  dst=backup/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/rel,dst)
for rel in new:
 if rel.endswith('.py'):py_compile.compile(str(stage/rel),doraise=True)
 for_node=rel.endswith(('.js','.mjs'))
 if for_node:subprocess.run([plan['nodePath'],'--check',str(stage/rel)],check=True,capture_output=True)
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=40) as response:return response.status,response.read()
def state():
 try:
  _,body=get('/api/shadow/research');d=json.loads(body)
  return {k:d.get(k) for k in ('status','error','activeJob','nextWindow','leaseOwned')}
 except Exception:return {'status':'unavailable'}
before_state=state()
if before_state.get('activeJob'):raise SystemExit('Research job active; deploy later')
(release/'plan.json').write_text(json.dumps(plan,indent=2)+'\n');changed=[]
try:
 for rel in new:
  dest=root/rel;dest.parent.mkdir(parents=True,exist_ok=True);temp=dest.with_name(dest.name+'.pricing-new');shutil.copy2(stage/rel,temp);os.replace(temp,dest);changed.append(rel)
 subprocess.run(['systemctl','--user','restart','courtside.service'],check=True)
 for attempt in range(20):
  try:
   status,body=get('/sgp-pricing.html')
   if status==200 and b'pricing' in body.lower():break
  except Exception:pass
  time.sleep(.5)
 else:raise RuntimeError('New dashboard did not become available')
 smokes={}
 for path in ('/sgp-pricing.html','/web/sgp-pricing-intelligence.mjs','/api/parlay/pricing-intelligence','/api/model-health','/api/shadow/research'):
  # Static web assets are rooted at /, not /web/.
  target=path.replace('/web/','/');status,body=get(target);smokes[target]={'status':status,'bytes':len(body)}
  if target=='/api/parlay/pricing-intelligence':
   d=json.loads(body);smokes[target].update(qualifiedComparisons=d['coverage']['qualifiedPricingComparisons'],trained=d['model']['trained'],safeguards=d['safeguards'])
   if d['model']['trained'] or d['safeguards']['optimizerPayoutMathChanged']:raise RuntimeError('Unexpected pricing safeguards')
 if subprocess.check_output(['systemctl','--user','is-active','courtside.service'],text=True).strip()!='active':raise RuntimeError('Service inactive')
 for rel,want in new.items():
  if sha(root/rel)!=want:raise RuntimeError('Deployed hash mismatch: '+rel)
 for rel,want in plan['expectedRuntime'].items():
  if rel not in new and sha(root/rel)!=want:raise RuntimeError('Protected runtime changed: '+rel)
 result={'completedAt':datetime.now(timezone.utc).isoformat(),'status':'deployed','releaseId':plan['releaseId'],'files':new,'rollbackDirectory':str(backup),'service':'active','serviceRestarts':1,'smoke':smokes,'researchBefore':before_state,'researchAfter':state(),'productionTestPosts':0,'providerPricingRequests':0,'newModelsActivated':False}
 (release/'deployment.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
except Exception:
 failed=release/'failed';failed.mkdir(exist_ok=True)
 for rel in reversed(changed):
  dest=root/rel;old=backup/rel
  if old.exists():shutil.copy2(old,dest)
  elif dest.exists():
   dst=failed/rel;dst.parent.mkdir(parents=True,exist_ok=True);os.replace(dest,dst)
 subprocess.run(['systemctl','--user','restart','courtside.service'],check=True)
 raise
