import hashlib,json,unittest
from pathlib import Path
from selected_game_timeout_audit_guard import before_selected_game_timeout
from github_setup_audit_guard import before_github_setup
ROOT=Path(__file__).resolve().parents[1]
class TimeoutScopeTests(unittest.TestCase):
 def test_exact_reviewed_delta_and_preserved_frozen_files(self):
  audit=json.loads((ROOT/'docs/selected-game-timeout-source-hashes.json').read_text())
  self.assertEqual(audit['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  for p,want in {**audit['sourceHashes'],**audit['preservedFrozen']}.items():self.assertEqual(hashlib.sha256(before_github_setup(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in audit['priorHashes'].items():self.assertEqual(hashlib.sha256(before_selected_game_timeout(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
 def test_live_integrity_metadata_matches_current_source(self):
  audit=json.loads((ROOT/'docs/selected-game-timeout-source-hashes.json').read_text());m=json.loads((ROOT/'docs/courtside-influence-map.json').read_text())
  for obj in [m.get('protectedRuntime',{}),m.get('repositorySourceHashes',{}),*[c.get('sourceHashes',{}) for c in m['components']]]:
   for p,want in obj.items():
    if p in audit['sourceHashes']:self.assertEqual(hashlib.sha256((ROOT/p).read_bytes()).hexdigest(),want,p)
