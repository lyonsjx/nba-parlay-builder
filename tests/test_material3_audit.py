import hashlib,json,unittest
from pathlib import Path
from material3_audit_guard import before_material3
from selected_game_timeout_audit_guard import before_selected_game_timeout
ROOT=Path(__file__).resolve().parents[1]
class Material3ProtectionTests(unittest.TestCase):
 def test_reviewed_presentation_and_all_frozen_models(self):
  a=json.loads((ROOT/'docs/material3-source-hashes.json').read_text())
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  for rel,want in {**a['sourceHashes'],**a['preservedFrozen']}.items():self.assertEqual(hashlib.sha256(before_selected_game_timeout(rel,(ROOT/rel).read_bytes())).hexdigest(),want,rel)
  for rel,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_material3(rel,(ROOT/rel).read_bytes())).hexdigest(),want,rel)
 def test_live_influence_source_pins(self):
  a=json.loads((ROOT/'docs/material3-source-hashes.json').read_text());m=json.loads((ROOT/'docs/courtside-influence-map.json').read_text())
  for obj in [m.get('protectedRuntime',{}),m.get('repositorySourceHashes',{}),*[c.get('sourceHashes',{}) for c in m['components']]]:
   for rel,want in obj.items():
    if rel in a['sourceHashes']:self.assertEqual(hashlib.sha256((ROOT/rel).read_bytes()).hexdigest(),want,rel)
if __name__=='__main__':unittest.main()
