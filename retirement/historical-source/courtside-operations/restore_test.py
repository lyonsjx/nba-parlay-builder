from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib,json,sqlite3,sys
from verify_backup import verify
ROOT=Path('/home/lyonsjx/apps/courtside');OUT=ROOT/'reports/hoxbox-migration/unattended-audit'
backups=sorted(p for p in Path('/home/lyonsjx/backups/courtside').glob('daily-*') if (p/'COMPLETE').exists());source=backups[-1];checked=verify(source);manifest=json.loads((source/'manifest.json').read_text());restored={}
with TemporaryDirectory(prefix='courtside-restore-test-',dir='/dev/shm') as folder:
 for name in manifest['databases']:
  original=hashlib.sha256((source/name).read_bytes()).hexdigest();a=sqlite3.connect('file:'+str(source/name)+'?mode=ro&immutable=1',uri=True);b=sqlite3.connect(Path(folder)/name)
  try:
   a.backup(b);assert b.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
   tables={n:b.execute('SELECT count(*) FROM "'+n.replace('"','""')+'"').fetchone()[0] for (n,) in b.execute("SELECT name FROM sqlite_master WHERE type='table'")};assert tables==manifest['databases'][name]['tables'];restored[name]=tables
  finally:b.close();a.close()
  assert hashlib.sha256((source/name).read_bytes()).hexdigest()==original
 sys.path.insert(0,str(ROOT));from shadow_pilot import ProspectiveModels
 m=ProspectiveModels(original_path=source/'artifacts/reports/joint-probability-2025-26/historical-dependency-v1.json',expanded_path=source/'artifacts/reports/joint-probability-expanded/historical-dependency-expanded-v1.json');assert not m.errors,m.errors
result={'status':'VERIFIED','backup':str(source),'restoredInto':'TemporaryDirectory on /dev/shm; cleaned after test','originalBackupUnchanged':True,'productionWrites':0,'databases':restored,'restoredFrozenModelsLoad':True,'fullIntegrityChecks':True}
(OUT/'restore-test.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
