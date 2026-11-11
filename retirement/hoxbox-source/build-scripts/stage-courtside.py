from pathlib import Path
import json,hashlib,sqlite3
root=Path('/home/lyonsjx/apps/courtside');manifest=json.loads(Path('/home/lyonsjx/backups/courtside/migration-initial-manifest.json').read_text());mismatches=[]
for name,expected in manifest['files'].items():
 p=root/name
 if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=expected:mismatches.append(name)
assert set(mismatches)<= {'server.py'},mismatches
checks={}
for name,entry in manifest['databases'].items():
 with sqlite3.connect(root/name) as db:
  assert db.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
  for table,expected in entry['tables'].items():
   rows=list(db.execute('SELECT * FROM "'+table.replace('"','""')+'"'));d=hashlib.sha256()
   for row in sorted(map(repr,rows)):d.update(row.encode());d.update(b'\n')
   assert len(rows)==expected['rows'] and d.hexdigest()==expected['sha256'],(name,table)
 checks[name]={'integrity':'ok','tables':{k:v['rows'] for k,v in entry['tables'].items()}}
stage=Path('/home/lyonsjx/.cache/courtside-staging/data');stage.mkdir(parents=True,exist_ok=True)
for p in (root/'data').glob('*.sqlite3'):
 with sqlite3.connect(p) as a,sqlite3.connect(stage/p.name) as b:a.backup(b)
with sqlite3.connect(stage/'shadow_forecasts.sqlite3') as db:
 db.execute('UPDATE research_control SET enabled=0');db.execute('DELETE FROM research_lease')
(root/'reports/hoxbox-migration').mkdir(exist_ok=True)
(root/'reports/hoxbox-migration/initial-transfer-verification.json').write_text(json.dumps({'status':'VERIFIED','files':len(manifest['files']),'intentionalSourceChanges':mismatches,'databases':checks},indent=2)+'\n')
print('VERIFIED',len(manifest['files']),'file hashes;',len(checks),'databases; staged research disabled.')
