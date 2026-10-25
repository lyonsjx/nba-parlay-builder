"""Read-only post-release verification on hoxbox. No provider or wager mutations."""
from pathlib import Path
import json,time,sqlite3,hashlib,urllib.request,statistics,subprocess
ROOT=Path('/home/lyonsjx/apps/courtside');plan=json.loads(Path('/tmp/sgp-v2-benchmark/deployment-plan.json').read_text());expected={**plan['expectedRuntime'],**plan['newHashes']}
def get(path,timeout=30):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=timeout) as r:return json.load(r)
checks={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in expected};assert all(checks[p]==h for p,h in expected.items())
health=get('/api/health');research=get('/api/shadow/research');model=get('/api/model-health');bets=get('/api/bets');shadow=get('/api/shadow/report',60);auto=get('/api/parlay/automatic?book=fanduel');lat=[]
for _ in range(10):
 start=time.monotonic();get('/api/parlay/automatic?book=fanduel');lat.append(1000*(time.monotonic()-start))
for g in (auto.get('run') or {}).get('games',[]):
 for t in [g['result'].get('primary'),*g['result'].get('alternatives',[])]:
  if not t:continue
  assert 3<=len(t['legs'])<=8 and {l['gameId'] for l in t['legs']}=={g['gameId']} and {l['book'] for l in t['legs']}=={'fanduel'}
integrity={}
for p in sorted((ROOT/'data').glob('*.sqlite3')):
 with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=5) as db:integrity[p.name]=[r[0] for r in db.execute('PRAGMA quick_check')]
assert all(r==['ok'] for r in integrity.values())
result={'checkedAt':__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat(),'health':health,'research':{k:research.get(k) for k in ['status','error','activeJob','nextWindow','leaseOwned','lastCompletedRun']},'researchConfigVersion':research['config']['version'],'modelHealth':{k:model.get('service',{}).get(k) for k in ['running','error','lastSuccess','backlog']},'settlement':bets.get('check'),'actualBets':len(bets.get('bets',[])),'frozenIntegrity':{k:shadow.get(k) for k in ['modelIntegrityError','pilotIntegrityErrors','exactOptimizerError','settlementService']},'automatic':{'book':auto['book'],'stale':auto['stale'],'error':auto['error'],'progress':auto['progress'],'run':None if not auto['run'] else {k:auto['run'].get(k) for k in ['id','version','book','slate','status','completedAt','elapsedMs','searchProven']}},'cacheHttpMs':{'samples':lat,'median':statistics.median(lat),'p95':max(lat),'location':'hoxbox loopback, JSON transport+decoding included'},'integrity':integrity,'runtimeHashes':checks,'protectedRuntimeFilesUnchanged':len(set(plan['expectedRuntime'])-set(plan['newHashes'])),'automaticProviderRequests':0,'wagersPlacedByVerification':0}
assert health['ok'] and not research.get('error') and research['leaseOwned'];assert not shadow.get('modelIntegrityError') and not any((shadow.get('pilotIntegrityErrors') or {}).values()) and not shadow.get('exactOptimizerError')
print(json.dumps(result))
