from pathlib import Path
import json,hashlib,tarfile
ROOT=Path(__file__).resolve().parents[2];P=ROOT/'reports/courtside-insights';plan=json.loads((P/'deployment-plan.json').read_text());plan['newHashes']={f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in plan['newHashes']};(P/'deployment-plan.json').write_text(json.dumps(plan,indent=2)+'\n')
with tarfile.open(P/'source-release.tar.gz','w:gz') as tar:
 for f in plan['newHashes']:tar.add(ROOT/f,arcname=f)
print(len(plan['newHashes']),'hashed release files')
