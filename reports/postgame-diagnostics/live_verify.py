from pathlib import Path
from datetime import datetime,timezone
import json,subprocess,urllib.request,sqlite3
root=Path('/home/lyonsjx/apps/courtside')
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=40) as r:return json.load(r)
def props(unit,names):return {k:subprocess.check_output(['systemctl','--user','show',unit,'-p',k,'--value'],text=True).strip() for k in names}
a=get('/api/bets');b=get('/api/shadow/report');r=b.get('automatedResearch') or get('/api/shadow/research');w=get('/postgame-data/worker-status.json');s=get('/postgame-data/summary.json')
with sqlite3.connect((root/'data/postgame_diagnostics.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5) as db:
 tables={table:db.execute('SELECT count(*) FROM '+table).fetchone()[0] for table in ('pg_latest','pg_revisions','pg_inventory','pg_queue','pg_reports','pg_failures')}
result={'checkedAt':datetime.now(timezone.utc).isoformat(),'service':props('courtside.service',['MainPID','NRestarts','ActiveState','ActiveEnterTimestamp']),'timer':props('courtside-postgame.timer',['ActiveState','UnitFileState','NextElapseUSecMonotonic']),'job':props('courtside-postgame.service',['ExecMainStatus','CPUQuotaPerSecUSec','MemoryMax','Nice']),'wagerSettlement':a.get('check'),'shadowSettlement':b.get('settlementService'),'exactOptimizerError':b.get('exactOptimizerError'),'modelIntegrityError':b.get('modelIntegrityError'),'pilotIntegrityErrors':b.get('pilotIntegrityErrors'),'research':{k:r.get(k) for k in ('status','error','activeJob','nextWindow','leaseOwned','lastCompletedRun')},'worker':w,'derivedTables':tables,'summary':{k:{x:v[x] for x in ('tickets','settledTickets','wins','losses','nearMissOne','nearMissTwo')} for k,v in s['kinds'].items()},'implementationSha256':s['implementationSha256'],'existingSourceDatabasesOpenedReadOnly':True}
print(json.dumps(result,indent=2))
