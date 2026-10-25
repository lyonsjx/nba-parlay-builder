"""Deterministic resource fixture. Black-Box only, no external requests."""
from pathlib import Path
import copy,json,sys,time,tracemalloc,tempfile
sys.path[:0]=[str(Path(__file__).resolve().parents[2]),str(Path(__file__).resolve().parents[2]/'tests')]
from test_live_tracker import NOW,LEG,wager,live,Inputs
from live_tracker import LiveTracker
class FixtureInputs(Inputs):
 def get(self,gid,legs,now):
  game,roster=super().get(gid,legs,now);return {**game,'id':gid},roster
class Feed:
 calls=0
 def get(self,game,roster):self.calls+=1;return {**live(),'gameId':game['id']}
with tempfile.TemporaryDirectory() as td:
 tickets=[wager(str(i)) for i in range(100)]
 for i,t in enumerate(tickets):
  t['legs']=[{**LEG,'id':str(j),'gameId':f'{i%16:010}'} for j in range(6)]
 feed=Feed();tracker=LiveTracker(td,lambda:tickets,feed,lambda:NOW,inputs=FixtureInputs())
 tracemalloc.start();began=time.perf_counter();assert tracker.tick();elapsed=time.perf_counter()-began;_,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
 assert feed.calls==16
 before=feed.calls;tracker.tick();assert feed.calls==before
 report=tracker.report();assert len(report['tickets'])==100
 result={'machine':'Black-Box','synthetic':True,'providerRequests':0,'tickets':100,'legs':600,'games':16,'sharedSnapshotCalls':feed.calls,'elapsedSeconds':elapsed,'peakPythonBytes':peak,'responseBytes':len(json.dumps(report).encode()),'repeatPollAdditionalCalls':feed.calls-before,'modelsLoaded':0,'productionWrites':0}
 (Path(__file__).parent/'benchmarks.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
