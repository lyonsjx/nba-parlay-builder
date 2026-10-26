"""Exact reversals for the performance task, before applying older audits."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def before_mobile_performance(rel,raw):
    from material3_audit_guard import before_material3
    raw=before_material3(rel,raw)
    a=json.loads((ROOT/'docs/mobile-performance-source-hashes.json').read_text())
    if rel not in a['sourceReversals']:return raw
    binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
    assert hashlib.sha256(text.encode()).hexdigest()==a['sourceHashes'][rel],rel
    for p in a['sourceReversals'][rel]:
        assert text.count(p['addedText'])==1,rel
        text=text.replace(p['addedText'],p['priorText'])
    assert hashlib.sha256(text.encode()).hexdigest()==a['priorHashes'][rel],rel
    return text.encode() if binary else text
