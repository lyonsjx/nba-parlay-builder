import hashlib,json,unittest
from pathlib import Path
from heatmap_audit_guard import before_heatmaps
class HeatmapScopeTests(unittest.TestCase):
 def test_only_reviewed_presentation_and_navigation_changes(self):
  root=Path(__file__).resolve().parents[1];audit=json.loads((root/'docs/milestone-heatmaps-source-hashes.json').read_text())
  for rel in audit['sourceReversals']:
   self.assertEqual(hashlib.sha256(before_heatmaps(rel,(root/rel).read_bytes())).hexdigest(),audit['priorHashes'][rel],rel)
