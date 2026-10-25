import hashlib,json,unittest
from pathlib import Path
from mobile_performance_audit_guard import before_mobile_performance
class ScopeTests(unittest.TestCase):
 def test_exact_transport_and_presentation_scope_preserves_all_frozen_models(self):
  root=Path(__file__).resolve().parents[1];audit=json.loads((root/'docs/mobile-performance-source-hashes.json').read_text());frozen=json.loads((root/'deploy/artifacts.json').read_text())['frozenFiles'];self.assertEqual(audit['preservedFrozen'],frozen)
  for rel,expected in frozen.items():self.assertEqual(hashlib.sha256((root/rel).read_bytes()).hexdigest(),expected,rel)
  for rel,expected in audit['priorHashes'].items():self.assertEqual(hashlib.sha256(before_mobile_performance(rel,(root/rel).read_bytes())).hexdigest(),expected,rel)
  for rel,expected in audit['sourceHashes'].items():self.assertEqual(hashlib.sha256((root/rel).read_bytes()).hexdigest(),expected,rel)
if __name__=='__main__':unittest.main()
