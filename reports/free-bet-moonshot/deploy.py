"""Guarded private-host release. No data, feed-account, or research-config writes."""
from pathlib import Path
import json,hashlib,subprocess,urllib.request,time,datetime,ctypes,os,shutil
ROOT=Path('/home/lyonsjx/apps/courtside');STAGE=ROOT/'.moonshot-stage-20261023';BACK=ROOT/'.moonshot-rollback-20261023'
BEFORE=json.loads((STAGE/'before-hashes.json').read_text());AFTER=json.loads((STAGE/'release-hashes.json').read_text())
def hashes(names,base=ROOT):return {p:hashlib.sha256((base/p).read_bytes()).hexdigest() for p in names}
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=20) as r:return json.load(r)
def state():
 r=get('/api/shadow/report')['automatedResearch']
 return {'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'health':get('/api/health'),'research':{k:r.get(k) for k in ('status','error','nextWindow','activeJob','leaseOwned','startupChecks')},'config':r['config'],'service':subprocess.check_output(['systemctl','--user','show','courtside.service','-p','MainPID','-p','NRestarts','-p','ActiveState'],text=True)}
assert hashes(BEFORE)==BEFORE,'Production source drift; do not overwrite'
changed={p for p,h in AFTER.items() if BEFORE.get(p)!=h}
allowed={'parlay_service.py','betlog.py','bet_funding.py','web/exact-optimizer.mjs','web/parlay-lab.js','web/points.js','web/index.html','web/exact-lab.css','web/ticket-funding.mjs','web/bet-log.js','web/shadow-client.js'}
assert changed==allowed,changed
staged=[p for p in AFTER if p.startswith('web/')]+['parlay_service.py','betlog.py','bet_funding.py']
assert hashes(staged,STAGE)=={p:AFTER[p] for p in staged},'Staged release differs from tested sources'
assert not BACK.exists(),'Rollback directory already exists'
before=state();r=before['research'];assert r['activeJob'] is None and r['error'] is None and r['leaseOwned'],'Research is busy or unavailable'
assert (datetime.datetime.fromisoformat(r['nextWindow'])-datetime.datetime.now(datetime.timezone.utc)).total_seconds()>120,'Too close to research window'
BACK.mkdir()
for name in ('parlay_service.py','betlog.py'):
 shutil.copy2(ROOT/name,BACK/name)
assert not (ROOT/'bet_funding.py').exists()
(BACK/'before-hashes.json').write_text(json.dumps(BEFORE));(BACK/'release-hashes.json').write_text(json.dumps(AFTER));(BACK/'before-state.json').write_text(json.dumps(before))
swapped=False;stopped=False
try:
 subprocess.run(['systemctl','--user','stop','courtside.service'],check=True);stopped=True
 libc=ctypes.CDLL(None,use_errno=True)
 if libc.renameat2(-100,os.fsencode(ROOT/'web'),-100,os.fsencode(STAGE/'web'),2):raise OSError(ctypes.get_errno(),'Atomic web exchange failed')
 swapped=True;(STAGE/'web').rename(BACK/'web');os.replace(STAGE/'parlay_service.py',ROOT/'parlay_service.py');os.replace(STAGE/'betlog.py',ROOT/'betlog.py');os.replace(STAGE/'bet_funding.py',ROOT/'bet_funding.py')
 assert hashes(AFTER)==AFTER,'Installed release hash mismatch'
 subprocess.run(['systemctl','--user','start','courtside.service'],check=True)
 after=None;deadline=time.monotonic()+50
 while time.monotonic()<deadline:
  try:
   v=state()
   if v['health']['ok'] and v['research']['leaseOwned'] and v['research']['error'] is None:after=v;break
  except Exception:pass
  time.sleep(.5)
 assert after,'Service did not recover'
 assert after['config']==before['config'],'Research configuration changed'
 assert after['research']['startupChecks']==before['research']['startupChecks'],'Frozen research checks changed'
 (BACK/'after-state.json').write_text(json.dumps(after))
 print(json.dumps({'status':'deployed','before':before,'after':after,'changedFiles':sorted(changed),'sourceHashes':AFTER,'rollback':str(BACK),'oldInteractiveJobsCleared':True}))
except Exception:
 if swapped:
  (ROOT/'web').rename(ROOT/'.moonshot-failed-web-20261023');(BACK/'web').rename(ROOT/'web');shutil.copy2(BACK/'parlay_service.py',ROOT/'parlay_service.py');shutil.copy2(BACK/'betlog.py',ROOT/'betlog.py')
  if (ROOT/'bet_funding.py').exists():(ROOT/'bet_funding.py').unlink()
 if stopped:subprocess.run(['systemctl','--user','restart','courtside.service'],check=True)
 raise
