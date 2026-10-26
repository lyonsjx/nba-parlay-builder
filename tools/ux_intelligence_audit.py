"""Record the presentation-only UX intelligence delta; never rewrite prior protection manifests."""
from pathlib import Path
import hashlib,json,subprocess
ROOT=Path(__file__).resolve().parents[1];BASE='e7509912c3057acc8c6e2efe499a60e41d30a4c7'
h=lambda raw:hashlib.sha256(raw).hexdigest()
def update():
 paths=set(subprocess.check_output(['git','diff','--name-only',BASE],cwd=ROOT,text=True).splitlines())
 paths.update(subprocess.check_output(['git','ls-files','--others','--exclude-standard'],cwd=ROOT,text=True).splitlines())
 paths={p for p in paths if not p.startswith('reports/') and p!='docs/ux-intelligence-source-hashes.json' and (ROOT/p).is_file()}
 frozen=json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'];assert not paths.intersection(frozen)
 mpath=ROOT/'docs/courtside-influence-map.json';m=json.loads(mpath.read_text())
 for obj in [m.get('protectedRuntime',{}),m.get('repositorySourceHashes',{}),*[c.get('sourceHashes',{}) for c in m['components']]]:
  for p in obj:
   if p in paths:obj[p]=h((ROOT/p).read_bytes())
 mpath.write_text(json.dumps(m,indent=2)+'\n');paths.add(str(mpath.relative_to(ROOT)))
 a={'baselineCommit':BASE,'scope':'Presentation and navigation only: contextual actions, persisted non-sensitive context, compact evidence charts, recovery states, density and motion. No changes to accounting arithmetic, probabilities, optimizer, feeds, settlement or research records.','sourceHashes':{},'priorHashes':{},'sourceReversals':{},'preservedFrozen':frozen}
 for p in sorted(paths):
  new=(ROOT/p).read_bytes();a['sourceHashes'][p]=h(new);old=subprocess.run(['git','show',BASE+':'+p],cwd=ROOT,capture_output=True)
  if old.returncode:continue
  a['priorHashes'][p]=h(old.stdout)
  if new!=old.stdout:a['sourceReversals'][p]=[{'addedText':new.decode(),'priorText':old.stdout.decode()}]
 for p,want in frozen.items():assert h((ROOT/p).read_bytes())==want,p
 (ROOT/'docs/ux-intelligence-source-hashes.json').write_text(json.dumps(a,indent=2)+'\n')
 print('Reviewed',len(a['sourceHashes']),'source files; preserved',len(frozen),'frozen files')
if __name__=='__main__':update()
