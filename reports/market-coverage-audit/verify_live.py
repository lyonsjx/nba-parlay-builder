"""Read-only post-release health, source and preservation checks on hoxbox."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,sqlite3,subprocess,urllib.request
root=Path('/home/lyonsjx/apps/courtside');plan=json.loads(Path('/tmp/deployment-plan.json').read_text())
def get(path,timeout=20):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=timeout) as response:return json.load(response)
want={**plan['expectedRuntime'],**plan['newHashes']};hashes={p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in want};assert hashes==want
research=get('/api/shadow/research');bets=get('/api/bets');coverage={}
for game in ('0022600104','0022600106'):
 for book in ('fanduel','bet365'):coverage[game+':'+book]=get('/api/market-coverage?game='+game+'&book='+book)
dbs={}
for p in (root/'data').glob('*.sqlite3'):
 with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=10) as db:dbs[p.name]=db.execute('PRAGMA quick_check').fetchone()[0]
journal={}
p=root/'data/market_coverage.sqlite3'
if p.exists():
 with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=5) as db:
  journal={'counts':{t:db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('snapshots','latest','anomalies','retry_results')},'anomalies':[json.loads(r[0]) for r in db.execute('SELECT payload FROM anomalies ORDER BY at')],'retryResults':[json.loads(r[0]) for r in db.execute('SELECT payload FROM retry_results ORDER BY at')]}
result={'at':datetime.now(timezone.utc).isoformat(),'runtimeFilesVerified':len(want),'runtimeMismatches':[],'runtimeHashes':hashes,'service':{k:subprocess.check_output(['systemctl','--user','show','courtside.service','-p',k,'--value'],text=True).strip() for k in ('MainPID','ActiveState','NRestarts')},'research':{k:research.get(k) for k in ('status','error','activeJob','nextWindow','leaseOwned')},'wagerSettlement':bets.get('check'),'postgameTimer':subprocess.check_output(['systemctl','--user','is-active','courtside-postgame.timer'],text=True).strip(),'databaseIntegrity':dbs,'coverage':coverage,'journal':journal}
assert result['service']['ActiveState']=='active' and result['research']['leaseOwned'] and not result['research']['error'];assert all(x=='ok' for x in dbs.values())
print(json.dumps(result))
