"""Run on hoxbox only after staged tests; idle-window guarded, with source rollback."""
from pathlib import Path
import hashlib,json,subprocess,urllib.request,datetime,time,ctypes,os,shutil,sqlite3
ROOT=Path('/home/lyonsjx/apps/courtside');STAGE=ROOT/'.model-health-stage-20261023';BACK=ROOT/'.model-health-rollback-20261023'
before=json.loads((STAGE/'reports/model-health/before-runtime.json').read_text());after=json.loads((STAGE/'reports/model-health/release-runtime.json').read_text())
new=set(after)-set(before);changes={p for p in after if after[p]!=before.get(p)};roots={p for p in changes if not p.startswith('web/')}
def hashes(names,base=ROOT):return {p:hashlib.sha256((base/p).read_bytes()).hexdigest() for p in names}
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=30) as r:return json.load(r)
def state():
 d=get('/api/shadow/report');a=d['automatedResearch']
 return {'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'health':get('/api/health'),'config':a['config'],'research':{k:a.get(k) for k in ['activeJob','nextWindow','leaseOwned','error','startupChecks']},'pilotErrors':d['pilotIntegrityErrors'],'modelIntegrityError':d['modelIntegrityError'],'settlement':d.get('settlementService'),'exact':d.get('exactOptimizer'),'exactError':d.get('exactOptimizerError'),'service':subprocess.check_output(['systemctl','--user','show','courtside.service','-p','MainPID','-p','NRestarts','-p','ActiveState'],text=True)}
def queued():
 with sqlite3.connect('file:'+str(ROOT/'data/shadow_forecasts.sqlite3')+'?mode=ro',uri=True) as db:return db.execute("SELECT count(*) FROM research_runs WHERE status IN ('planned','retry') AND (next_retry IS NULL OR next_retry<=?)",(datetime.datetime.now(datetime.timezone.utc).isoformat(),)).fetchone()[0]
def payloads(name,table):
 with sqlite3.connect('file:'+str(ROOT/'data'/name)+'?mode=ro',uri=True) as db:return {k:hashlib.sha256(p.encode()).hexdigest() for k,p in db.execute('SELECT id,'+('snapshot_json' if name=='forecasts.sqlite3' else 'payload')+' FROM '+table)}
assert hashes(before)==before,'Production source drift; refusing overwrite'
assert hashes(after,STAGE)==after,'Staged release hash mismatch'
assert all(not (ROOT/p).exists() for p in new) and not BACK.exists(),'Release already exists; inspect before retry'
pre=state();a=pre['research'];assert pre['health']['ok'] and a['activeJob'] is None and a['error'] is None and a['leaseOwned'],'Research busy or unhealthy; retry after it finishes'
assert queued()==0,'Queued research collection remains; retry after the batch drains'
assert a['nextWindow'] is None or (datetime.datetime.fromisoformat(a['nextWindow'])-datetime.datetime.now(datetime.timezone.utc)).total_seconds()>120,'Too close to a research collection window'
subprocess.run(['systemctl','--user','start','courtside-backup.service'],check=True,timeout=55)
# Recheck after backup. Do not interrupt a scanner that started meanwhile.
a=state()['research'];assert queued()==0 and a['activeJob'] is None and (a['nextWindow'] is None or (datetime.datetime.fromisoformat(a['nextWindow'])-datetime.datetime.now(datetime.timezone.utc)).total_seconds()>120),'Research became busy during backup'
archives={name:payloads(name,'bets' if name=='bets.sqlite3' else 'forecasts') for name in ['shadow_forecasts.sqlite3','bets.sqlite3','exact_shadow.sqlite3','forecasts.sqlite3']}
BACK.mkdir();(BACK/'before-state.json').write_text(json.dumps(pre));(BACK/'before-runtime.json').write_text(json.dumps(before));(BACK/'release-runtime.json').write_text(json.dumps(after));(BACK/'archive-payload-hashes.json').write_text(json.dumps(archives))
for p in roots-new:
 (BACK/p).parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/p,BACK/p)
libc=ctypes.CDLL(None,use_errno=True);swapped=False;installed=[]
try:
 subprocess.run(['systemctl','--user','stop','courtside.service'],check=True,timeout=55)
 if libc.renameat2(-100,os.fsencode(ROOT/'web'),-100,os.fsencode(STAGE/'web'),2):raise OSError(ctypes.get_errno(),'Web directory exchange failed')
 swapped=True;(STAGE/'web').rename(BACK/'web')
 for p in sorted(roots):os.replace(STAGE/p,ROOT/p);installed.append(p)
 assert hashes(after)==after
 subprocess.run(['systemctl','--user','start','courtside.service'],check=True)
 post=None;deadline=time.monotonic()+55
 while time.monotonic()<deadline:
  try:
   d=state()
   if d['health']['ok'] and d['research']['leaseOwned'] and d['research']['error'] is None and d['exact'] and d['exact']['modelError'] is None:post=d;break
  except Exception:pass
  time.sleep(.5)
 assert post,'Service did not recover'
 assert post['config']==pre['config'];assert post['research']['startupChecks']==pre['research']['startupChecks'];assert post['pilotErrors']==pre['pilotErrors'];assert post['modelIntegrityError'] is None
 assert post['exact']['artifactSha256']==pre['exact']['artifactSha256'];assert post['exact']['snapshots']==pre['exact']['snapshots']
 preserved={}
 for name,old in archives.items():
  current=payloads(name,'bets' if name=='bets.sqlite3' else 'forecasts');assert all(current.get(k)==v for k,v in old.items()),'Existing archive payload changed: '+name;preserved[name]=len(old)
 (BACK/'after-state.json').write_text(json.dumps(post))
 print(json.dumps({'deployed':True,'changedFiles':sorted(changes),'preservedImmutablePayloads':preserved,'researchConfigAndFrozenModelsUnchanged':True,'before':pre,'after':post,'rollback':str(BACK),'databasesOverwritten':False,'plannedServiceRestarts':1}))
except Exception:
 subprocess.run(['systemctl','--user','stop','courtside.service'],check=False)
 if swapped:
  if libc.renameat2(-100,os.fsencode(ROOT/'web'),-100,os.fsencode(BACK/'web'),2):raise OSError(ctypes.get_errno(),'Rollback exchange failed')
 for p in roots-new:shutil.copy2(BACK/p,ROOT/p)
 for p in installed:
  if p in new:
   (BACK/p).parent.mkdir(parents=True,exist_ok=True);(ROOT/p).rename(BACK/p)
 subprocess.run(['systemctl','--user','start','courtside.service'],check=False)
 raise
