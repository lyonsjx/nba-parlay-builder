"""Bounded child with feasible checkpoints; cancellation never publishes old work."""
import copy,json,os,selectors,shutil,subprocess,time
from automatic_parlay import ROOT,encode
MAX_BYTES=16*1024*1024

def solve(rows,settings,node,remaining,cancel):
 raw=encode({'rows':rows,'settings':settings}).encode()
 if len(raw)>MAX_BYTES:raise ValueError('Market snapshot exceeds 16MiB')
 cmd=([shutil.which('nice'),'-n','19'] if shutil.which('nice') else [])
 if hasattr(os,'sched_getaffinity') and shutil.which('taskset'):cmd += [shutil.which('taskset'),'-c',str(min(os.sched_getaffinity(0)))]
 if shutil.which('prlimit'):cmd += [shutil.which('prlimit'),'--cpu=31:32','--']
 started=time.monotonic();deadline=started+remaining;last=None;final=None;total=0;buffer=bytearray()
 def consume(chunk):
  nonlocal last,final,total
  total+=len(chunk)
  if total>MAX_BYTES*2:raise RuntimeError('Optimizer output exceeds 32MiB')
  buffer.extend(chunk)
  while b'\n' in buffer:
   end=buffer.index(b'\n');line=buffer[:end];del buffer[:end+1]
   if len(line)>MAX_BYTES:raise RuntimeError('Optimizer result exceeds 16MiB')
   record=json.loads(line)
   if record.get('type')=='checkpoint':last=record['result']
   elif record.get('type')=='result':final=record['result']
   else:raise RuntimeError('Unknown optimizer progress record')
  if len(buffer)>MAX_BYTES:raise RuntimeError('Optimizer result exceeds 16MiB')
 def partial():
  if last is None:raise TimeoutError('Selected-game worker could not prepare a result within its execution budget')
  result=copy.deepcopy(last);result['status']='timed-out'
  result['search'].update(proven=False,timedOut=True,checkpointUsed=True,terminationReason='worker-wall-budget',workerElapsedMs=(time.monotonic()-started)*1000)
  for threshold in result.get('thresholdResults',[]):threshold['proven']=False
  return result
 # Python 3.12's repeated communicate(None) stops writing pending stdin after
 # a timeout. Own the transfer offset and drain both outputs while writing, so
 # slow startup/large snapshots cannot strand the child waiting for input EOF.
 with subprocess.Popen(cmd+[node,'--max-old-space-size=192',str(ROOT/'lab_optimizer.mjs')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={**os.environ,'COURTSIDE_LAB_PROGRESS':'1'}) as p:
  sent=0;err=bytearray()
  try:
   with selectors.DefaultSelector() as selector:
    for pipe,event in ((p.stdin,selectors.EVENT_WRITE),(p.stdout,selectors.EVENT_READ),(p.stderr,selectors.EVENT_READ)):
     os.set_blocking(pipe.fileno(),False);selector.register(pipe,event)
    def close(pipe):selector.unregister(pipe);pipe.close()
    while selector.get_map() or p.poll() is None:
     if cancel():raise BlockingIOError('Yielded to new selection or scheduled work')
     left=deadline-time.monotonic()
     if left<=0:
      if p.poll() not in (None,0):raise RuntimeError('Selected-game optimizer failed: '+err[:200].decode(errors='replace'))
      return partial()
     for key,_ in selector.select(min(.1,left)):
      pipe=key.fileobj
      try:
       if pipe is p.stdin:
        sent+=os.write(pipe.fileno(),memoryview(raw)[sent:sent+65536])
        if sent==len(raw):close(pipe)
       else:
        chunk=os.read(pipe.fileno(),65536)
        if not chunk:close(pipe)
        elif pipe is p.stdout:consume(chunk)
        else:
         err.extend(chunk)
         if len(err)>1024*1024:raise RuntimeError('Optimizer diagnostics exceed 1MiB')
      except BlockingIOError:continue
      except BrokenPipeError:close(pipe)
   if p.returncode:raise RuntimeError('Selected-game optimizer failed: '+err[:200].decode(errors='replace'))
   if cancel():raise BlockingIOError('Yielded to new selection or scheduled work')
   if final is not None:return final
   # Backward-compatible legacy child output during a coordinated release.
   if buffer and last is None:
    if len(buffer)>MAX_BYTES:raise RuntimeError('Optimizer output exceeds 16MiB')
    return json.loads(buffer)
   raise RuntimeError('Selected-game optimizer returned no completed result')
  finally:
   if p.poll() is None:p.kill();p.wait(timeout=1)
