"""Reverse only the reviewed main-market historical Sweat Score presentation."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def before_sweat_score(rel,raw):
 from shadow_collection_audit_guard import before_shadow_collection
 raw=before_shadow_collection(rel,raw)
 audit=json.loads((ROOT/'docs/sweat-score-source-hashes.json').read_text())
 if rel not in audit['sourceReversals']:return raw
 binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
 assert hashlib.sha256(text.encode()).hexdigest()==audit['sourceHashes'][rel],rel
 for patch in audit['sourceReversals'][rel]:
  assert text.count(patch['addedText'])==1,rel
  text=text.replace(patch['addedText'],patch['priorText'])
 assert hashlib.sha256(text.encode()).hexdigest()==audit['priorHashes'][rel],rel
 return text.encode() if binary else text
