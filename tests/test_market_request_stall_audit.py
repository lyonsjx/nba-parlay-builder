import hashlib
import json
import unittest
from pathlib import Path
from market_request_stall_audit_guard import before_market_request_stall
from backup_retention_audit_guard import before_backup_retention

ROOT = Path(__file__).resolve().parents[1]


class MarketRequestStallAuditTests(unittest.TestCase):
    def test_exact_source_scope_and_preserved_frozen_evidence(self):
        audit = json.loads((ROOT / 'docs/market-request-stall-source-hashes.json').read_text())
        self.assertEqual(audit['preservedFrozen'], json.loads((ROOT / 'deploy/artifacts.json').read_text())['frozenFiles'])
        for name, expected in {**audit['sourceHashes'], **audit['preservedFrozen'], **audit['preservedAuthorities'], **audit['preservedHistoricalAudits']}.items():
            self.assertEqual(hashlib.sha256(before_backup_retention(name, (ROOT / name).read_bytes())).hexdigest(), expected, name)
        for name, expected in audit['priorHashes'].items():
            raw = (ROOT / name).read_bytes()
            self.assertEqual(hashlib.sha256(before_market_request_stall(name, raw)).hexdigest(), expected, name)
            with self.assertRaises(AssertionError):
                before_market_request_stall(name, raw + b'\n# unrelated drift')
