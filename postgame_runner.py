"""Idle-window gated incremental diagnostic job; no service restart or providers."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,fcntl,json,os,sys,time,urllib.request
from postgame_diagnostics import Diagnostics,VERSION
from model_health import read_db
from betlog import instant

def idle_guard(root,now=None,fetch=None):
    now=now or datetime.now(timezone.utc)
    if fetch is None:
        def fetch():
            with urllib.request.urlopen('http://127.0.0.1:8766/api/insights',timeout=5) as r:return json.load(r).get('operations',{})
    try:d=fetch()
    except Exception:return {'allowed':False,'reason':'Research scheduler health unavailable.'}
    if d.get('status')!='running' or d.get('error') or not d.get('leaseOwned') or d.get('activeJob'):return {'allowed':False,'reason':'Research is busy, unhealthy or does not own its lease.'}
    if d.get('nextWindow') and (instant(d['nextWindow'])-now).total_seconds()<=180:return {'allowed':False,'reason':'Reserved three-minute collection window.'}
    pending=read_db(Path(root)/'data/shadow_forecasts.sqlite3',"SELECT request,next_retry FROM research_runs WHERE status IN ('planned','retry') LIMIT 500")
    for r in pending:
        q=json.loads(r['request']);due=r['next_retry'] or q.get('dueAt')
        if not due or instant(due)<=now:return {'allowed':False,'reason':'Due research collection is queued.'}
    return {'allowed':True,'reason':'Existing research scheduler reports a healthy idle window.','nextWindow':d.get('nextWindow')}

def main(argv=None):
    p=argparse.ArgumentParser();p.add_argument('--root',default=str(Path(__file__).resolve().parent));p.add_argument('--offline',action='store_true',help='Isolated fixture/research checkout only');p.add_argument('--batch',type=int,default=32);p.add_argument('--budget',type=float,default=8);a=p.parse_args(argv);root=Path(a.root).resolve()
    if a.offline and str(root).startswith('/home/lyonsjx/apps/courtside'):raise SystemExit('Offline bypass is prohibited on the live application.')
    gate={'allowed':True,'reason':'Explicit isolated offline replay'} if a.offline else idle_guard(root)
    output=root/'web/postgame-data'
    if not gate['allowed']:
        status={'status':'deferred','at':datetime.now(timezone.utc).isoformat(),'version':VERSION,**gate};Diagnostics.atomic(output/'worker-status.json',status);print(json.dumps(status));return 0
    lock=root/'data/postgame-diagnostics.lock';lock.parent.mkdir(parents=True,exist_ok=True)
    with lock.open('a') as handle:
        try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:print(json.dumps({'status':'already-running'}));return 0
        last=[0,True]
        def still_idle():
            if a.offline:return True
            if time.monotonic()-last[0]>=5:last[:]=[time.monotonic(),idle_guard(root)['allowed']]
            return last[1]
        try:
            engine=Diagnostics(root);result=engine.tick(batch=max(1,min(a.batch,64)),budget=max(1,min(a.budget,15)),should_continue=still_idle);result['idleGate']=gate
            # Queue one postgame timing reconstruction on the shared bounded replay worker.
            if still_idle() and not a.offline:
                try:
                    request=urllib.request.Request('http://127.0.0.1:8766/api/milestone-timing/collect',data=b'{}',headers={'Content-Type':'application/json'},method='POST')
                    with urllib.request.urlopen(request,timeout=3) as response:result['milestoneTiming']=json.load(response)
                except Exception:result['milestoneTiming']={'status':'unavailable','reason':'Timing queue delayed; other diagnostics continue.'}
            # Saved daily evidence only; reuse this timer/lock and yield to collection.
            if still_idle():
                from daily_briefing import DailyBriefing
                result['dailyBriefing']=DailyBriefing(root).run(should_continue=still_idle)
            print(json.dumps(result));return 0
        except Exception as e:
            status={'status':'error','at':datetime.now(timezone.utc).isoformat(),'version':VERSION,'error':str(e)};Diagnostics.atomic(output/'worker-status.json',status);print(json.dumps(status));return 1
if __name__=='__main__':raise SystemExit(main())
