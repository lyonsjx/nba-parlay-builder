"""Bounded Node child, cancellable while scheduler collection takes priority."""
import json,os,select,shutil,subprocess,time
from automatic_parlay import ROOT,encode
def solve(rows,settings,node,remaining,cancel):
 raw=encode({'rows':rows,'settings':settings}).encode()
 if len(raw)>16*1024*1024:raise ValueError('Market snapshot exceeds 16MiB')
 cmd=([shutil.which('nice'),'-n','19'] if shutil.which('nice') else [])
 if hasattr(os,'sched_getaffinity') and shutil.which('taskset'):cmd += [shutil.which('taskset'),'-c',str(min(os.sched_getaffinity(0)))]
 if shutil.which('prlimit'):cmd += [shutil.which('prlimit'),'--cpu=31:32','--']
 # communicate drains both pipes, including large ticket outputs.
 with subprocess.Popen(cmd+[node,'--max-old-space-size=192',str(ROOT/'lab_optimizer.mjs')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as p:
  deadline=time.monotonic()+remaining;first=True
  try:
   while True:
    if cancel():raise BlockingIOError('Yielded to new selection or scheduled work')
    if time.monotonic()>deadline:raise RuntimeError('Selected-game worker exceeded its execution budget')
    try:out,err=p.communicate(raw if first else None,timeout=.1);break
    except subprocess.TimeoutExpired:first=False
   if p.returncode:raise RuntimeError('Selected-game optimizer failed: '+err[:200].decode(errors='replace'))
   if len(out)>16*1024*1024:raise RuntimeError('Optimizer output exceeds 16MiB')
   return json.loads(out)
  finally:
   if p.poll() is None:p.kill();p.communicate(timeout=1)
