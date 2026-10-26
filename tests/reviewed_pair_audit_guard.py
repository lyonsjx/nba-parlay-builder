"""Project combined source back to either independently reviewed PR snapshot."""
import hashlib,json
from pathlib import Path
from lab_transfer_audit_guard import before_lab_transfer
ROOT=Path(__file__).resolve().parents[1]
def before_reviewed_pair(rel,raw,review):
 raw=before_lab_transfer(rel,raw)
 audit=json.loads((ROOT/'docs/reviewed-pair-source-hashes.json').read_text())
 prior=audit['reviews'][review]
 if rel not in prior['sourceReversals']:return raw
 binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
 assert hashlib.sha256(text.encode()).hexdigest()==audit['sourceHashes'][rel],rel
 for patch in prior['sourceReversals'][rel]:
  assert text.count(patch['addedText'])==1,rel
  text=text.replace(patch['addedText'],patch['priorText'])
 assert hashlib.sha256(text.encode()).hexdigest()==prior['priorHashes'][rel],rel
 return text.encode() if binary else text
