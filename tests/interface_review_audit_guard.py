"""Reverse only the exact, separately recorded interface review delta."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def before_interface_review(rel,raw):
 from feed_recovery_audit_guard import before_feed_recovery
 raw=before_feed_recovery(rel,raw)
 a=json.loads((ROOT/'docs/interface-review-source-hashes.json').read_text())
 if rel not in a['sourceReversals']:return raw
 binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
 assert hashlib.sha256(text.encode()).hexdigest()==a['sourceHashes'][rel],rel
 for patch in a['sourceReversals'][rel]:
  assert text.count(patch['addedText'])==1,rel
  text=text.replace(patch['addedText'],patch['priorText'])
 assert hashlib.sha256(text.encode()).hexdigest()==a['priorHashes'][rel],rel
 return text.encode() if binary else text
