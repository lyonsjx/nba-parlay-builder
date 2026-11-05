"""Project only the verified mobile navigation repair back to its baseline."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def before_mobile_navigation(rel, raw):
    from market_request_stall_audit_guard import before_market_request_stall
    raw = before_market_request_stall(rel, raw)
    audit = json.loads((ROOT / 'docs/mobile-navigation-source-hashes.json').read_text())
    if rel not in audit['sourceReversals']:
        return raw
    binary = isinstance(raw, bytes)
    text = raw.decode() if binary else raw
    assert hashlib.sha256(text.encode()).hexdigest() == audit['sourceHashes'][rel], rel
    for patch in audit['sourceReversals'][rel]:
        assert text.count(patch['addedText']) == 1, rel
        text = text.replace(patch['addedText'], patch['priorText'], 1)
    assert hashlib.sha256(text.encode()).hexdigest() == audit['priorHashes'][rel], rel
    return text.encode() if binary else text
