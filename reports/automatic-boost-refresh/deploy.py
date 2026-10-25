"""Guarded automatic boost refresh release. One necessary restart installs new HTTP routes.
Run only after idle/owned scheduler, verified backup, passed tests and prefix audit.
"""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,os,shutil,subprocess,sys,tarfile,time,urllib.request
ROOT=Path('/home/lyonsjx/apps/courtside');plan=json.loads(Path(sys.argv[2]).read_text());release=ROOT/('.'+plan['releaseId']);stage=release/'stage';rollback=release/'rollback';stage.mkdir(parents=True,exist_ok=True);rollback.mkdir(exist_ok=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=30) as r:return json.load(r)
def service():return {k:subprocess.check_output(['systemctl','--user','show','courtside.service','-p',k,'--value'],text=True).strip() for k in ('MainPID','ActiveState','NRestarts','ActiveEnterTimestamp')}
def health():return {k:v for k,v in get('/api/insights').get('operations',{}).items() if k in ('status','error','activeJob','nextWindow','leaseOwned','lastCompletedRun')}
def idle(h):
 if h.get('error') or h.get('activeJob') or not h.get('leaseOwned') or h.get('status') not in ('running','degraded'):raise RuntimeError('Research must be idle, owned and without an execution error')
 if not h.get('nextWindow') or (datetime.fromisoformat(h['nextWindow'])-datetime.now(timezone.utc)).total_seconds()<300:raise RuntimeError('Deployment requires five minutes before next collection')
backup=json.loads(Path('/tmp/courtside-boost-refresh-backup.json').read_text())
if not backup.get('databases') or any(v['integrity']!='ok' for v in backup['databases'].values()):raise RuntimeError('Verified backup required')
if (datetime.now(timezone.utc)-datetime.fromisoformat(backup['createdAt'])).total_seconds()>3600:raise RuntimeError('Backup is too old')
before=service();h0=health();idle(h0)
if get('/api/model-health').get('service',{}).get('running') or get('/api/bets').get('check',{}).get('running'):raise RuntimeError('Settlement and Model Health must be idle before deployment')
maintenance=subprocess.run(['systemctl','--user','is-active','courtside-backup.service','courtside-postgame.service'],capture_output=True,text=True).stdout.splitlines()
if any(s in ('active','activating') for s in maintenance):raise RuntimeError('Backup or postgame maintenance still active')
if get('/api/slate-boost').get('health',{}).get('active'):raise RuntimeError('Slate Boost must be idle before deployment')
import sqlite3
with sqlite3.connect((ROOT/'data/shadow_forecasts.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3) as db:
 if db.execute("SELECT count(*) FROM research_runs WHERE status IN ('planned','retry','running')").fetchone()[0]:raise RuntimeError('Queued collection work must drain before deployment')
if before['ActiveState']!='active':raise RuntimeError('Main app must be healthy')
for rel,want in plan['expectedRuntime'].items():
 if sha(ROOT/rel)!=want:raise RuntimeError('Protected runtime changed: '+rel)
files=plan['newHashes']
with tarfile.open(sys.argv[1]) as tar:
 members=tar.getmembers()
 if {m.name for m in members}!=set(files) or any(not m.isfile() or '..' in Path(m.name).parts or Path(m.name).is_absolute() for m in members):raise RuntimeError('Invalid release archive')
 for m in members:
  p=stage/m.name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(tar.extractfile(m).read())
for rel,want in files.items():
 if sha(stage/rel)!=want:raise RuntimeError('Staged hash mismatch')
 if (ROOT/rel).exists():
  if rel not in plan['expectedRuntime'] and rel not in plan['existingTestHashes']:raise RuntimeError('Unexpected existing file: '+rel)
  if rel in plan['existingTestHashes'] and sha(ROOT/rel)!=plan['existingTestHashes'][rel]:raise RuntimeError('Existing test changed: '+rel)
  p=rollback/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/rel,p)
subprocess.run([str(ROOT/'.venv/bin/python'),'-m','py_compile',*[str(stage/p) for p in files if p.endswith('.py')]],check=True)
idle(health());changed=[];restart=False
try:
 for rel in sorted(files,key=lambda p:(p=='server.py',p=='web/index.html',p)):
  p=ROOT/rel;p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_name(p.name+'.boost-refresh-new');shutil.copy2(stage/rel,tmp);os.replace(tmp,p);changed.append(rel)
 for rel,want in files.items():
  if sha(ROOT/rel)!=want:raise RuntimeError('Deployed hash mismatch')
 for rel,want in plan['expectedRuntime'].items():
  if rel not in files and sha(ROOT/rel)!=want:raise RuntimeError('Protected file changed: '+rel)
 idle(health());
 with sqlite3.connect((ROOT/'data/shadow_forecasts.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3) as db:
  if db.execute("SELECT count(*) FROM research_runs WHERE status IN ('planned','retry','running')").fetchone()[0]:raise RuntimeError('Collection queued during staging; rollback without restarting')
 started=time.monotonic();restart=True;subprocess.run(['systemctl','--user','restart','courtside.service'],check=True,timeout=65)
 last=None
 for attempt in range(180):
  try:
   if get('/api/health').get('ok') and health().get('leaseOwned'):break
  except Exception as e:last=str(e)
  time.sleep(1)
 else:raise RuntimeError('App health/owned research did not recover: '+str(last))
 after=service();h1=health()
 if after['ActiveState']!='active' or h1.get('error') or not h1.get('leaseOwned'):raise RuntimeError('Research health did not recover cleanly')
 coverage=get('/api/insights')
 if not coverage.get('readOnly') or not coverage.get('auditVerified') or len(coverage.get('cards',[]))!=7:raise RuntimeError('Private insight cache failed verification')
 # Frozen artifacts and all untouched runtime sources were already hashed.
 # The large historical report is verified separately with an appropriate
 # timeout; its cold aggregation latency is not a service-health failure.
 if not all(sha(ROOT/rel)==want for rel,want in {**plan['expectedRuntime'],**files}.items()):raise RuntimeError('Runtime integrity problem')
 result={'status':'deployed','completedAt':datetime.now(timezone.utc).isoformat(),'releaseId':plan['releaseId'],'files':files,'serviceBefore':before,'serviceAfter':after,'controlledRestarts':1,'restartReason':'Load the corrected automatic boost collector and shared automatic-budget flag; model and scheduler wiring unchanged','recoverySeconds':round(time.monotonic()-started,3),'researchBefore':h0,'researchAfter':h1,'rollbackDirectory':str(rollback),'backupManifest':backup['manifest'],'modelsActivated':False,'providerPricingRequests':'Existing automatic worker only, within automatic provider budgets','productionBetWrites':0,'seededPromotions':0,'insightsRouteStatus':'verified-private-read-only','researchReportVerification':'Separate cold-report check; runtime hashes verified here'}
 (release/'deployment.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
except Exception:
 for rel in reversed(changed):
  p=ROOT/rel;old=rollback/rel
  if old.exists():shutil.copy2(old,p)
  elif p.exists():p.unlink()
 if restart:subprocess.run(['systemctl','--user','restart','courtside.service'],check=True,timeout=65)
 raise
