"""Reverse only the advisor context repair; preserve earlier source evidence."""
import hashlib,json
from pathlib import Path
from reviewed_pair_audit_guard import before_reviewed_pair
ROOT=Path(__file__).resolve().parents[1]
def before_advisor_context(rel,raw):
 raw=before_reviewed_pair(rel,raw,'advisor')
 audit=json.loads((ROOT/'docs/advisor-context-source-hashes.json').read_text())
 if rel not in audit['sourceReversals']:return raw
 binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
 assert hashlib.sha256(text.encode()).hexdigest()==audit['sourceHashes'][rel],rel
 for patch in audit['sourceReversals'][rel]:
  assert text.count(patch['addedText'])==1,rel
  text=text.replace(patch['addedText'],patch['priorText'])
 assert hashlib.sha256(text.encode()).hexdigest()==audit['priorHashes'][rel],rel
 return text.encode() if binary else text
