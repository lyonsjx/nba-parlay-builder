"""Reverse only the reviewed Lab transport and schedule-cache repair."""
import hashlib,json
from pathlib import Path
from lab_cache_audit_guard import before_lab_cache
ROOT=Path(__file__).resolve().parents[1]
def before_lab_transfer(rel,raw):
 raw=before_lab_cache(rel,raw)
 audit=json.loads((ROOT/'docs/lab-transfer-source-hashes.json').read_text())
 if rel not in audit['sourceReversals']:return raw
 binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
 assert hashlib.sha256(text.encode()).hexdigest()==audit['sourceHashes'][rel],rel
 for patch in audit['sourceReversals'][rel]:
  assert text.count(patch['addedText'])==1,rel
  text=text.replace(patch['addedText'],patch['priorText'])
 assert hashlib.sha256(text.encode()).hexdigest()==audit['priorHashes'][rel],rel
 return text.encode() if binary else text
