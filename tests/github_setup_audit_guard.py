"""Reverse the reviewed repository/CI documentation delta for historical audits."""
import hashlib,json
from pathlib import Path
from visual_refinement_audit_guard import before_visual_refinement
ROOT=Path(__file__).resolve().parents[1]
def before_github_setup(rel,raw):
 raw=before_visual_refinement(rel,raw)
 audit=json.loads((ROOT/'docs/github-setup-source-hashes.json').read_text())
 if rel not in audit['sourceReversals']:return raw
 binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
 assert hashlib.sha256(text.encode()).hexdigest()==audit['sourceHashes'][rel],rel
 for patch in audit['sourceReversals'][rel]:
  assert text.count(patch['addedText'])==1,rel
  text=text.replace(patch['addedText'],patch['priorText'])
 assert hashlib.sha256(text.encode()).hexdigest()==audit['priorHashes'][rel],rel
 return text.encode() if binary else text
