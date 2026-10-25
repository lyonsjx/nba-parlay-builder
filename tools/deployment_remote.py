"""Staged in-place deployment, adapted from the existing guarded release helper.
Never restores databases, edits units, installs dependencies, or starts a scheduler.
"""
from pathlib import Path,PurePosixPath
from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor
import copy,fcntl,hashlib,json,os,re,shutil,sqlite3,subprocess,sys,tarfile,time,urllib.request
PRODUCTION=Path('/home/lyonsjx/apps/courtside')
DENIED={'data','.cache','.venv','.git','.openai','node_modules','private','secrets','logs','backups','__pycache__'}
def now():return datetime.now(timezone.utc).isoformat()
def backend_hash(files):return hashlib.sha256(json.dumps({f:h for f,h in files.items() if '/' not in f and f.endswith('.py')},sort_keys=True,separators=(',',':')).encode()).hexdigest()
def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write_json(path,value):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+'.new');tmp.write_text(json.dumps(value,indent=2)+'\n');os.replace(tmp,path)
def safe_path(root,name,write=False,frozen=None):
 p=PurePosixPath(name)
 if not isinstance(name,str) or not name or str(p)!=name or p.is_absolute() or any(x in ('','..','.') or x in DENIED for x in p.parts):raise ValueError('Excluded or invalid deployment path: '+str(name))
 if any(x.startswith('.env') or x.endswith('.env') or re.search(r'(?i)(secret|credential)',x) for x in p.parts) or re.search(r'(?i)(\.sqlite[^/]*|\.db|-wal|-shm|\.log)$',name):raise ValueError('Runtime/private path excluded: '+name)
 dest=Path(root)/name
 for part in [dest,*dest.parents]:
  if part==Path(root).parent:break
  if part.is_symlink():raise ValueError('Symlink destination excluded: '+name)
 if write:
  if name=='docs/model-health-models.json' or name in (frozen or {}) or p.parts[0]=='models' or p.parts[0]=='ops':raise ValueError('Frozen model or operational source requires a separate explicit workflow: '+name)
  if p.parts[0]=='reports' and not (len(p.parts)==3 and p.parts[1]=='deployment-sync' and p.suffix in ('.md','.json')):raise ValueError('Research archives are excluded: '+name)
  if p.parts[0]=='web' and (len(p.parts)>1 and (p.parts[1].endswith('-data') or p.parts[1] in ('logs','backups'))):raise ValueError('Generated web data excluded: '+name)
  if name=='deploy/release.json' or p.parts[0].startswith('.'):raise ValueError('Generated deployment metadata excluded: '+name)
  if p.suffix not in ('.py','.mjs','.js','.html','.css','.svg','.png','.jpg','.jpeg','.webp','.md','.json','.txt','.command') or name.startswith('requirements'):raise ValueError('Unsupported source or dependency upgrade: '+name)
 return dest

def get(path,base='http://127.0.0.1:8766',timeout=20):
 with urllib.request.urlopen(base+path,timeout=timeout) as r:return json.load(r)
