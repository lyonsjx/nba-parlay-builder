"""A scoped presentation delta: no statistical, cash or server-side changes."""
import hashlib,json,unittest
from pathlib import Path
from slate_rollover_audit_guard import before_slate_rollover
from compact_player_rows_audit_guard import before_compact_player_rows
ROOT=Path(__file__).resolve().parents[1]
class SlateRolloverAuditTests(unittest.TestCase):
 def test_reviewed_delta_and_frozen_artifacts(self):
  a=json.loads((ROOT/'docs/slate-rollover-source-hashes.json').read_text())
  for p,h in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAuthority']}.items():self.assertEqual(hashlib.sha256(before_compact_player_rows(p,(ROOT/p).read_bytes())).hexdigest(),h,p)
  for p,h in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_slate_rollover(p,(ROOT/p).read_bytes())).hexdigest(),h,p)
 def test_no_backend_or_frozen_model_edits(self):
  a=json.loads((ROOT/'docs/slate-rollover-source-hashes.json').read_text())
  self.assertFalse(any('/' not in p and p.endswith('.py') for p in a['sourceHashes']))
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  self.assertEqual({p for p in a['sourceHashes'] if p.startswith('web/')},{'web/app.js','web/md-shell.js','web/points.js','web/automatic-lab.js','web/market-session.mjs','web/ux-workspace.mjs','web/ux-intelligence.css','web/market-coverage.js','web/mobile-markets.js'})
