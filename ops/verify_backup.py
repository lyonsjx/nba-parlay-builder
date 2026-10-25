"""Read-only validation of a completed Courtside backup; no production DB writes."""
from pathlib import Path
import hashlib,json,sqlite3,sys,re
def sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as stream:
  for block in iter(lambda:stream.read(1024*1024),b""):h.update(block)
 return h.hexdigest()
REQUIRED={'bets.sqlite3','forecasts.sqlite3','shadow_forecasts.sqlite3'}
def verify(folder):
 folder=Path(folder);assert (folder/'COMPLETE').is_file(),'Backup is incomplete'
 manifest=json.loads((folder/'manifest.json').read_text());assert REQUIRED<=set(manifest['databases']),'Required core databases missing'
 assert all(re.fullmatch(r'[a-zA-Z0-9_-]+\.sqlite3',name) for name in manifest['databases']),'Invalid database path'
 result={}
 for name,expected in manifest['databases'].items():
  assert expected.get('integrity')=='ok','Source backup did not pass integrity'
  assert (folder/name).is_file() and not (folder/name).is_symlink(),'Missing or linked database'
  wal=folder/(name+'-wal');assert not wal.exists() or wal.stat().st_size==0,'Completed backup has outstanding WAL'
  db=sqlite3.connect('file:'+str(folder/name)+'?mode=ro&immutable=1',uri=True,timeout=10)
  try:
   assert db.execute('PRAGMA integrity_check').fetchall()==[('ok',)],name
   actual={n:db.execute('SELECT count(*) FROM "'+n.replace('"','""')+'"').fetchone()[0] for (n,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
   assert actual==expected['tables'],(name,'table inventory differs')
   result[name]={'integrity':'ok','tables':actual,'sha256':sha(folder/name)}
  finally:db.close()
 for name,expected in manifest['files'].items():
  assert sha(folder/'artifacts'/name)==expected,name
 for name,expected in manifest.get('operationalFiles',{}).items():
  assert sha(folder/name)==expected,name
 for private in (folder/'private').glob('*.env'):assert private.stat().st_mode & 0o077==0,'Private file permissions'
 return {'status':'VERIFIED','generation':folder.name,'createdAt':manifest['createdAt'],'databases':result,'modelArtifactsVerified':len(manifest['files']),'operationalFilesVerified':len(manifest.get('operationalFiles',{}))}
if __name__=='__main__':print(json.dumps(verify(sys.argv[1]),indent=2))
