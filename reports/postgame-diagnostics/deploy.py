"""Additive idle-window deployment. Does not restart or alter the app service."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,os,shutil,sqlite3,subprocess,sys,tarfile,urllib.request
ROOT=Path('/home/lyonsjx/apps/courtside');plan=json.loads(Path(sys.argv[2]).read_text());release=ROOT/('.'+plan['releaseId']);stage=release/'stage';backup=release/'rollback';stage.mkdir(parents=True,exist_ok=True);backup.mkdir(exist_ok=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=15) as r:return r.status,r.read()
def service():return {k:subprocess.check_output(['systemctl','--user','show','courtside.service','-p',k,'--value'],text=True).strip() for k in ('MainPID','ActiveState','NRestarts','ActiveEnterTimestamp')}
def gate():
 d=json.loads(get('/api/shadow/research')[1]);brief={k:d.get(k) for k in ('status','error','activeJob','nextWindow','leaseOwned')};now=datetime.now(timezone.utc)
 if d.get('status')!='running' or d.get('error') or d.get('activeJob') or not d.get('leaseOwned'):raise RuntimeError('Research scheduler is not healthy and idle')
 if d.get('nextWindow') and (datetime.fromisoformat(d['nextWindow'])-now).total_seconds()<180:raise RuntimeError('Reserved collection window')
 with sqlite3.connect((ROOT/'data/shadow_forecasts.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
  for request,retry in db.execute("SELECT request,next_retry FROM research_runs WHERE status IN ('planned','retry')"):
   due=retry or json.loads(request).get('dueAt')
   if not due or datetime.fromisoformat(due.replace('Z','+00:00'))<=now:raise RuntimeError('Due research collection queued')
 return brief
before=service();research_before=gate()
if before['ActiveState']!='active':raise SystemExit('Healthy service required')
for rel,want in plan['expectedRuntime'].items():
 if sha(ROOT/rel)!=want:raise SystemExit('Protected runtime differs: '+rel)
allowed={'postgame_diagnostics.py','postgame_runner.py','web/postgame-diagnostics.html','web/postgame-diagnostics.css','web/postgame-diagnostics.js','web/index.html','web/shadow-validation.html','web/model-health.html','README.md','ops/courtside-postgame.service','ops/courtside-postgame.timer'}
files=plan['newHashes']
if set(files)!=allowed:raise SystemExit('Unexpected deployment scope')
units=Path.home()/'.config/systemd/user'
for name in ('courtside-postgame.service','courtside-postgame.timer'):
 if (units/name).exists():raise SystemExit('New unit collision: '+name)
with tarfile.open(sys.argv[1]) as tar:
 members=tar.getmembers()
 if {m.name for m in members}!=set(files) or any(not m.isfile() for m in members):raise SystemExit('Archive differs from plan')
 for m in members:
  p=stage/m.name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(tar.extractfile(m).read())
for rel,want in files.items():
 if sha(stage/rel)!=want:raise SystemExit('Stage SHA mismatch: '+rel)
 if (ROOT/rel).exists():
  if rel not in plan['expectedRuntime']:raise SystemExit('Unexpected file collision: '+rel)
  p=backup/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/rel,p)
(release/'plan.json').write_text(json.dumps(plan,indent=2)+'\n');gate();changed=[];installed=[]
try:
 for rel in sorted(files,key=lambda r:(r.endswith('.html'),r)):
  p=ROOT/rel;p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_name(p.name+'.postgame-new');shutil.copy2(stage/rel,tmp);os.chmod(tmp,0o644);os.replace(tmp,p);changed.append(rel)
 for rel,want in files.items():
  if sha(ROOT/rel)!=want:raise RuntimeError('Release SHA mismatch: '+rel)
 for rel,want in plan['expectedRuntime'].items():
  if rel not in files and sha(ROOT/rel)!=want:raise RuntimeError('Protected runtime changed: '+rel)
 subprocess.run(['python3','-m','py_compile',str(ROOT/'postgame_diagnostics.py'),str(ROOT/'postgame_runner.py')],check=True)
 for name in ('courtside-postgame.service','courtside-postgame.timer'):
  shutil.copy2(ROOT/'ops'/name,units/name);installed.append(units/name)
 subprocess.run(['systemd-analyze','--user','verify',str(units/'courtside-postgame.service'),str(units/'courtside-postgame.timer')],check=True)
 subprocess.run(['systemctl','--user','daemon-reload'],check=True)
 gate();subprocess.run(['systemctl','--user','enable','--now','courtside-postgame.timer'],check=True)
 subprocess.run(['systemctl','--user','start','courtside-postgame.service'],check=True)
 smoke={}
 for p in ('/','/postgame-diagnostics.html','/postgame-diagnostics.css','/postgame-diagnostics.js','/model-health.html','/shadow-validation.html','/postgame-data/worker-status.json'):
  status,body=get(p);smoke[p]={'status':status,'bytes':len(body)}
 after=service();research_after=gate()
 if before!=after:raise RuntimeError('Main service state changed')
 result={'status':'deployed','completedAt':datetime.now(timezone.utc).isoformat(),'releaseId':plan['releaseId'],'files':files,'newFiles':[r for r in files if r not in plan['expectedRuntime']],'rollbackDirectory':str(backup),'serviceBefore':before,'serviceAfter':after,'mainServiceRestarts':0,'researchBefore':research_before,'researchAfter':research_after,'smoke':smoke,'sourceDatabaseWrites':False,'modelsActivated':False,'providerRequests':0,'testWagers':0,'newTimer':'courtside-postgame.timer'}
 (release/'deployment.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
except Exception:
 subprocess.run(['systemctl','--user','disable','--now','courtside-postgame.timer'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);subprocess.run(['systemctl','--user','stop','courtside-postgame.service'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 for unit in installed:unit.unlink(missing_ok=True)
 subprocess.run(['systemctl','--user','daemon-reload'])
 for rel in reversed(changed):
  p=ROOT/rel;old=backup/rel
  if old.exists():shutil.copy2(old,p)
  else:p.unlink(missing_ok=True)
 raise
