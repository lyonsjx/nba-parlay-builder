from pathlib import Path
import json,hashlib,datetime,subprocess,urllib.request,sqlite3,shutil,os,time
ROOT=Path('/home/lyonsjx/apps/courtside');STAGE=ROOT/'.model-health-final-20261023';BACK=ROOT/'.model-health-rollback-20261023/initial-monitoring'
before=json.loads((STAGE/'before-final-runtime.json').read_text());after=json.loads((STAGE/'release-runtime.json').read_text());changed=[p for p in after if after[p]!=before[p]]
def hashes(base,manifest):return {p:hashlib.sha256((base/p).read_bytes()).hexdigest() for p in manifest}
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=20) as r:return json.load(r)
def idle():
 d=get('/api/model-health')['service'];s=d['scheduler'];assert not d['running'] and not s['activeJob'] and not s['error'] and s['leaseOwned'],'Monitoring or collection busy'
 assert s['nextWindow'] is None or (datetime.datetime.fromisoformat(s['nextWindow'])-datetime.datetime.now(datetime.timezone.utc)).total_seconds()>180,'Too close to collection window'
 with sqlite3.connect('file:'+str(ROOT/'data/shadow_forecasts.sqlite3')+'?mode=ro',uri=True) as db:assert db.execute("SELECT count(*) FROM research_runs WHERE status IN ('planned','retry') AND (next_retry IS NULL OR next_retry<=?)",(datetime.datetime.now(datetime.timezone.utc).isoformat(),)).fetchone()[0]==0
 return d
assert hashes(ROOT,before)==before;assert hashes(STAGE,{p:after[p] for p in changed})=={p:after[p] for p in changed}
pre=idle();assert not BACK.exists();BACK.mkdir()
for p in changed:(BACK/p).parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/p,BACK/p)
# The verified pre-release backup and original legacy-source rollback are
# retained. This corrective source-only release never restores a database.
try:
 subprocess.run(['systemctl','--user','stop','courtside.service'],check=True,timeout=55)
 for p in changed:os.replace(STAGE/p,ROOT/p)
 assert hashes(ROOT,after)==after
 subprocess.run(['systemctl','--user','start','courtside.service'],check=True)
 deadline=time.monotonic()+45
 while time.monotonic()<deadline:
  try:
   post=get('/api/model-health')
   if post['service']['scheduler']['leaseOwned'] and not post['service']['scheduler']['error']:break
  except Exception:pass
  time.sleep(.5)
 else:raise RuntimeError('Backend failed health recovery')
 for p in [ROOT/'.model-health-stage-20261023/reports/model-health/release-runtime.json',ROOT/'.model-health-rollback-20261023/release-runtime.json']:p.write_text(json.dumps(after,indent=2))
 print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'deployed':True,'files':changed,'evaluationVersion':'model-health-v2','plannedServiceRestarts':1,'originalRollbackPreserved':True,'databasesReplaced':False,'reason':'Exact Toronto coverage windows, archived design-feature shift monitoring, all-window incomplete-data gates and live ingestion progress','beforeService':pre,'afterService':post['service']}))
except Exception:
 subprocess.run(['systemctl','--user','stop','courtside.service'],check=False)
 for p in changed:shutil.copy2(BACK/p,ROOT/p)
 subprocess.run(['systemctl','--user','start','courtside.service'],check=False)
 raise
