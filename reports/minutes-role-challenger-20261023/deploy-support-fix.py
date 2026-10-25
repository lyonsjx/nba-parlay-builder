from pathlib import Path
import hashlib,json,sqlite3,urllib.request,subprocess,time,datetime,shutil,os
R=Path('/home/lyonsjx/apps/courtside');S=R/'.minutes-role-stage-20261023';B=R/'.minutes-role-support-fix-20261023'
original=json.loads((R/'.minutes-role-rollback-20261023/release-hashes.json').read_text())['exact_shadow.py'];expected=json.loads((S/'release-hashes-final.json').read_text())['exact_shadow.py']
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def get():
 with urllib.request.urlopen('http://127.0.0.1:8766/api/shadow/report',timeout=30) as q:return json.load(q)
def immutable(name,table):
 with sqlite3.connect('file:'+str(R/'data'/name)+'?mode=ro',uri=True) as db:return {i:hashlib.sha256(p.encode()).hexdigest() for i,p in db.execute('SELECT id,payload FROM '+table)}
assert sha(R/'exact_shadow.py')==original and sha(S/'exact_shadow.py')==expected and not B.exists()
pre=get();a=pre['automatedResearch'];assert a['activeJob'] is None and a['error'] is None and a['leaseOwned'],'Research busy'
assert (datetime.datetime.fromisoformat(a['nextWindow'])-datetime.datetime.now(datetime.timezone.utc)).total_seconds()>120
old=immutable('exact_shadow.sqlite3','forecasts');B.mkdir();shutil.copy2(R/'exact_shadow.py',B/'exact_shadow.py')
subprocess.run(['systemctl','--user','stop','courtside.service'],check=True)
try:
 os.replace(S/'exact_shadow.py',R/'exact_shadow.py');subprocess.run(['systemctl','--user','start','courtside.service'],check=True)
 post=None
 for _ in range(50):
  try:
   v=get()
   if v['exactOptimizer']['modelError'] is None and v['automatedResearch']['leaseOwned']:post=v;break
  except Exception:pass
  time.sleep(.5)
 assert post and post['automatedResearch']['config']==a['config'] and post['automatedResearch']['startupChecks']==a['startupChecks']
 assert immutable('exact_shadow.sqlite3','forecasts')==old,'Existing exact forecasts changed'
 print(json.dumps({'deployed':True,'exactSourceSha256':sha(R/'exact_shadow.py'),'existingExactForecastsPreserved':len(old),'modelHash':post['exactOptimizer']['artifactSha256'],'oldPilotUnchanged':post['pilotIntegrityErrors']==pre['pilotIntegrityErrors']}))
except Exception:
 subprocess.run(['systemctl','--user','stop','courtside.service'],check=False);shutil.copy2(B/'exact_shadow.py',R/'exact_shadow.py');subprocess.run(['systemctl','--user','start','courtside.service'],check=False);raise
