"""Protect the one-listener display fix; behavior is covered by browser workflows."""
from interface_review_audit_guard import before_interface_review
import hashlib,json,unittest
from pathlib import Path
from player_context_sync_audit_guard import before_player_context_sync
ROOT=Path(__file__).resolve().parents[1]
class PlayerContextSyncTests(unittest.TestCase):
 def test_scope_and_frozen_authorities(self):
  a=json.loads((ROOT/'docs/player-context-sync-source-hashes.json').read_text())
  for p,h in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAuthority']}.items():self.assertEqual(hashlib.sha256(before_interface_review(p,(ROOT/p).read_bytes())).hexdigest(),h,p)
  for p,h in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_player_context_sync(p,(ROOT/p).read_bytes())).hexdigest(),h,p)
  self.assertEqual([p for p in a['sourceHashes'] if p.startswith('web/')],['web/md-shell.js'])
