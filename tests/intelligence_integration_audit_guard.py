"""Project the exact installed guidance addition out of pre-installation audits."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def before_intelligence_integration(rel,raw):
 if rel!='AGENTS.md':return raw
 a=json.loads((ROOT/'docs/intelligence-integration-audit.json').read_text())
 binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
 assert hashlib.sha256(text.encode()).hexdigest()==a['installedHash'],rel
 assert text.count(a['addedText'])==1,rel
 prior=text.removesuffix(a['addedText'])
 assert hashlib.sha256(prior.encode()).hexdigest()==a['priorHash'],rel
 return prior.encode() if binary else prior
