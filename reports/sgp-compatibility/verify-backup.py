from pathlib import Path
import json,sqlite3,subprocess,datetime,hashlib,urllib.request
subprocess.run(['systemctl','--user','start','courtside-backup.service'],check=True,timeout=55)
root=Path('/home/lyonsjx/backups/courtside');latest=max((p for p in root.glob('daily-*') if (p/'COMPLETE').exists()),key=lambda p:p.name)
manifest=json.loads((latest/'manifest.json').read_text());item=manifest['databases']['sgp_compatibility.sqlite3'];assert item['integrity']=='ok'
with sqlite3.connect('file:'+str(latest/'sgp_compatibility.sqlite3')+'?mode=ro',uri=True) as db:
 assert db.execute('PRAGMA user_version').fetchone()[0]==1
 assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
 count=db.execute('SELECT count(*) FROM observations').fetchone()[0]
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'verified','backup':str(latest),'newCompatibilityDatabaseIncluded':True,'schemaVersion':1,'integrity':'ok','observations':count,'databases':list(manifest['databases']),'sourceRollback':'/home/lyonsjx/apps/courtside/.sgp-compatibility-rollback-20261023','sourceRuntimeMatches':all(hashlib.sha256((Path('/home/lyonsjx/apps/courtside')/p).read_bytes()).hexdigest()==h for p,h in json.loads(Path('/home/lyonsjx/apps/courtside/.sgp-compatibility-stage-20261023/reports/sgp-compatibility/release-runtime.json').read_text()).items())}))
