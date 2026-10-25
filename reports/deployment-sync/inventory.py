"""Read-only source/runtime inventory; never hash credentials or active databases."""
from pathlib import Path
import os,hashlib,json,subprocess,sqlite3,sys,datetime
ROOT=Path(sys.argv[1]).resolve();sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def kind(p):
 parts=p.parts;name=p.name.lower()
 if any(x in parts for x in ('.git','.venv','node_modules','__pycache__')):return 'environment'
 if name.startswith('.env') or any(x in name for x in ('credential','secret')) or 'private' in parts or name.endswith('.env'):return 'private-excluded'
 if any(x in parts for x in ('.cache','backups','logs')) or name.endswith(('.log','.sqlite3','.sqlite','.db','-wal','-shm')):return 'runtime-excluded'
 if parts[0].startswith('.') and parts[0] not in ('.gitignore',):return 'deployment-state'
 if parts[0]=='data':return 'historical-dataset' if len(parts)>1 and parts[1]=='backtests' else 'runtime-excluded'
 if parts[0]=='web' and len(parts)>1 and parts[1] in ('postgame-data','model-health-data','shadow-data'):return 'runtime-generated'
 if parts[0]=='models':return 'frozen-model'
 if parts[0]=='reports':
  if p.suffix in ('.py','.js','.mjs','.cjs','.sh'):return 'research-tooling'
  if any(x in name for x in ('historical-dependency','hybrid-policy','activation.json','model.json','artifact.json')):return 'research-model'
  return 'research-artifact'
 if parts[0] in ('.openai',):return 'workspace-metadata'
 if name=='.ds_store':return 'generated'
 return 'source'
entries={}
for base,dirs,files in os.walk(ROOT,followlinks=False):
 rel=Path(base).relative_to(ROOT)
 dirs[:]=[d for d in dirs if d not in ('.git','.venv','node_modules','__pycache__','.cache') and not d.startswith('.')]
 for name in files:
  f=Path(base)/name;p=f.relative_to(ROOT);category=kind(p);st=f.lstat();v={'category':category,'size':st.st_size,'mtimeNs':st.st_mtime_ns}
  if f.is_symlink():v['link']=os.readlink(f)
  elif category in ('source','frozen-model','research-model','research-tooling') or category=='research-artifact' and st.st_size<=2*1024*1024:v['sha256']=sha(f)
  entries[str(p)]=v

def git(*args):
 q=subprocess.run(['git','-C',str(ROOT),*args],capture_output=True,text=True);return q.stdout.strip() if q.returncode==0 else None
schemas={}
for f in (ROOT/'data').glob('*.sqlite3'):
 try:
  with sqlite3.connect(f.as_uri()+'?mode=ro',uri=True,timeout=3) as db:
   rows=db.execute("SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name").fetchall();schemas[f.name]={'userVersion':db.execute('PRAGMA user_version').fetchone()[0],'objects':rows,'schemaSha256':hashlib.sha256(json.dumps(rows).encode()).hexdigest()}
 except sqlite3.Error as e:schemas[f.name]={'error':str(e)}
models=[];registry=ROOT/'docs/model-health-models.json'
if registry.exists():
 for m in json.loads(registry.read_text())['models']:
  models.append({k:m.get(k) for k in ('modelId','version','status','artifactLocation','artifactSha256','integrityFiles')})
print(json.dumps({'root':str(ROOT),'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'git':{'commit':git('rev-parse','HEAD'),'branch':git('branch','--show-current'),'status':git('status','--porcelain=v1'),'isRepository':git('rev-parse','--show-toplevel') is not None,'untrackedSource':'No Git metadata: all source is unversioned' if git('rev-parse','--show-toplevel') is None else None},'files':entries,'schemas':schemas,'models':models},indent=2))
