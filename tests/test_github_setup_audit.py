import hashlib,json,unittest
from pathlib import Path
from daily_props_launch_audit_guard import before_daily_props_launch
from visual_refinement_audit_guard import before_visual_refinement
from github_setup_audit_guard import before_github_setup
ROOT=Path(__file__).resolve().parents[1]
class GithubScopeTests(unittest.TestCase):
 def test_reviewed_scope_preserves_frozen_models_and_historical_manifests(self):
  audit=json.loads((ROOT/'docs/github-setup-source-hashes.json').read_text())
  self.assertEqual(audit['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  for p,want in {**audit['sourceHashes'],**audit['preservedFrozen']}.items():self.assertEqual(hashlib.sha256(before_visual_refinement(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in audit['priorHashes'].items():self.assertEqual(hashlib.sha256(before_github_setup(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
 def test_current_influence_pins_match_reviewed_source(self):
  audit=json.loads((ROOT/'docs/github-setup-source-hashes.json').read_text());m=json.loads((ROOT/'docs/courtside-influence-map.json').read_text())
  for obj in [m.get('protectedRuntime',{}),m.get('repositorySourceHashes',{}),*[c.get('sourceHashes',{}) for c in m['components']]]:
   for p,want in obj.items():
    if p in audit['sourceHashes']:self.assertEqual(hashlib.sha256(before_daily_props_launch(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
