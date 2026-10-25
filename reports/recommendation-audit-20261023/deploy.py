"""Guarded additive reporting release; immutable forecasts and frozen computation stay intact."""
from pathlib import Path
import json,hashlib,urllib.request,subprocess,datetime,time,sqlite3,ctypes,os,shutil
ROOT=Path('/home/lyonsjx/apps/courtside');STAGE=ROOT/'.recommendation-audit-stage-20261023';BACK=ROOT/'.recommendation-audit-rollback-20261023'
before=json.loads((STAGE/'before-hashes.json').read_text());after=json.loads((STAGE/'release-hashes.json').read_text())
def hashes(names,base=ROOT):return {p:hashlib.sha256((base/p).read_bytes()).hexdigest() for p in names}
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=25) as r:return json.load(r)
def state():
 d=get('/api/shadow/report');a=d['automatedResearch']
 return {'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'health':get('/api/health'),'research':{k:a.get(k) for k in ['error','activeJob','nextWindow','leaseOwned','startupChecks','config']},'audit':d.get('recommendationAudit'),'service':subprocess.check_output(['systemctl','--user','show','courtside.service','-p','MainPID','-p','NRestarts','-p','ActiveState'],text=True)}
def payloads():
 with sqlite3.connect('file:'+str(ROOT/'data/shadow_forecasts.sqlite3')+'?mode=ro',uri=True) as db:return {k:hashlib.sha256(p.encode()).hexdigest() for k,p in db.execute('SELECT id,payload FROM forecasts')}
assert hashes(before)==before,'Production source drift'
changed={p for p in after if after[p]!=before.get(p)};assert changed=={'shadow_evaluation.py','shadow_recommendation_audit.py','web/shadow-validation.html','web/shadow-validation.js','web/shadow-validation.css'},changed
staged=[p for p in after if p.startswith('web/')]+['shadow_evaluation.py','shadow_recommendation_audit.py'];assert hashes(staged,STAGE)=={p:after[p] for p in staged}
assert not BACK.exists() and not (ROOT/'shadow_recommendation_audit.py').exists()
pre=state();a=pre['research'];assert pre['health']['ok'] and a['activeJob'] is None and a['error'] is None and a['leaseOwned'],'Research busy or unhealthy'
assert (datetime.datetime.fromisoformat(a['nextWindow'])-datetime.datetime.now(datetime.timezone.utc)).total_seconds()>120,'Near research window'
immutable=payloads();BACK.mkdir();shutil.copy2(ROOT/'shadow_evaluation.py',BACK/'shadow_evaluation.py');(BACK/'before-state.json').write_text(json.dumps(pre));(BACK/'before-hashes.json').write_text(json.dumps(before));(BACK/'forecast-payload-hashes.json').write_text(json.dumps(immutable))
libc=ctypes.CDLL(None,use_errno=True);swapped=False;installed=False
try:
 subprocess.run(['systemctl','--user','stop','courtside.service'],check=True)
 if libc.renameat2(-100,os.fsencode(ROOT/'web'),-100,os.fsencode(STAGE/'web'),2):raise OSError(ctypes.get_errno(),'Web exchange failed')
 swapped=True;(STAGE/'web').rename(BACK/'web');os.replace(STAGE/'shadow_evaluation.py',ROOT/'shadow_evaluation.py');os.replace(STAGE/'shadow_recommendation_audit.py',ROOT/'shadow_recommendation_audit.py');installed=True
 assert hashes(after)==after
 subprocess.run(['systemctl','--user','start','courtside.service'],check=True)
 post=None;deadline=time.monotonic()+55
 while time.monotonic()<deadline:
  try:
   value=state()
   if value['health']['ok'] and value['research']['leaseOwned'] and value['research']['error'] is None and value['audit'] is not None:post=value;break
  except Exception:pass
  time.sleep(.5)
 assert post,'Reporting service did not recover';assert post['research']['config']==pre['research']['config'];assert post['research']['startupChecks']==pre['research']['startupChecks']
 assert post['audit']['gradablePrimary']>=82 and not post['audit']['gradingIssues']
 current=payloads();assert all(current.get(k)==v for k,v in immutable.items()),'Immutable forecast payload changed'
 (BACK/'after-state.json').write_text(json.dumps(post));(BACK/'release-hashes.json').write_text(json.dumps(after))
 print(json.dumps({'deployed':True,'changed':sorted(changed),'existingForecastPayloadsUnchanged':len(immutable),'modelAndResearchConfigUnchanged':True,'before':pre,'after':post,'rollback':str(BACK)}))
except Exception:
 subprocess.run(['systemctl','--user','stop','courtside.service'],check=False)
 if swapped:
  if libc.renameat2(-100,os.fsencode(ROOT/'web'),-100,os.fsencode(BACK/'web'),2):raise OSError(ctypes.get_errno(),'Rollback web exchange failed')
  shutil.copy2(BACK/'shadow_evaluation.py',ROOT/'shadow_evaluation.py')
 if installed:(ROOT/'shadow_recommendation_audit.py').rename(BACK/'failed-shadow_recommendation_audit.py')
 subprocess.run(['systemctl','--user','start','courtside.service'],check=False)
 raise
