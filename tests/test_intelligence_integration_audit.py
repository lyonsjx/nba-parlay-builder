"""Preserve current policy and package while validating its historical boundary."""
import hashlib,json,unittest
from pathlib import Path
from intelligence_integration_audit_guard import before_intelligence_integration
from backup_retention_audit_guard import before_backup_retention
ROOT=Path(__file__).resolve().parents[1]
class IntelligenceIntegrationTests(unittest.TestCase):
 def test_exact_addition_and_unchanged_package(self):
  a=json.loads((ROOT/'docs/intelligence-integration-audit.json').read_text());raw=(ROOT/'AGENTS.md').read_bytes()
  self.assertEqual(hashlib.sha256(before_backup_retention('AGENTS.md',raw)).hexdigest(),a['installedHash'])
  self.assertEqual(hashlib.sha256(before_intelligence_integration('AGENTS.md',raw)).hexdigest(),a['priorHash'])
  for p,want in a['packageHashes'].items():self.assertEqual(hashlib.sha256((ROOT/p).read_bytes()).hexdigest(),want,p)
 def test_other_policy_edits_are_rejected(self):
  raw=(ROOT/'AGENTS.md').read_bytes()
  for altered in [raw+b'\n',raw.replace(b'Keep it private.',b'Allow public access.')]:
   with self.assertRaises(AssertionError):before_intelligence_integration('AGENTS.md',altered)
 def test_unrelated_paths_are_unchanged(self):
  self.assertEqual(before_intelligence_integration('server.py',b'unchanged'),b'unchanged')
