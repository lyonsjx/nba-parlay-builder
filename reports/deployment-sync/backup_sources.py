from pathlib import Path
import json,tarfile,hashlib,datetime,subprocess
r=Path('/Users/jameslyons/projects');p=r/'nba-parlay-builder/reports/deployment-sync';stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ');dest=Path('/Users/jameslyons/courtside-source-backups')/stamp;dest.mkdir(parents=True)
meta={'createdAt':stamp,'directory':str(dest),'archives':{}}
for name,root in [('primary',r/'nba-parlay-builder'),('staging',r/'courtside-fanduel-source-staging-20261023')]:
 inv=json.loads((p/(name+'-before.json')).read_text())['files'];files={f:v['sha256'] for f,v in inv.items() if v.get('sha256') and v['category'] in ('source','frozen-model','research-model','research-tooling')};archive=dest/(name+'.tar.gz')
 with tarfile.open(archive,'w:gz') as t:
  for f in files:t.add(root/f,arcname=f)
 with tarfile.open(archive) as t:
  for f,h in files.items():assert hashlib.sha256(t.extractfile(f).read()).hexdigest()==h,(name,f)
 meta['archives'][name]={'path':str(archive),'files':len(files),'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'verified':True}
prod=json.loads((p/'production-before.json').read_text())['files'];names=[f for f,v in prod.items() if v.get('sha256') and v['category'] in ('source','frozen-model','research-model','research-tooling')];archive=dest/'production.tar.gz'
# Exact audited paths only; no data or credentials, no recursive directory copy.
q=subprocess.run(['ssh','lyonsjx@hoxbox','python3 -c '+__import__('shlex').quote('import sys,json,tarfile; from pathlib import Path; r=Path("/home/lyonsjx/apps/courtside"); t=tarfile.open(fileobj=sys.stdout.buffer,mode="w|gz"); [t.add(r/f,arcname=f,recursive=False) for f in json.load(sys.stdin)]; t.close()')],input=json.dumps(names).encode(),stdout=archive.open('wb'),check=True)
with tarfile.open(archive) as t:
 for f in names:assert hashlib.sha256(t.extractfile(f).read()).hexdigest()==prod[f]['sha256'],f
meta['archives']['production']={'path':str(archive),'files':len(names),'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'verified':True}
(p/'source-backups.json').write_text(json.dumps(meta,indent=2)+'\n');print(json.dumps(meta))
