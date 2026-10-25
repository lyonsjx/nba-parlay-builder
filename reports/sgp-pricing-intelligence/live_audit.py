"""Read-only live prefix audit. `before` creates only its audit JSON file."""
from pathlib import Path
import sqlite3,hashlib,json,sys
from datetime import datetime,timezone
root=Path('/home/lyonsjx/apps/courtside');mode=sys.argv[1];audit=Path(sys.argv[2]);spec=json.loads(sys.stdin.read()) if mode=='before' else json.loads(audit.read_text())
checks={}
for rel,want in spec['expectedRuntime'].items():
 p=root/rel;got=hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
 if mode=='before' and got!=want:raise SystemExit('Unexpected preexisting runtime hash: '+rel)
 checks[rel]=got
mapping=[('bets.sqlite3','bets','id'),('shadow_forecasts.sqlite3','forecasts','id'),('shadow_forecasts.sqlite3','quotes','id'),('exact_shadow.sqlite3','forecasts','id'),('exact_shadow.sqlite3','quotes','id'),('forecasts.sqlite3','forecasts','id'),('forecasts.sqlite3','model_registry','version_key'),('sgp_compatibility.sqlite3','observations','id')]
records={}
for name,table,key in mapping:
 p=root/'data'/name
 if not p.exists():continue
 with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=10) as db:
  if not db.execute('SELECT 1 FROM sqlite_master WHERE name=?',(table,)).fetchone():continue
  label=name+':'+table;top=db.execute('SELECT max(rowid) FROM '+table).fetchone()[0] or 0
  limit=top if mode=='before' else spec['tables'][label]['maxRowid']
  h=hashlib.sha256();n=0
  columns=[r[1] for r in db.execute('PRAGMA table_info('+table+')')];expression=key+',payload' if 'payload' in columns else '*'
  for row in db.execute('SELECT '+expression+' FROM '+table+' WHERE rowid<=? ORDER BY rowid',(limit,)):
   h.update(json.dumps(row,separators=(',',':')).encode());n+=1
  records[label]={'maxRowid':limit,'rows':n,'payloadPrefixSha256':h.hexdigest(),'currentMaxRowid':top}
  if mode=='after' and (records[label]['rows']!=spec['tables'][label]['rows'] or records[label]['payloadPrefixSha256']!=spec['tables'][label]['payloadPrefixSha256']):raise SystemExit('Existing payload changed: '+label)
result={'checkedAt':datetime.now(timezone.utc).isoformat(),'tables':records,'runtimeHashes':checks,'settlementStates':'Normal background state/settlement columns are excluded from immutable-payload hashes.'}
if mode=='before':
 result['expectedRuntime']=spec['expectedRuntime'];audit.parent.mkdir(parents=True,exist_ok=True)
 if audit.exists():raise SystemExit('Audit already exists')
 audit.write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result))
