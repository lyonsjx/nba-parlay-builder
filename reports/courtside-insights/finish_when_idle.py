"""Bounded foreground deployment wait; not an installed timer or service."""
import urllib.request,json,sqlite3,pathlib,datetime,time,subprocess
root=pathlib.Path('/home/lyonsjx/apps/courtside');last=None
for attempt in range(18):
 try:
  with urllib.request.urlopen('http://127.0.0.1:8766/api/insights',timeout=15) as response:ops=json.load(response)['operations']
  with sqlite3.connect((root/'data/shadow_forecasts.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3) as db:q=db.execute("SELECT status,count(*) FROM research_runs WHERE status IN ('planned','retry','running') GROUP BY status").fetchall()
  state=(str(q),ops.get('activeJob'),ops.get('nextWindow'))
  if state!=last:print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'queue':q,'activeJob':ops.get('activeJob'),'nextWindow':ops.get('nextWindow')}),flush=True);last=state
  nxt=ops.get('nextWindow');ahead=(datetime.datetime.fromisoformat(nxt)-datetime.datetime.now(datetime.timezone.utc)).total_seconds() if nxt else 0
  if not q and not ops.get('activeJob') and ops.get('leaseOwned') and not ops.get('error') and ahead>=300:
   r=subprocess.run(['python3','/tmp/deploy.py','/tmp/source-release.tar.gz','/tmp/deployment-plan.json'],capture_output=True,text=True)
   if r.returncode==0:print(r.stdout,flush=True);break
   if any(s in r.stderr for s in ('idle before deployment','still active','Collection queued','Research must be idle','Queued collection work')):print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'deferred':r.stderr.strip().splitlines()[-1]}),flush=True)
   else:print(r.stderr,flush=True);raise SystemExit(r.returncode)
 except (OSError,KeyError,ValueError,sqlite3.Error) as e:print(json.dumps({'waitingError':str(e)}),flush=True)
 if attempt<17:time.sleep(20)
else:raise SystemExit('No safe maintenance window within bounded foreground wait')
