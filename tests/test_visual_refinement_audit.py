import hashlib,json,unittest
from pathlib import Path
from visual_refinement_audit_guard import before_visual_refinement
from ux_intelligence_audit_guard import before_ux_intelligence
ROOT=Path(__file__).resolve().parents[1]
class VisualScopeTests(unittest.TestCase):
 def test_reviewed_presentation_delta_and_frozen_files(self):
  a=json.loads((ROOT/'docs/visual-refinement-source-hashes.json').read_text())
  for p,h in {**a['sourceHashes'],**a['preservedFrozen']}.items():self.assertEqual(hashlib.sha256(before_ux_intelligence(p,(ROOT/p).read_bytes())).hexdigest(),h,p)
  for p,h in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_visual_refinement(p,(ROOT/p).read_bytes())).hexdigest(),h,p)
 def test_financial_arithmetic_is_byte_for_byte_preserved(self):
  current=(ROOT/'web/bet-accounting.mjs').read_text()
  old=before_visual_refinement('web/bet-accounting.mjs',current)
  self.assertEqual(old.split('export function accountingSummaryHTML')[0],current.split('export function accountingSummaryHTML')[0])
 def test_no_backend_or_frozen_model_changes(self):
  a=json.loads((ROOT/'docs/visual-refinement-source-hashes.json').read_text())
  self.assertFalse(any('/' not in p and p.endswith('.py') for p in a['sourceHashes']))
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
