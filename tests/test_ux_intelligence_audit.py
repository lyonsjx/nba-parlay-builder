"""Source-scoped protection: navigation/presentation only, no model/financial changes."""
import hashlib,json,unittest
from pathlib import Path
from ux_intelligence_audit_guard import before_ux_intelligence
from automatic_pl_audit_guard import before_automatic_pl
ROOT=Path(__file__).resolve().parents[1]
class UXAuditTests(unittest.TestCase):
 def test_reviewed_delta_and_all_frozen_artifacts(self):
  a=json.loads((ROOT/'docs/ux-intelligence-source-hashes.json').read_text())
  for p,h in {**a['sourceHashes'],**a['preservedFrozen']}.items():self.assertEqual(hashlib.sha256(before_automatic_pl(p,(ROOT/p).read_bytes())).hexdigest(),h,p)
  for p,h in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_ux_intelligence(p,(ROOT/p).read_bytes())).hexdigest(),h,p)
 def test_no_backend_models_or_financial_calculation_changes(self):
  a=json.loads((ROOT/'docs/ux-intelligence-source-hashes.json').read_text())
  self.assertFalse(any('/' not in p and p.endswith('.py') for p in a['sourceHashes']))
  for p in ['web/points-math.mjs','web/exact-optimizer.mjs','web/betslip-advisor.mjs','web/automatic-lab.mjs','web/bet-accounting.mjs','web/slate-boost.mjs','web/sgp-pricing.mjs','web/sgp-playground.mjs']:
   self.assertNotIn(p,a['sourceReversals'],p)
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
 def test_safe_persistence_and_bounded_work_are_in_source(self):
  s=(ROOT/'web/workspace-context.mjs').read_text();self.assertIn('sanitizeContext',s);self.assertIn('slice(-24)',s)
  s=(ROOT/'web/points.js').read_text();self.assertIn('boardPollCount<12',s);self.assertIn('version!==generation',s)
  self.assertIn('prefers-reduced-motion:reduce',(ROOT/'web/ux-intelligence.css').read_text())
