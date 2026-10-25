from pathlib import Path
import hashlib,json,subprocess,urllib.request,datetime,time,ctypes,os,shutil,sqlite3
ROOT=Path('/home/lyonsjx/apps/courtside');STAGE=ROOT/'.minutes-role-stage-20261023';BACK=ROOT/'.minutes-role-rollback-20261023'
before=json.loads((STAGE/'before-hashes.json').read_text());after=json.loads((STAGE/'release-hashes.json').read_text())
new={'duplicate_bets.py','exact_shadow.py','minutes_challenger.py','minutes_experiment.py','models/minutes-role-v1.json','models/minutes-role-v1-manifest.json'}
roots={'server.py','parlay_service.py'}
web={'web/bet-log.js','web/exact-lab.css','web/index.html','web/parlay-lab.js','web/shadow-validation.css','web/shadow-validation.html','web/shadow-validation.js','web/style.css'}
def hashes(names,base=ROOT):return {p:hashlib.sha256((base/p).read_bytes()).hexdigest() for p in names}
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=30) as r:return json.load(r)
def state():
 d=get('/api/shadow/report');a=d['automatedResearch']
 return {'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'health':get('/api/health'),'config':a['config'],'research':{k:a.get(k) for k in ['activeJob','nextWindow','leaseOwned','error','startupChecks']},'pilotErrors':d['pilotIntegrityErrors'],'exact':d.get('exactOptimizer'),'exactError':d.get('exactOptimizerError'),'service':subprocess.check_output(['systemctl','--user','show','courtside.service','-p','MainPID','-p','NRestarts','-p','ActiveState'],text=True)}
def payloads(file,table):
 with sqlite3.connect('file:'+str(ROOT/file)+'?mode=ro',uri=True) as db:return {k:hashlib.sha256(p.encode()).hexdigest() for k,p in db.execute('SELECT id,payload FROM '+table)}
assert hashes(before)==before,'Production drift; do not overwrite'
assert {p for p in after if after[p]!=before.get(p)}==new|roots|web
stage=[p for p in after if p.startswith('web/')]+list(new|roots);assert hashes(stage,STAGE)=={p:after[p] for p in stage}
assert not BACK.exists() and all(not (ROOT/p).exists() for p in new)
pre=state();a=pre['research'];assert pre['health']['ok'] and a['activeJob'] is None and a['error'] is None and a['leaseOwned'],'Research busy or unavailable'
assert (datetime.datetime.fromisoformat(a['nextWindow'])-datetime.datetime.now(datetime.timezone.utc)).total_seconds()>120,'Too close to research window'
forecasts=payloads('data/shadow_forecasts.sqlite3','forecasts');bets=payloads('data/bets.sqlite3','bets')
BACK.mkdir();(BACK/'before-state.json').write_text(json.dumps(pre));(BACK/'before-hashes.json').write_text(json.dumps(before));(BACK/'release-hashes.json').write_text(json.dumps(after));(BACK/'forecast-payload-hashes.json').write_text(json.dumps(forecasts));(BACK/'bet-payload-hashes.json').write_text(json.dumps(bets))
for p in roots:shutil.copy2(ROOT/p,BACK/p)
libc=ctypes.CDLL(None,use_errno=True);swapped=False;installed=[]
try:
 subprocess.run(['systemctl','--user','stop','courtside.service'],check=True)
 if libc.renameat2(-100,os.fsencode(ROOT/'web'),-100,os.fsencode(STAGE/'web'),2):raise OSError(ctypes.get_errno(),'Web exchange failed')
 swapped=True;(STAGE/'web').rename(BACK/'web')
 for p in sorted(new|roots):
  (ROOT/p).parent.mkdir(parents=True,exist_ok=True);os.replace(STAGE/p,ROOT/p);installed.append(p)
 assert hashes(after)==after
 subprocess.run(['systemctl','--user','start','courtside.service'],check=True)
 post=None;deadline=time.monotonic()+55
 while time.monotonic()<deadline:
  try:
   d=state()
   if d['health']['ok'] and d['research']['leaseOwned'] and d['research']['error'] is None and d['exact'] is not None and d['exact']['modelError'] is None:post=d;break
  except Exception:pass
  time.sleep(.5)
 assert post,'New service did not recover';assert post['config']==pre['config'];assert post['research']['startupChecks']==pre['research']['startupChecks'];assert post['pilotErrors']==pre['pilotErrors'];assert post['exact']['artifactSha256']==after['models/minutes-role-v1.json'];assert post['exact']['snapshots']==0,'Unexpected pre-existing exact captures'
 current=payloads('data/shadow_forecasts.sqlite3','forecasts');assert all(current.get(k)==v for k,v in forecasts.items()),'Old forecast payload changed'
 current=payloads('data/bets.sqlite3','bets');assert all(current.get(k)==v for k,v in bets.items()),'Existing bet payload changed'
 (BACK/'after-state.json').write_text(json.dumps(post))
 print(json.dumps({'deployed':True,'changedFiles':sorted(new|roots|web),'frozenForecastsUnchanged':len(forecasts),'existingBetPayloadsUnchanged':len(bets),'frozenModelsAndResearchConfigUnchanged':True,'before':pre,'after':post,'rollback':str(BACK)}))
except Exception:
 subprocess.run(['systemctl','--user','stop','courtside.service'],check=False)
 if swapped:
  if libc.renameat2(-100,os.fsencode(ROOT/'web'),-100,os.fsencode(BACK/'web'),2):raise OSError(ctypes.get_errno(),'Rollback exchange failed')
 for p in roots:shutil.copy2(BACK/p,ROOT/p)
 for p in installed:
  if p in new:
   dest=BACK/'failed-new'/p;dest.parent.mkdir(parents=True,exist_ok=True);(ROOT/p).rename(dest)
 subprocess.run(['systemctl','--user','start','courtside.service'],check=False)
 raise
