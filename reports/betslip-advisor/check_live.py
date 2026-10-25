"""Read-only deployment/collection check; never serialize feed credentials."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,sqlite3,subprocess,urllib.request
ROOT=Path('/home/lyonsjx/apps/courtside')
def get(p):
 with urllib.request.urlopen('http://127.0.0.1:8766'+p,timeout=30) as r:return json.load(r)
s=get('/api/shadow/research');bets=get('/api/bets');plan=json.loads(Path('/tmp/release-plan.json').read_text());want={**plan['expectedRuntime'],**plan['newHashes']}
patch=Path('/tmp/advisor-final-patch.json')
if patch.exists():
 d=json.loads(patch.read_text());want[d['path']]=d['newHash']
files={k:hashlib.sha256((ROOT/k).read_bytes()).hexdigest()==v for k,v in want.items()}
recent=[{k:r.get(k) for k in ('id','book','status','created_at','started_at','finished_at','error')} for r in s.get('recent',[])[:6]]
with sqlite3.connect((ROOT/'data/betslip_advisor.sqlite3').as_uri()+'?mode=ro',uri=True) as db:counts={t:db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('advisor_analyses','advisor_interactions')}
print(json.dumps({'checkedAt':datetime.now(timezone.utc).isoformat(),'research':{k:s.get(k) for k in ('status','error','activeJob','nextWindow','leaseOwned','lastCompletedRun')},'recent':recent,'settlement':bets.get('check'),'filesChecked':len(files),'allFilesMatch':all(files.values()),'mismatches':[k for k,v in files.items() if not v],'advisorJournalCounts':counts,'postgameTimer':subprocess.check_output(['systemctl','--user','is-active','courtside-postgame.timer'],text=True).strip(),'service':{k:subprocess.check_output(['systemctl','--user','show','courtside.service','-p',k,'--value'],text=True).strip() for k in ('MainPID','ActiveState','NRestarts')}}))
