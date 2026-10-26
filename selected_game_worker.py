"""Bounded child with feasible checkpoints; cancellation never publishes old work."""
import copy,json,os,shutil,subprocess,time
from automatic_parlay import ROOT,encode
MAX_BYTES=16*1024*1024

def solve(rows,settings,node,remaining,cancel):
 raw=encode({'rows':rows,'settings':settings}).encode()
 if len(raw)>MAX_BYTES:raise ValueError('Market snapshot exceeds 16MiB')
 cmd=([shutil.which('nice'),'-n','19'] if shutil.which('nice') else [])
 if hasattr(os,'sched_getaffinity') and shutil.which('taskset'):cmd += [shutil.which('taskset'),'-c',str(min(os.sched_getaffinity(0)))]
 if shutil.which('prlimit'):cmd += [shutil.which('prlimit'),'--cpu=31:32','--']
 started=time.monotonic();deadline=started+remaining;last=None;final=None;offset=0;buffer=b''
 def consume(output):
  nonlocal last,final,offset,buffer
  output=output or b''
  if len(output)>MAX_BYTES*2:raise RuntimeError('Optimizer output exceeds 32MiB')
  buffer+=output[offset:];offset=len(output)
  while b'\n' in buffer:
   line,buffer=buffer.split(b'\n',1)
   if len(line)>MAX_BYTES:raise RuntimeError('Optimizer result exceeds 16MiB')
   record=json.loads(line)
   if record.get('type')=='checkpoint':last=record['result']
   elif record.get('type')=='result':final=record['result']
   else:raise RuntimeError('Unknown optimizer progress record')
 def partial():
  if last is None:raise TimeoutError('Selected-game worker could not prepare a result within its execution budget')
  result=copy.deepcopy(last);result['status']='timed-out'
  result['search'].update(proven=False,timedOut=True,checkpointUsed=True,terminationReason='worker-wall-budget',workerElapsedMs=(time.monotonic()-started)*1000)
  for threshold in result.get('thresholdResults',[]):threshold['proven']=False
  return result
 # communicate drains both pipes, including checkpoints larger than a pipe buffer.
 with subprocess.Popen(cmd+[node,'--max-old-space-size=192',str(ROOT/'lab_optimizer.mjs')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={**os.environ,'COURTSIDE_LAB_PROGRESS':'1'}) as p:
  first=True
  try:
   while True:
    if cancel():raise BlockingIOError('Yielded to new selection or scheduled work')
    if time.monotonic()>deadline and p.poll() is None:return partial()
    try:out,err=p.communicate(raw if first else None,timeout=.1);break
    except subprocess.TimeoutExpired as e:
     first=False;consume(e.output)
     if len(e.stderr or b'')>1024*1024:raise RuntimeError('Optimizer diagnostics exceed 1MiB')
   if len(err)>1024*1024:raise RuntimeError('Optimizer diagnostics exceed 1MiB')
   if p.returncode:raise RuntimeError('Selected-game optimizer failed: '+err[:200].decode(errors='replace'))
   consume(out)
   if final is not None:return final
   # Backward-compatible legacy child output during a coordinated release.
   if buffer and last is None:
    if len(buffer)>MAX_BYTES:raise RuntimeError('Optimizer output exceeds 16MiB')
    return json.loads(buffer)
   raise RuntimeError('Selected-game optimizer returned no completed result')
  finally:
   if p.poll() is None:p.kill();p.communicate(timeout=1)
