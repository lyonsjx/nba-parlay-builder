from pathlib import Path
import sqlite3,json,hashlib,subprocess
assert subprocess.run(["systemctl","--user","is-active","--quiet","courtside.service"]).returncode!=0,"Stop the Linux service before restoring databases"
root=Path('/home/lyonsjx/apps/courtside');incoming=Path('/home/lyonsjx/backups/courtside/migration-final');manifest=json.loads((incoming/'manifest.json').read_text());checks={}
for name,expected in manifest['databases'].items():
 src=sqlite3.connect(f'file:{incoming/name}?mode=ro',uri=True);dest=sqlite3.connect(root/'data'/name)
 try:
  assert src.execute('PRAGMA integrity_check').fetchall()==[('ok',)];src.backup(dest)
  assert dest.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
  actual={}
  for table,entry in expected['tables'].items():
   rows=list(dest.execute('SELECT * FROM "'+table.replace('"','""')+'"'));d=hashlib.sha256()
   for row in sorted(map(repr,rows)):d.update(row.encode());d.update(b'\n')
   assert len(rows)==entry['rows'] and d.hexdigest()==entry['sha256'],(name,table)
   actual[table]=len(rows)
  checks[name]=actual
 finally:dest.close();src.close()
(root/'reports/hoxbox-migration/final-database-verification.json').write_text(json.dumps({'status':'VERIFIED','allTablesExactBeforeActivation':True,'databases':checks},indent=2)+'\n')
print(json.dumps(checks))
# Runtime path change only; numerical and research policy configuration unchanged.
import sys
sys.path.insert(0,str(root))
from shadow_forecasts import ShadowStore
from research_state import ResearchState
state=ResearchState(ShadowStore(root/'data/shadow_forecasts.sqlite3'));old=state.settings()['config'];new={**old,'nodePath':'/home/lyonsjx/.local/lib/node-v26.0.0-linux-x64/bin/node'}
state.configure(new,enabled=False,verified=True)
assert {k:v for k,v in state.settings()['config'].items() if k!='nodePath'}=={k:v for k,v in old.items() if k!='nodePath'}
(root/'reports/hoxbox-migration/runtime-config-change.json').write_text(json.dumps({'status':'VERIFIED','onlyChangedSetting':'nodePath','from':old['nodePath'],'to':new['nodePath'],'collectionEnabled':False},indent=2)+'\n')
