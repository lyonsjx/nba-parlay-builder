"""Reverse only the reviewed journal wire-format fix for historical audits."""
import hashlib,json
from pathlib import Path
def before_log_request(rel,raw):
 from stability_audit_guard import before_stability
 raw=before_stability(rel,raw)
 audit=json.loads((Path(__file__).resolve().parents[1]/'docs/bet-log-request-source-hashes.json').read_text())
 if rel not in audit['sourceReversals']:return raw
 binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
 assert hashlib.sha256(text.encode()).hexdigest()==audit['sourceHashes'][rel],rel
 for p in audit['sourceReversals'][rel]:
  assert text.count(p['addedText'])==p['count'],rel
  text=text.replace(p['addedText'],p['priorText'])
 assert hashlib.sha256(text.encode()).hexdigest()==audit['priorHashes'][rel],rel
 return text.encode() if binary else text
