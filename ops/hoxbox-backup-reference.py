"""SQLite-consistent daily backup; independent of the application and browser."""
from pathlib import Path
from datetime import datetime, timezone
import argparse, hashlib, json, os, shutil, sqlite3
p=argparse.ArgumentParser();p.add_argument('--database-dir',default='/home/lyonsjx/apps/courtside/data');p.add_argument('--destination',default='/home/lyonsjx/backups/courtside');a=p.parse_args()
os.umask(0o077);root=Path('/home/lyonsjx/apps/courtside');dest=Path(a.destination)/('daily-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ'));dest.mkdir(parents=True)
manifest={'createdAt':datetime.now(timezone.utc).isoformat(),'databases':{},'files':{}}
for source in sorted(Path(a.database_dir).glob('*.sqlite3')):
 target=dest/source.name;src=sqlite3.connect(f'file:{source}?mode=ro',uri=True,timeout=30);db=sqlite3.connect(target)
 try:
  src.backup(db);assert db.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
  tables={name:db.execute('SELECT count(*) FROM "'+name.replace('"','""')+'"').fetchone()[0] for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  manifest['databases'][source.name]={'integrity':'ok','tables':tables}
 finally:db.close();src.close()
for relative in ('reports/joint-probability-2025-26/historical-dependency-v1.json','reports/joint-probability-expanded/historical-dependency-expanded-v1.json','reports/shadow-validation/three-model-pilot/hybrid-policy.json','reports/shadow-validation/three-model-pilot/activation.json','models/minutes-role-v1.json','models/minutes-role-v1-manifest.json'):
 source=root/relative;target=dest/'artifacts'/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target);manifest['files'][relative]=hashlib.sha256(target.read_bytes()).hexdigest()
# Add model-health registry definitions and immutable daily/weekly audit files.
for relative in ['docs/model-health-models.json'] + [str(p.relative_to(root)) for pattern in ('daily-*.json','weekly-*.json') for p in (root/'reports/model-health').glob(pattern)]:
 source=root/relative
 if source.is_file():
  target=dest/'artifacts'/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target);manifest['files'][relative]=hashlib.sha256(target.read_bytes()).hexdigest()
for source in Path('/home/lyonsjx/.config/courtside').glob('*.env'):
 target=dest/'private'/source.name;target.parent.mkdir(exist_ok=True);shutil.copy2(source,target);target.chmod(0o600)
for source in Path('/home/lyonsjx/.config/systemd/user').glob('courtside*'):
 target=dest/'services'/source.name;target.parent.mkdir(exist_ok=True);shutil.copy2(source,target)
for name in ('research_control','research_configs'):
 db=sqlite3.connect(dest/'shadow_forecasts.sqlite3')
 try:manifest[name]=[dict(zip([c[0] for c in cursor.description],row)) for cursor in [db.execute('SELECT * FROM '+name)] for row in cursor]
 finally:db.close()
ops=Path('/home/lyonsjx/.local/lib/courtside-ops')
shutil.copytree(ops,dest/'operations',ignore=shutil.ignore_patterns('__pycache__','*.pyc','update_backup.py'))
manifest['operationalFiles']={str(p.relative_to(dest)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (dest/'operations').rglob('*') if p.is_file()}
(dest/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
(dest/'COMPLETE').write_text('Integrity checked; retain this generation.\n')
# Retain all generations. No existing backups are deleted by this migration.
print(json.dumps({'status':'VERIFIED','path':str(dest),'databases':manifest['databases'],'retention':'All generations retained; monitor disk usage.'}))
