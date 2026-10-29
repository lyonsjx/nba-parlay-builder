import hashlib
import json
import unittest
from pathlib import Path
from connected_research_audit_guard import before_connected_research

ROOT = Path(__file__).resolve().parents[1]

class ConnectedResearchAuditTests(unittest.TestCase):
    def test_reviewed_scope_and_unchanged_models_feeds_selection_accounting(self):
        audit = json.loads((ROOT / 'docs/connected-research-source-hashes.json').read_text())
        self.assertEqual(audit['preservedFrozen'], json.loads((ROOT / 'deploy/artifacts.json').read_text())['frozenFiles'])
        for rel, expected in {**audit['sourceHashes'], **audit['preservedFrozen'], **audit['preservedAuthorities']}.items():
            self.assertEqual(hashlib.sha256((ROOT / rel).read_bytes()).hexdigest(), expected, rel)
        for rel, expected in audit['priorHashes'].items():
            current = (ROOT / rel).read_bytes()
            self.assertEqual(hashlib.sha256(before_connected_research(rel, current)).hexdigest(), expected, rel)
            with self.assertRaises(AssertionError):
                before_connected_research(rel, current + b'\n// unrelated drift')

    def test_scope_contains_no_backend_runtime_or_model_change(self):
        audit = json.loads((ROOT / 'docs/connected-research-source-hashes.json').read_text())
        self.assertTrue(all(rel == '.gitleaksignore' or rel.startswith(('web/', 'tests/', 'docs/')) for rel in audit['sourceHashes']))
        self.assertNotIn('web/points-math.mjs', audit['sourceHashes'])
        self.assertNotIn('web/interactive-evidence.mjs', audit['sourceHashes'])
