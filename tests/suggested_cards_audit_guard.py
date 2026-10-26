"""Reverse only the recorded Suggested Legs presentation and navigation delta."""
import hashlib,json
from pathlib import Path
from reviewed_pair_audit_guard import before_reviewed_pair
ROOT=Path(__file__).resolve().parents[1]
def before_suggested_cards(rel,raw):
 raw=before_reviewed_pair(rel,raw,'cards')
 audit=json.loads((ROOT/'docs/suggested-cards-source-hashes.json').read_text())
 if rel not in audit['sourceReversals']:return raw
 binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
 assert hashlib.sha256(text.encode()).hexdigest()==audit['sourceHashes'][rel],rel
 for patch in audit['sourceReversals'][rel]:
  assert text.count(patch['addedText'])==1,rel
  text=text.replace(patch['addedText'],patch['priorText'])
 assert hashlib.sha256(text.encode()).hexdigest()==audit['priorHashes'][rel],rel
 return text.encode() if binary else text
