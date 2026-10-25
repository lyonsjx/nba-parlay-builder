from pathlib import Path
import json,hashlib,ctypes,os,urllib.request,subprocess,datetime
ROOT=Path('/home/lyonsjx/apps/courtside');STAGE=ROOT/'.schedule-bets-stage-20261023';BACK=ROOT/'.schedule-bets-rollback-20261023'
before=json.loads((STAGE/'before-hashes.json').read_text());after=json.loads((STAGE/'release-hashes.json').read_text())
def hashes(base):
 return {str(p.relative_to(base)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((base/'web').rglob('*')) if p.is_file()}
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=20) as r:return json.load(r)
def state():
 a=get('/api/shadow/report')['automatedResearch']
 return {'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'health':get('/api/health'),'research':{k:a.get(k) for k in ['config','activeJob','error','leaseOwned']},'service':subprocess.check_output(['systemctl','--user','show','courtside.service','-p','MainPID','-p','NRestarts','-p','ActiveState'],text=True)}
assert hashes(ROOT)==before,'Production source drift; do not overwrite'
assert hashes(STAGE)==after,'Staged sources differ from tested release'
assert {p for p in after if after[p]!=before.get(p)}=={'web/app.js','web/points.js','web/bet-log.js','web/style.css'}
assert not BACK.exists(),'Rollback directory already exists'
pre=state();assert pre['health']['ok'] and pre['research']['error'] is None
BACK.mkdir();(BACK/'before-state.json').write_text(json.dumps(pre));(BACK/'before-hashes.json').write_text(json.dumps(before))
libc=ctypes.CDLL(None,use_errno=True)
if libc.renameat2(-100,os.fsencode(ROOT/'web'),-100,os.fsencode(STAGE/'web'),2):raise OSError(ctypes.get_errno(),'Atomic exchange failed')
(STAGE/'web').rename(BACK/'web')
try:
 assert hashes(ROOT)==after,'Installed release hash mismatch'
 post=state();assert post['health']['ok'];assert post['service']==pre['service'],'Service unexpectedly changed';assert post['research']['config']==pre['research']['config'],'Research config changed'
 (BACK/'after-state.json').write_text(json.dumps(post));(BACK/'release-hashes.json').write_text(json.dumps(after))
 print(json.dumps({'deployed':True,'changed':['web/app.js','web/points.js','web/bet-log.js','web/style.css'],'serviceRestarted':False,'productionJournalWrites':False,'before':pre,'after':post,'rollback':str(BACK)}))
except Exception:
 if libc.renameat2(-100,os.fsencode(ROOT/'web'),-100,os.fsencode(BACK/'web'),2):raise OSError(ctypes.get_errno(),'Rollback exchange failed')
 raise
