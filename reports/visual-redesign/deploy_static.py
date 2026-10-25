"""Run on hoxbox: guarded static-only release, no restart or database writes."""
from pathlib import Path
import hashlib,json,os,shutil,subprocess,sys,tarfile,urllib.request,urllib.error
from datetime import datetime,timezone
ROOT=Path('/home/lyonsjx/apps/courtside');plan=json.loads(Path(sys.argv[2]).read_text());release=ROOT/('.'+plan['releaseId']);stage=release/'stage';backup=release/'rollback';stage.mkdir(parents=True,exist_ok=True);backup.mkdir(exist_ok=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def service():return {k:subprocess.check_output(['systemctl','--user','show','courtside.service','-p',k,'--value'],text=True).strip() for k in ('MainPID','ActiveState','NRestarts','ActiveEnterTimestamp')}
def get(path,headers=None):
 with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8766'+path,headers=headers or {}),timeout=40) as r:return r.status,r.headers,r.read()
def research():return json.loads(get('/api/shadow/research')[2])
def brief(d):return {k:d.get(k) for k in ('status','error','activeJob','nextWindow','leaseOwned')}
before=service();research_before=research()
if before['ActiveState']!='active' or not research_before.get('leaseOwned'):raise SystemExit('Active service and owned research lease required')
for rel,want in plan['expectedRuntime'].items():
 if sha(ROOT/rel)!=want:raise SystemExit('Preexisting runtime changed: '+rel)
files=plan['newHashes']
if any(not rel.startswith('web/') or '..' in Path(rel).parts for rel in files):raise SystemExit('Only static web files allowed')
with tarfile.open(sys.argv[1]) as tar:
 members=tar.getmembers()
 if {m.name for m in members}!=set(files) or any(not m.isfile() for m in members):raise SystemExit('Archive differs from plan')
 for m in members:
  p=stage/m.name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(tar.extractfile(m).read())
for rel,want in files.items():
 if sha(stage/rel)!=want:raise SystemExit('Staged file mismatch: '+rel)
 if (ROOT/rel).exists():
  if rel not in plan['expectedRuntime']:raise SystemExit('Unexpected new-file collision: '+rel)
  p=backup/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/rel,p)
(release/'plan.json').write_text(json.dumps(plan,indent=2)+'\n');changed=[]
# New helpers/media first, existing modules next, entry HTML last.
order=sorted(files,key=lambda r:(2 if r.endswith('.html') else 1 if r in plan['expectedRuntime'] else 0,r))
try:
 for rel in order:
  p=ROOT/rel;p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_name(p.name+'.visual-new');shutil.copy2(stage/rel,tmp);os.replace(tmp,p);changed.append(rel)
 for rel,want in files.items():
  if sha(ROOT/rel)!=want:raise RuntimeError('Deployed hash mismatch: '+rel)
 for rel,want in plan['expectedRuntime'].items():
  if rel not in files and sha(ROOT/rel)!=want:raise RuntimeError('Protected runtime changed: '+rel)
 smoke={}
 for p in ('/','/sports-identity.mjs','/visual-assets.mjs','/sports-identity.css','/media-credits.html','/shadow-validation.html','/model-health.html'):
  status,headers,body=get(p);smoke[p]={'status':status,'bytes':len(body),'cacheControl':headers.get('Cache-Control')}
  if p=='/' and b'sports-identity.css?v=' not in body:raise RuntimeError('Versioned identity CSS missing')
  if p=='/sports-identity.mjs' and b'team-catalog.mjs?v=' not in body:raise RuntimeError('Versioned identity import missing')
 status,headers,body=get(plan['cacheProbe']);conditional=None
 try:conditional=get(plan['cacheProbe'],{'If-Modified-Since':headers['Last-Modified']})[0]
 except urllib.error.HTTPError as e:conditional=e.code
 if conditional!=304:raise RuntimeError('Image conditional cache failed')
 after=service();research_after=research()
 if before['MainPID']!=after['MainPID'] or before['ActiveEnterTimestamp']!=after['ActiveEnterTimestamp'] or after['ActiveState']!='active':raise RuntimeError('Backend changed or stopped')
 if not research_after.get('leaseOwned'):raise RuntimeError('Research lease is not owned')
 result={'status':'deployed','completedAt':datetime.now(timezone.utc).isoformat(),'releaseId':plan['releaseId'],'files':files,'newFiles':[r for r in files if r not in plan['expectedRuntime']],'rollbackDirectory':str(backup),'serviceBefore':before,'serviceAfter':after,'serviceRestarts':0,'researchBefore':brief(research_before),'researchAfter':brief(research_after),'smoke':smoke,'cache':{'status':status,'conditionalStatus':conditional,'bytes':len(body)},'productionTestPosts':0,'providerPricingRequests':0,'backendFilesChanged':[],'modelsActivated':False}
 (release/'deployment.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
except Exception:
 for rel in reversed(changed):
  p=ROOT/rel;old=backup/rel
  if old.exists():shutil.copy2(old,p)
  elif p.exists():p.unlink()
 raise
