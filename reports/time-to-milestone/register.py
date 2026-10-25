"""Append research artifacts to an isolated registry; never active pilot storage."""
import sys,json,hashlib
from pathlib import Path
root=Path(__file__).resolve().parents[2];sys.path.insert(0,str(root))
from model_registry import ModelRegistry
p=root/'reports/time-to-milestone';registry=ModelRegistry(p/'research-registry.sqlite3',root)
for path in sorted((p/'run-v3').glob('artifact-*.json')):
 artifact=json.loads(path.read_text());rel=str(path.relative_to(root));metric=path.stem.split('-')[-1]
 registry.register({'modelId':'ttm-'+metric.lower(),'version':'pilot-v3-20261025','status':'research-candidate','scope':'individual milestone conditional on verified appearance',
 'activationApproved':False,'shadowRecommendation':'Do not add to pilot; inconsistent final-hit results','integrityFiles':{rel:hashlib.sha256(path.read_bytes()).hexdigest()},'runManifest':'reports/time-to-milestone/run-v3/manifest.json','sameCohortComparison':'reports/time-to-milestone/run-v3/results.json','datasetHash':hashlib.sha256((p/'run-v3/data/dataset.json').read_bytes()).hexdigest()})
(p/'research-registry.json').write_text(json.dumps(registry.records(),indent=2));print('Registered 3 artifacts in isolated research registry only.')
