"""Undo only this task's exact reviewed changes for immutable older audits."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def before_stability(rel,raw):
 from mobile_performance_audit_guard import before_mobile_performance
 raw=before_mobile_performance(rel,raw)
 audit=json.loads((ROOT/'docs/application-stability-source-hashes.json').read_text())
 if rel not in audit['sourceReversals']:return raw
 binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
 assert hashlib.sha256(text.encode()).hexdigest()==audit['sourceHashes'][rel],rel
 for p in audit['sourceReversals'][rel]:
  assert text.count(p['addedText'])==p['count'],rel
  text=text.replace(p['addedText'],p['priorText'])
 assert hashlib.sha256(text.encode()).hexdigest()==audit['priorHashes'][rel],rel
 return text.encode() if binary else text
