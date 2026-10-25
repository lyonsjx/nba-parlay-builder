"""Restore the prior release only if production still matches this release."""
from pathlib import Path
import json,hashlib,subprocess,urllib.request,shutil,datetime,time
ROOT=Path('/home/lyonsjx/apps/courtside');BACK=ROOT/'.moonshot-rollback-20261023';HOLD=ROOT/'.moonshot-withdrawn-web-20261023'
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=20) as r:return json.load(r)
after=json.loads((BACK/'release-hashes.json').read_text());before=json.loads((BACK/'before-hashes.json').read_text())
assert all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in after.items()),'Source drift; do not overwrite'
r=get('/api/shadow/report')['automatedResearch'];assert r['activeJob'] is None and r['error'] is None and r['leaseOwned']
assert (datetime.datetime.fromisoformat(r['nextWindow'])-datetime.datetime.now(datetime.timezone.utc)).total_seconds()>120
assert not HOLD.exists()
subprocess.run(['systemctl','--user','stop','courtside.service'],check=True)
(ROOT/'web').rename(HOLD);(BACK/'web').rename(ROOT/'web');shutil.copy2(BACK/'parlay_service.py',ROOT/'parlay_service.py');shutil.copy2(BACK/'betlog.py',ROOT/'betlog.py')
(ROOT/'bet_funding.py').unlink()
assert all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in before.items())
subprocess.run(['systemctl','--user','start','courtside.service'],check=True)
for _ in range(50):
 try:
  if get('/api/health')['ok']:print('Prior code restored; data and research configuration retained');break
 except Exception:pass
 time.sleep(.5)
else:raise RuntimeError('Prior code restored, health did not recover')
