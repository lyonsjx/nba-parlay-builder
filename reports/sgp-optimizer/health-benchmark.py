from pathlib import Path
import json,urllib.request,datetime,subprocess,sqlite3,sys
root=Path('/home/lyonsjx/apps/courtside');stage=root/'.sgp-stage-20261023'
with urllib.request.urlopen('http://127.0.0.1:8766/api/shadow/report',timeout=30) as r:h=json.load(r)
s=h['automatedResearch']
with sqlite3.connect('file:'+str(root/'data/shadow_forecasts.sqlite3')+'?mode=ro',uri=True) as db:q=db.execute("SELECT count(*) FROM research_runs WHERE status IN (?,?) AND (next_retry IS NULL OR next_retry<=?)",('planned','retry',datetime.datetime.now(datetime.timezone.utc).isoformat())).fetchone()[0]
print(json.dumps({'now':datetime.datetime.now(datetime.timezone.utc).isoformat(),'queued':q,'activeJob':s['activeJob'],'nextWindow':s['nextWindow'],'leaseOwned':s['leaseOwned'],'error':s['error']}),flush=True)
if '--benchmark' in sys.argv:
 with (stage/'reports/sgp-optimizer/optimization-benchmarks.json').open('w') as f:subprocess.run([s['config']['config']['nodePath'],str(stage/'reports/sgp-optimizer/benchmark.mjs'),'run'],stdout=f,cwd=stage,check=True,timeout=90)
 print('Benchmarks complete')
