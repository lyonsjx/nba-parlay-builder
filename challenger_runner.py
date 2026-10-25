"""Low priority, one-job research launcher; never installed into the app scheduler."""
from pathlib import Path
from contextlib import closing
from datetime import datetime,timezone,timedelta
import argparse,fcntl,json,os,resource,signal,socket,sqlite3,subprocess,sys,time,uuid,urllib.request
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'reports/model-challengers'
LIMITS={'wallSeconds':600,'cpuSeconds':180,'threads':1,'linuxAddressSpaceBytes':2*1024**3,'maximumFileBytes':256*1024**2,'hoxboxCpuQuotaPercent':25,'hoxboxMemoryBytes':1024**3}
def now():return datetime.now(timezone.utc)
def decode_time(s):
 d=datetime.fromisoformat(s.replace('Z','+00:00'))
 if not d.tzinfo:raise ValueError('Timestamp timezone missing')
 return d

def scope_check(base=Path('/sys/fs/cgroup'),cgroup_file=Path('/proc/self/cgroup')):
 try:
  group=next(line.split(':',2)[2] for line in cgroup_file.read_text().splitlines() if line.startswith('0::'))
  if 'courtside-challenger-' not in group:return False
  directory=base/group.lstrip('/');quota,period=(directory/'cpu.max').read_text().split();memory=(directory/'memory.max').read_text().strip()
  return quota!='max' and memory!='max' and int(quota)/int(period)<=.25 and 0<int(memory)<=LIMITS['hoxboxMemoryBytes']
 except (OSError,ValueError,StopIteration,ZeroDivisionError):return False

def guard_status(status,at=None):
 at=at or now();reasons=[]
 if status.get('status') not in ('running','disabled') or status.get('error'):reasons.append('Collection health is not confirmed idle/healthy')
 if status.get('activeJob'):reasons.append('A market collection job is active')
 if status.get('leaseOwned') is not True:reasons.append('Scheduler ownership is unconfirmed')
 if status.get('nextWindow'):
  try:
   if decode_time(status['nextWindow'])<=at+timedelta(minutes=20):reasons.append('A scheduled market window is within twenty minutes')
  except (ValueError,TypeError):reasons.append('Next collection window is invalid')
 return reasons

def preflight(force=False,live_root=Path('/home/lyonsjx/apps/courtside')):
 host=socket.gethostname().split('.')[0];guarded=force or host=='hoxbox';reasons=[];state=None
 if guarded:
  try:
   with urllib.request.urlopen('http://127.0.0.1:8766/api/shadow/research',timeout=3) as response:payload=json.load(response)
   state={k:payload.get(k) for k in ('status','error','activeJob','nextWindow','leaseOwned')};reasons.extend(guard_status(state))
  except Exception:reasons.append('Cannot establish live collection health; fail closed')
  path=live_root/'data/shadow_forecasts.sqlite3'
  try:
   with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
    pending=db.execute("SELECT count(*) FROM research_runs WHERE status='running' OR (status IN ('planned','retry') AND (next_retry IS NULL OR julianday(next_retry)<=julianday(?)))",((now()+timedelta(minutes=20)).isoformat(),)).fetchone()[0]
    if pending:reasons.append('Collection work is running or due before the safety window')
  except sqlite3.Error:reasons.append('Cannot verify pending collection queue')
  if not scope_check():reasons.append('Use a courtside-challenger-* systemd scope with CPUQuota≤25% and MemoryMax≤1G')
  try:
   if os.getloadavg()[0]>max(1,(os.cpu_count() or 1)/2):reasons.append('Host load is above the research idle threshold')
   mem={k:int(v.split()[0]) for k,v in (line.split(':',1) for line in Path('/proc/meminfo').read_text().splitlines())}
   if mem.get('MemAvailable',0)<512*1024:reasons.append('Less than 512 MiB host memory available')
  except (OSError,ValueError):reasons.append('Cannot establish host resource availability')
 return {'eligible':not reasons,'guardedHost':guarded,'host':host,'reasons':reasons,'collection':state,'limits':LIMITS,'providerRequests':0,'liveDatabaseWrites':0,'at':now().isoformat()}

def limits():
 for key in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[key]='1'
 os.setpriority(os.PRIO_PROCESS,0,19);resource.setrlimit(resource.RLIMIT_CPU,(180,181));resource.setrlimit(resource.RLIMIT_FSIZE,(LIMITS['maximumFileBytes'],LIMITS['maximumFileBytes']))
 if sys.platform.startswith('linux'):resource.setrlimit(resource.RLIMIT_AS,(LIMITS['linuxAddressSpaceBytes'],LIMITS['linuxAddressSpaceBytes']))

def terminate(process):
 os.killpg(process.pid,signal.SIGTERM)
 try:process.wait(timeout=2)
 except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait(timeout=2)

def launch(plan,force=False):
 OUT.mkdir(parents=True,exist_ok=True)
 with (OUT/'job.lock').open('a+') as lock:
  try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:raise ValueError('Another challenger job holds the single-job lock')
  check=preflight(force);record={'id':str(uuid.uuid4()),'startedAt':now().isoformat(),'preflight':check,'status':'blocked' if not check['eligible'] else 'running'}
  if check['eligible']:
   env=dict(os.environ);env['COURTSIDE_CHALLENGER_WORKER']='isolated-research';process=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'_worker',str(Path(plan).resolve())],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,env=env,start_new_session=True);start=time.monotonic()
   while process.poll() is None:
    if time.monotonic()-start>=LIMITS['wallSeconds']:
     record.update(status='interrupted',reason='Wall-time budget exceeded');terminate(process);break
    if check['guardedHost']:
     update=preflight(True)
     if not update['eligible']:
      record.update(status='interrupted',reason='Live collection/resource guard changed',lastGuard=update);terminate(process);break
    time.sleep(1)
   output=process.communicate(timeout=3)[0];record.update(exitCode=process.returncode,workerOutput=output[-65536:])
   if record['status']=='running':record['status']='completed' if process.returncode==0 else 'failed'
  record['finishedAt']=now().isoformat();folder=OUT/'jobs';folder.mkdir(exist_ok=True)
  with (folder/(record['id']+'.json')).open('x') as stream:json.dump(record,stream,indent=2)
  return record

def main():
 if len(sys.argv)>1 and sys.argv[1]=='_worker':
  if os.environ.get('COURTSIDE_CHALLENGER_WORKER')!='isolated-research':raise SystemExit('Use the guarded launcher')
  limits()
  from challenger_pipeline import run
  print(json.dumps(run(sys.argv[2])));return
 p=argparse.ArgumentParser();p.add_argument('--plan');p.add_argument('--preflight',action='store_true');p.add_argument('--guard-hoxbox',action='store_true');a=p.parse_args()
 if a.preflight:print(json.dumps(preflight(a.guard_hoxbox),indent=2));return
 if not a.plan:p.error('--plan is required for a job')
 result=launch(a.plan,a.guard_hoxbox);print(json.dumps(result,indent=2));sys.exit(0 if result['status']=='completed' else 2)
if __name__=='__main__':main()
