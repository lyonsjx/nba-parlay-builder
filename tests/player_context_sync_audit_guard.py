"""Reverse the shell's approved authoritative-context subscription."""
from interface_review_audit_guard import before_interface_review
from intelligence_integration_audit_guard import before_intelligence_integration
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def before_player_context_sync(rel,raw):
 raw=before_interface_review(rel,raw)
 raw=before_intelligence_integration(rel,raw)
 a=json.loads((ROOT/'docs/player-context-sync-source-hashes.json').read_text())
 if rel not in a['sourceReversals']:return raw
 binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
 assert hashlib.sha256(text.encode()).hexdigest()==a['sourceHashes'][rel],rel
 for patch in a['sourceReversals'][rel]:
  assert text.count(patch['addedText'])==1,rel
  text=text.replace(patch['addedText'],patch['priorText'])
 assert hashlib.sha256(text.encode()).hexdigest()==a['priorHashes'][rel],rel
 return text.encode() if binary else text