def service():return {k:subprocess.check_output(['systemctl','--user','show','courtside.service','-p',k,'--value'],text=True).strip() for k in ('MainPID','ActiveState','NRestarts')}
def restart():subprocess.run(['systemctl','--user','restart','courtside.service'],check=True,timeout=100)
def pending(root):
 with sqlite3.connect((root/'data/shadow_forecasts.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3) as db:return db.execute("SELECT count(*) FROM research_runs WHERE status IN ('planned','retry','running')").fetchone()[0]
def guard(root,needs_restart=False,base='http://127.0.0.1:8766'):
 if root!=PRODUCTION:raise ValueError('Live guard is production-only; use an isolated injected test guard')
 s=service();ops=get('/api/insights',base).get('operations',{})
 if s['ActiveState']!='active' or not ops.get('leaseOwned') or ops.get('error'):raise RuntimeError('Production service/scheduler is unhealthy')
 if needs_restart:
  if ops.get('activeJob') or pending(root):raise RuntimeError('Active or queued collection must drain; deployment deferred')
  if ops.get('nextWindow'):
   ahead=(datetime.fromisoformat(ops['nextWindow'])-datetime.now(timezone.utc)).total_seconds()
   if ahead<300:raise RuntimeError('Less than five minutes before collection; deployment deferred')
  else:
   # The last window of a healthy slate can be complete. Unknown/stale schedule
   # health is not an empty queue: require a recent successful schedule check.
   success=ops.get('lastScheduleSuccess')
   age=(datetime.now(timezone.utc)-datetime.fromisoformat(success)).total_seconds() if success else float('inf')
   if not -120<=age<=600:raise RuntimeError('No next window and no recent schedule success; deployment deferred')
  # Independent read-only probes run together so serial report latency does not
  # consume the normal idle gap. All checks and all apply-time rechecks remain.
  paths=('/api/bets','/api/model-health','/api/slate-boost','/api/shadow/report')
  with ThreadPoolExecutor(max_workers=4) as pool:
   futures={path:pool.submit(get,path,base) for path in paths}
   reports={path:future.result() for path,future in futures.items()}
  if reports['/api/bets'].get('check',{}).get('running') or reports['/api/model-health'].get('service',{}).get('running') or reports['/api/slate-boost'].get('health',{}).get('active'):raise RuntimeError('Settlement or maintenance is active; deployment deferred')
  # Both research settlement workers are separate from the actual wager checker.
  # Refuse unknown status, too; an external shell assertion is not a release guard.
  shadow=reports['/api/shadow/report']
  workers=[shadow.get('settlementService'),(shadow.get('exactOptimizer') or {}).get('settlement')]
  if any(not isinstance(w,dict) or w.get('running') is not False or w.get('error') for w in workers):raise RuntimeError('Research settlement is active, unavailable or unhealthy; deployment deferred')
  statuses=subprocess.run(['systemctl','--user','is-active','courtside-backup.service','courtside-postgame.service'],capture_output=True,text=True).stdout.splitlines()
  if any(v in ('active','activating') for v in statuses):raise RuntimeError('Backup or postgame maintenance active; deployment deferred')
 return {'service':s,'operations':{k:ops.get(k) for k in ('status','error','activeJob','leaseOwned','nextWindow')}}
def backup_check(record):
 path=Path(record.get('manifest',''));allowed=Path('/home/lyonsjx/backups/courtside')
 if not path.is_relative_to(allowed) or not (path.parent/'COMPLETE').is_file():raise RuntimeError('Completed production backup required')
 value=json.loads(path.read_text())
 if not value.get('databases') or any(v.get('integrity')!='ok' for v in value['databases'].values()):raise RuntimeError('Backup integrity failed')
 if (datetime.now(timezone.utc)-datetime.fromisoformat(value['createdAt'])).total_seconds()>3600:raise RuntimeError('Production backup older than one hour')
 ack=Path('/home/lyonsjx/.local/state/courtside-ops/offhost.json')
 if not ack.is_file():raise RuntimeError('Off-host verified generation required')
 off=json.loads(ack.read_text())
 if off.get('generation')!=path.parent.name or not off.get('verifiedAt'):raise RuntimeError('Fresh backup has not been verified off-host')
 return {'manifest':str(path),'offhost':off}
def verify_hashes(root,files):
 for name,h in files.items():
  p=safe_path(root,name)
  if not p.is_file() or digest(p)!=h:raise RuntimeError('Source drift: '+name)
def inspect(root,baseline,paths=()):
 path=root/'deploy/release.json';installed=json.loads(path.read_text()) if path.is_file() else None
 hashes=(installed or baseline)['runtimeHashes']
 return {'version':get('/api/version') if installed else None,'selectedHashes':{f:digest(safe_path(root,f)) if safe_path(root,f).is_file() else None for f in paths},'installed':installed,'runtimeHashes':{f:digest(safe_path(root,f)) if safe_path(root,f).is_file() else None for f in hashes},'health':guard(root)}
def validate_plan(root,plan):
 if plan.get('schema')!=1 or not re.fullmatch(r'[a-z0-9.-]{3,100}',str(plan.get('releaseId',''))) or not re.fullmatch(r'[a-f0-9]{40}',str(plan.get('commit',''))):raise ValueError('Invalid versioned release manifest')
 if plan.get('migrations'):raise ValueError('Database migrations require a separate explicit reviewed operation')
 if not plan.get('files') or len(plan['files'])>400:raise ValueError('Invalid changed-file scope')
 if sum(v.get('size',0) for v in plan['files'].values())>128*1024*1024:raise ValueError('Release exceeds bounded 128 MiB source budget')
 required=any('/' not in f and f.endswith('.py') for f in plan['files'])
 if required and not plan.get('requiresRestart'):raise ValueError('Backend source requires controlled restart')
 registry=root/'docs/model-health-models.json'
 if registry.is_file():
  protected={f:h for m in json.loads(registry.read_text())['models'] for f,h in (m.get('integrityFiles') or {}).items()}
  if any(plan.get('frozenHashes',{}).get(f)!=h for f,h in protected.items()):raise ValueError('Manifest omits or changes an existing frozen identity')
 for f,v in plan['files'].items():
  safe_path(root,f,True,plan.get('frozenHashes'))
  if not re.fullmatch(r'[a-f0-9]{64}',str(v.get('sha256',''))) or not 0<=v.get('size',-1)<=16*1024*1024:raise ValueError('Invalid source descriptor')
 verify_hashes(root,plan['expectedRuntime']);verify_hashes(root,plan['frozenHashes'])
 for f,v in plan['files'].items():
  dest=safe_path(root,f,True,plan['frozenHashes']);got=digest(dest) if dest.is_file() else None
  if got!=v.get('before'):raise RuntimeError('Changed file drift: '+f)

def extract(stage,archive,plan):
 with tarfile.open(archive) as tar:
  members=tar.getmembers()
  if len(members)!=len(plan['files']) or {m.name for m in members}!=set(plan['files']):raise ValueError('Archive differs from approved file list')
  for m in members:
   if not m.isfile() or m.size!=plan['files'][m.name]['size']:raise ValueError('Links or malformed archive member')
   dest=safe_path(stage,m.name,True,plan['frozenHashes']);dest.parent.mkdir(parents=True,exist_ok=True)
   raw=tar.extractfile(m).read()
   if hashlib.sha256(raw).hexdigest()!=plan['files'][m.name]['sha256']:raise ValueError('Transfer checksum mismatch')
   dest.write_bytes(raw)

def await_ready(plan,base='http://127.0.0.1:8766'):
 deadline=time.monotonic()+180
 while time.monotonic()<deadline:
  try:
   if get('/api/health',base,5).get('ok') and get('/api/insights',base,5).get('operations',{}).get('leaseOwned'):
    if plan.get('versionEndpoint') and get('/api/version',base,5)['backend']['sourceHash']!=plan['backendHash']:raise RuntimeError('Backend has not loaded this revision')
    return
  except (OSError,ValueError,KeyError,RuntimeError):pass
  time.sleep(1)
 raise RuntimeError('Service did not recover within bounded readiness window')
def smoke(plan,base='http://127.0.0.1:8766'):
 assert get('/api/health',base)['ok'];info=get('/api/insights',base);ops=info['operations']
 if not ops.get('leaseOwned') or ops.get('error') or not info.get('auditVerified'):raise RuntimeError('Scheduler or source integrity failed smoke test')
 if plan.get('versionEndpoint'):
  version=get('/api/version',base)
  if not version['complete'] or version['installed']['releaseId']!=plan['releaseId'] or version['backend']['sourceHash']!=plan['backendHash']:raise RuntimeError('Incomplete or mismatched deployment')
 return {'operations':ops,'settlement':get('/api/bets',base).get('check'),'version':get('/api/version',base) if plan.get('versionEndpoint') else None}
def apply(root,archive,plan,releases=None,check=guard,restart_fn=restart,ready=await_ready,smoke_fn=smoke,backup_fn=backup_check):
 root=Path(root).resolve();releases=Path(releases or root.parent/'courtside-releases');releases.mkdir(mode=0o700,parents=True,exist_ok=True)
 with (releases/'.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);validate_plan(root,plan)
  before=check(root,plan['requiresRestart']);backup=backup_fn(plan.get('backup',{})) if plan['requiresRestart'] else None
  release=releases/plan['releaseId']
  if release.exists():raise RuntimeError('Release already exists; inspect its receipt instead of replaying')
  stage=release/'stage';rollback=release/'rollback';stage.mkdir(parents=True);rollback.mkdir()
  extract(stage,archive,plan)
  for f in plan['files']:
   dest=safe_path(root,f,True,plan['frozenHashes'])
   if dest.is_file():p=rollback/f;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dest,p)
   if f.endswith('.py'):compile((stage/f).read_text(),str(stage/f),'exec')
  marker=root/'deploy/release.json';old=marker.read_text() if marker.exists() else None
  write_json(release/'plan.json',plan);write_json(release/'previous.json',{'release':old});check(root,plan['requiresRestart']);validate_plan(root,plan)
  hashes={**plan['expectedRuntime'],**{f:v['sha256'] for f,v in plan['files'].items()}}
  current={'schema':1,'releaseId':plan['releaseId'],'commit':plan['commit'],'assetRevision':plan['assetRevision'],'backendHash':plan['backendHash'],'runtimeHashes':hashes,'status':'activating','createdAt':now()}
  changed=[];restarted=False
  try:
   write_json(marker,current)
   for f in sorted(plan['files'],key=lambda f:(f=='web/index.html',f)):
    dest=safe_path(root,f,True,plan['frozenHashes']);dest.parent.mkdir(parents=True,exist_ok=True);tmp=dest.with_name(dest.name+'.release-new');shutil.copy2(stage/f,tmp);os.replace(tmp,dest);changed.append(f)
   verify_hashes(root,hashes);verify_hashes(root,plan['frozenHashes']);check(root,plan['requiresRestart'])
   if plan['requiresRestart']:restarted=True;restart_fn();ready(plan)
   current.update(status='complete',completedAt=now());write_json(marker,current)
   checks=smoke_fn(plan);verify_hashes(root,hashes);verify_hashes(root,plan['frozenHashes'])
   receipt={'status':'complete','releaseId':plan['releaseId'],'commit':plan['commit'],'completedAt':now(),'changedFiles':changed,'serviceRestarts':int(restarted),'backup':backup,'before':before,'checks':checks,'rollbackDirectory':str(rollback),'databaseWrites':0,'migrations':[],'modelsChanged':False}
   write_json(release/'receipt.json',receipt);return receipt
  except BaseException as error:
   for f in reversed(changed):
    dest=safe_path(root,f,True,plan['frozenHashes']);saved=rollback/f
    if saved.exists():shutil.copy2(saved,dest)
    else:dest.unlink(missing_ok=True)
   if old is None:marker.unlink(missing_ok=True)
   else:marker.write_text(old)
   if restarted:
    restart_fn();prior=json.loads(old) if old else {};ready({'releaseId':prior.get('releaseId'),'backendHash':prior.get('backendHash'),'versionEndpoint':bool(prior)})
   write_json(release/'receipt.json',{'status':'rolled-back','error':str(error),'changedFiles':changed,'databaseWrites':0,'serviceRestarts':2 if restarted else 0,'at':now()});raise

def rollback_release(root,release_id,releases=None,check=guard,restart_fn=restart,ready=await_ready,backup=None):
 root=Path(root);releases=Path(releases or root.parent/'courtside-releases')
 if not re.fullmatch(r'[a-z0-9.-]{3,100}',release_id):raise ValueError('Invalid release id')
 with (releases/'.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);release=releases/release_id;plan=json.loads((release/'plan.json').read_text());receipt=json.loads((release/'receipt.json').read_text())
  marker=root/'deploy/release.json';current=json.loads(marker.read_text())
  if receipt['status']!='complete' or current['releaseId']!=release_id:raise RuntimeError('Only the currently active complete release may roll back')
  check(root,plan['requiresRestart']);verify_hashes(root,current['runtimeHashes']);verify_hashes(root,plan['frozenHashes'])
  if plan['requiresRestart']:backup_check(backup or plan.get('backup',{}))
  previous=json.loads((release/'previous.json').read_text())['release'];write_json(marker,{**current,'status':'rolling-back'})
  for f in plan['files']:
   dest=safe_path(root,f,True,plan['frozenHashes']);saved=release/'rollback'/f
   if saved.is_file():tmp=dest.with_name(dest.name+'.rollback-new');shutil.copy2(saved,tmp);os.replace(tmp,dest)
   else:dest.unlink(missing_ok=True)
  if previous is None:marker.unlink(missing_ok=True)
  else:marker.write_text(previous)
  verify_hashes(root,plan['expectedRuntime']);verify_hashes(root,plan['frozenHashes'])
  if plan['requiresRestart']:
   restart_fn();prior=json.loads(previous) if previous else {};ready({'releaseId':prior.get('releaseId'),'backendHash':prior.get('backendHash'),'versionEndpoint':bool(prior)})
  receipt.update(status='manually-rolled-back',rolledBackAt=now());write_json(release/'receipt.json',receipt);return receipt

def main():
 args=json.loads(sys.stdin.read());root=Path(args.get('root',str(PRODUCTION))).resolve()
 if root!=PRODUCTION:raise ValueError('CLI operates only on the configured production root')
 op=args['operation']
 if op=='inspect':result=inspect(root,args['baseline'],args.get('paths',()))
 elif op=='apply':result=apply(root,args['archive'],args['plan'])
 elif op=='rollback':result=rollback_release(root,args['releaseId'],backup=args.get('backup'))
 else:raise ValueError('Unknown operation')
 print(json.dumps(result,allow_nan=False))
if __name__=='__main__':main()
