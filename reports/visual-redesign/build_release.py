from pathlib import Path
import hashlib,json,tarfile
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
spec=json.loads((OUT/'release-spec.json').read_text());before=json.loads((OUT/'before/manifest.json').read_text());files={str(p.relative_to(ROOT)):sha(p) for p in (ROOT/'web').rglob('*') if p.is_file() and sha(p)!=before.get(str(p.relative_to(ROOT)))}
assert all('asset-review' not in p for p in files)
assets=json.loads((OUT/'asset-manifest.json').read_text());plan={**spec,'newHashes':files,'cacheProbe':assets['assets'][0]['src']};(OUT/'deployment-plan.json').write_text(json.dumps(plan,indent=2)+'\n')
with tarfile.open(OUT/'release-static.tar.gz','w:gz') as tar:
 for rel in files:tar.add(ROOT/rel,arcname=rel)
print(json.dumps({'files':len(files),'existingFiles':sum(r in before for r in files),'newFiles':sum(r not in before for r in files),'bytes':(OUT/'release-static.tar.gz').stat().st_size,'releaseId':spec['releaseId']}))
