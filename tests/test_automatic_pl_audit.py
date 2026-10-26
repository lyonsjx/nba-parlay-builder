"""Reviewed automatic P/L presentation delta, with immutable financial authority."""
import hashlib,json,subprocess,unittest
from pathlib import Path
from automatic_pl_audit_guard import before_automatic_pl
from slate_rollover_audit_guard import before_slate_rollover
ROOT=Path(__file__).resolve().parents[1]
class AutomaticPLAuditTests(unittest.TestCase):
 def test_reviewed_delta_and_frozen_files(self):
  a=json.loads((ROOT/'docs/automatic-pl-source-hashes.json').read_text())
  for p,h in {**a['sourceHashes'],**a['preservedFrozen']}.items():self.assertEqual(hashlib.sha256(before_slate_rollover(p,(ROOT/p).read_bytes())).hexdigest(),h,p)
  for p,h in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_automatic_pl(p,(ROOT/p).read_bytes())).hexdigest(),h,p)
 def test_only_four_runtime_presentation_files_change(self):
  a=json.loads((ROOT/'docs/automatic-pl-source-hashes.json').read_text())
  self.assertEqual({p for p in a['sourceReversals'] if p.startswith('web/')},{'web/bet-log.js','web/bet-accounting.mjs','web/reconciliation.js','web/daily-briefing.mjs'})
  self.assertFalse(any('/' not in p and p.endswith('.py') for p in a['sourceHashes']))
  raw=(ROOT/'web/bet-accounting.mjs').read_text()
  self.assertEqual(raw.split('export function accountingSummaryHTML')[0],before_automatic_pl('web/bet-accounting.mjs',raw).split('export function accountingSummaryHTML')[0])
 def test_server_accounting_and_settlement_unchanged(self):
  a=json.loads((ROOT/'docs/automatic-pl-source-hashes.json').read_text())
  for p,h in a['preservedAuthority'].items():self.assertEqual(hashlib.sha256(before_slate_rollover(p,(ROOT/p).read_bytes())).hexdigest(),h,p)
