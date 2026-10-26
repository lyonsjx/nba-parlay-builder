"""Reverse only the separately recorded FanDuel recovery delta for old audits."""
import hashlib,json
from pathlib import Path
from suggested_cards_audit_guard import before_suggested_cards
ROOT=Path(__file__).resolve().parents[1]
def before_feed_recovery(rel,raw):
 raw=before_suggested_cards(rel,raw)
 audit=json.loads((ROOT/'docs/feed-recovery-source-hashes.json').read_text())
 if rel not in audit['sourceReversals']:return raw
 binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
 assert hashlib.sha256(text.encode()).hexdigest()==audit['sourceHashes'][rel],rel
 for patch in audit['sourceReversals'][rel]:
  assert text.count(patch['addedText'])==1,rel
  text=text.replace(patch['addedText'],patch['priorText'])
 assert hashlib.sha256(text.encode()).hexdigest()==audit['priorHashes'][rel],rel
 return text.encode() if binary else text
