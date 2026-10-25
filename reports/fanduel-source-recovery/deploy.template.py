from pathlib import Path
import json,hashlib,subprocess,urllib.request,ctypes,os,shutil,time,datetime
ROOT=Path('/home/lyonsjx/apps/courtside');STAGE=ROOT/'.fanline-stage-20261023';BACK=ROOT/'.fanline-rollback-20261023';ENV=Path('/home/lyonsjx/.config/courtside/odds.env');ENVBACK=ENV.with_name('odds.env.before-fanline-20261023')
PRE=__PRE__
EXPECTED=__EXPECTED__
NAMES=['server.py','parlay_service.py','points_feed.py','fanline_feed.py']
def hashes(paths,base=ROOT):return {p:hashlib.sha256((base/p).read_bytes()).hexdigest() for p in paths}
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=25) as r:return json.load(r)
def state():
 r=get('/api/shadow/report')['automatedResearch']
 return {'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'service':subprocess.check_output(['systemctl','--user','show','courtside.service','-p','MainPID','-p','NRestarts','-p','ActiveState'],text=True),'health':get('/api/health'),'research':{k:r.get(k) for k in ['status','error','nextWindow','activeJob','leaseOwned','startupChecks']},'config':r['config'],'bets':len(get('/api/bets')['bets'])}
assert hashes(PRE['sources'])==PRE['sources'],'Production source drift'
parts=NAMES+[p for p in EXPECTED if p.startswith('web/')]
assert hashes(parts,STAGE)=={p:EXPECTED[p] for p in parts},'Staged source differs from tested release'
assert not BACK.exists() and not ENVBACK.exists(),'Rollback path exists'
before=state();assert before['research']['activeJob'] is None and before['research']['error'] is None and before['research']['leaseOwned'],'Research is busy or unavailable'
assert before['config']==PRE['research']['config']
assert (datetime.datetime.fromisoformat(before['research']['nextWindow'])-datetime.datetime.now(datetime.timezone.utc)).total_seconds()>120,'Too close to a research window'
assert not (ROOT/'fanline_feed.py').exists()
BACK.mkdir();shutil.copy2(ENV,ENVBACK);ENVBACK.chmod(0o600)
for name in NAMES[:-1]:shutil.copy2(ROOT/name,BACK/name)
(BACK/'pre-hashes.json').write_text(json.dumps(PRE['sources']));(BACK/'release-hashes.json').write_text(json.dumps(EXPECTED))
changed=False;stopped=False;begin=time.monotonic()
try:
 subprocess.run(['systemctl','--user','stop','courtside.service'],check=True);stopped=True
 libc=ctypes.CDLL(None,use_errno=True);rc=libc.renameat2(-100,os.fsencode(ROOT/'web'),-100,os.fsencode(STAGE/'web'),2)
 if rc:raise OSError(ctypes.get_errno(),'Atomic web exchange failed')
 (STAGE/'web').rename(BACK/'web');changed=True
 for name in NAMES:os.replace(STAGE/name,ROOT/name)
 lines=ENV.read_text().splitlines();assert any(l.startswith('FANLINEWIRE_API_KEY=') for l in lines)
 lines=[l for l in lines if not l.startswith('FANDUEL_ODDS_SOURCE=')]+['FANDUEL_ODDS_SOURCE=fanlinewire']
 temp=ENV.with_suffix('.tmp');temp.write_text('\n'.join(lines)+'\n');temp.chmod(0o600);os.replace(temp,ENV)
 # Count the three authenticated diagnostic market requests already made.
 cache=ROOT/'.cache/fanlinewire';assert not (cache/'usage.json').exists();cache.mkdir(parents=True,exist_ok=True)
 key=next(l.split('=',1)[1].strip() for l in lines if l.startswith('FANLINEWIRE_API_KEY='));key_id=hashlib.sha256(key.encode()).hexdigest()[:16]
 probe=ROOT/'.fanline-all-probe-20261023.json';fetched=probe.stat().st_mtime;at=datetime.datetime.fromtimestamp(fetched,datetime.timezone.utc)
 (cache/'board.json').write_text(json.dumps({'data':json.loads(probe.read_text()),'fetchedEpoch':fetched,'fetchedAt':at.isoformat(),'keyId':key_id}))
 (cache/'usage.json').write_text(json.dumps({'day':at.date().isoformat(),'keyId':key_id,'requests':3,'minute':[]}))
 assert hashes(EXPECTED)==EXPECTED
 subprocess.run(['systemctl','--user','start','courtside.service'],check=True)
 after=None;deadline=time.monotonic()+50
 while time.monotonic()<deadline:
  try:
   candidate=state()
   if candidate['health']['ok'] and candidate['research']['leaseOwned'] and candidate['research']['error'] is None:after=candidate;break
  except Exception:pass
  time.sleep(.5)
 assert after,'Service did not recover'
 assert after['config']==before['config'] and after['research']['startupChecks']==before['research']['startupChecks'],'Research settings or frozen math changed'
 sources=get('/api/players')['sportsbooks'];assert 'FanLine Wire' in next(s['source'] for s in sources if s['key']=='fanduel')
 print(json.dumps({'status':'deployed','before':before,'after':after,'elapsedDeploymentSeconds':time.monotonic()-begin,'controlledRestarts':1,'sourceHashes':EXPECTED,'rollback':str(BACK),'provider':'FanLine Wire','initialAppRequests':3,'credentialsInReport':False}))
except Exception:
 if changed:
  (ROOT/'web').rename(ROOT/'.fanline-failed-web-20261023');(BACK/'web').rename(ROOT/'web')
  for name in NAMES[:-1]:shutil.copy2(BACK/name,ROOT/name)
  if (ROOT/'fanline_feed.py').exists():(ROOT/'fanline_feed.py').unlink()
 shutil.copy2(ENVBACK,ENV)
 if stopped:subprocess.run(['systemctl','--user','restart','courtside.service'],check=True)
 raise
