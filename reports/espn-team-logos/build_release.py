from pathlib import Path
import json,hashlib,tarfile,subprocess
OUT=Path(__file__).parent;ROOT=OUT.parents[1];sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();spec=json.loads((OUT/'release-spec.json').read_text());paths=['web/espn-team-logos.mjs','web/sports-identity.mjs','web/media-credits.html'];new={p:sha(ROOT/p) for p in paths};plan={**spec,'newHashes':new,'cacheProbe':'/media/5a0f84544e99a165.jpg'};(OUT/'deployment-plan.json').write_text(json.dumps(plan,indent=2)+'\n')
with tarfile.open(OUT/'release-static.tar.gz','w:gz') as tar:
 for p in paths:tar.add(ROOT/p,arcname=p)
print(json.dumps({'files':len(paths),'releaseId':spec['releaseId'],'archiveBytes':(OUT/'release-static.tar.gz').stat().st_size}))
