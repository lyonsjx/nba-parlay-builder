"""The new scope record must preserve exact pre-review source and reject drift."""
import hashlib,json,unittest
from pathlib import Path
from interface_review_audit_guard import before_interface_review
from feed_recovery_audit_guard import before_feed_recovery
ROOT=Path(__file__).resolve().parents[1]
class InterfaceReviewTests(unittest.TestCase):
 def test_exact_scope_and_frozen_authorities(self):
  a=json.loads((ROOT/'docs/interface-review-source-hashes.json').read_text())
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  for p,want in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAuthority']}.items():self.assertEqual(hashlib.sha256(before_feed_recovery(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_interface_review(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
 def test_unrelated_source_drift_is_rejected(self):
  p='web/md-shell.js'
  with self.assertRaises(AssertionError):before_interface_review(p,(ROOT/p).read_bytes()+b'\n// unrelated change')

class SuggestedCardsTests(unittest.TestCase):
 def test_exact_scope_preserves_previous_source_and_frozen_models(self):
  from suggested_cards_audit_guard import before_suggested_cards
  from reviewed_pair_audit_guard import before_reviewed_pair
  a=json.loads((ROOT/'docs/suggested-cards-source-hashes.json').read_text())
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  for p,want in {**a['sourceHashes'],**a['preservedFrozen']}.items():self.assertEqual(hashlib.sha256(before_reviewed_pair(p,(ROOT/p).read_bytes(),'cards')).hexdigest(),want,p)
  for p,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_suggested_cards(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
 def test_unrelated_source_drift_is_rejected(self):
  from suggested_cards_audit_guard import before_suggested_cards
  p='web/points.js'
  with self.assertRaises(AssertionError):before_suggested_cards(p,(ROOT/p).read_bytes()+b'\n// unrelated change')

class ReviewedPairTests(unittest.TestCase):
 def test_both_reviewed_snapshots_and_frozen_sources_are_preserved(self):
  from reviewed_pair_audit_guard import before_reviewed_pair
  from lab_transfer_audit_guard import before_lab_transfer
  a=json.loads((ROOT/'docs/reviewed-pair-source-hashes.json').read_text())
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  for p,want in {**a['sourceHashes'],**a['preservedFrozen']}.items():self.assertEqual(hashlib.sha256(before_lab_transfer(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for review,prior in a['reviews'].items():
   for p,want in prior['priorHashes'].items():
    self.assertEqual(hashlib.sha256(before_reviewed_pair(p,(ROOT/p).read_bytes(),review)).hexdigest(),want,(review,p))
    with self.assertRaises(AssertionError):before_reviewed_pair(p,(ROOT/p).read_bytes()+b'\n// unrelated drift',review)

class LabTransferTests(unittest.TestCase):
 def test_exact_delta_preserves_previous_source_and_frozen_authorities(self):
  from lab_transfer_audit_guard import before_lab_transfer
  from lab_cache_audit_guard import before_lab_cache
  a=json.loads((ROOT/'docs/lab-transfer-source-hashes.json').read_text())
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  for p,want in {**a['sourceHashes'],**a['preservedFrozen']}.items():self.assertEqual(hashlib.sha256(before_lab_cache(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_lab_transfer(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  with self.assertRaises(AssertionError):before_lab_transfer('selected_game_worker.py',(ROOT/'selected_game_worker.py').read_bytes()+b'\n# unrelated drift')

class LabCacheTests(unittest.TestCase):
 def test_exact_delta_preserves_source_and_rejects_unrelated_drift(self):
  from lab_cache_audit_guard import before_lab_cache
  a=json.loads((ROOT/'docs/lab-cache-source-hashes.json').read_text())
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  from full_stack_performance_audit_guard import before_full_stack_performance
  for p,want in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAudits']}.items():self.assertEqual(hashlib.sha256(before_full_stack_performance(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_lab_cache(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  with self.assertRaises(AssertionError):before_lab_cache('selected_game_lab.py',(ROOT/'selected_game_lab.py').read_bytes()+b'\n# unrelated drift')

class FullStackPerformanceTests(unittest.TestCase):
 def test_narrow_performance_delta_preserves_history_and_rejects_drift(self):
  from full_stack_performance_audit_guard import before_full_stack_performance
  a=json.loads((ROOT/'docs/full-stack-performance-source-hashes.json').read_text())
  from lab_loading_audit_guard import before_lab_loading
  for p,want in a['sourceHashes'].items():self.assertEqual(hashlib.sha256(before_lab_loading(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_full_stack_performance(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  with self.assertRaises(AssertionError):before_full_stack_performance('shadow_settlement.py',(ROOT/'shadow_settlement.py').read_bytes()+b'\n# unrelated drift')

class LabLoadingTests(unittest.TestCase):
 def test_exact_scope_and_frozen_authorities(self):
  from lab_loading_audit_guard import before_lab_loading
  from http_burst_audit_guard import before_http_burst
  a=json.loads((ROOT/'docs/lab-loading-source-hashes.json').read_text())
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  for p,want in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAudits']}.items():self.assertEqual(hashlib.sha256(before_http_burst(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_lab_loading(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  with self.assertRaises(AssertionError):before_lab_loading('selected_game_lab.py',(ROOT/'selected_game_lab.py').read_bytes()+b'\n# unrelated drift')

class HTTPBurstTests(unittest.TestCase):
 def test_exact_scope_and_frozen_authorities(self):
  from http_burst_audit_guard import before_http_burst
  from startup_bundle_audit_guard import before_startup_bundle
  a=json.loads((ROOT/'docs/http-burst-source-hashes.json').read_text())
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  for p,want in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAudits']}.items():self.assertEqual(hashlib.sha256(before_startup_bundle(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_http_burst(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  with self.assertRaises(AssertionError):before_http_burst('web_assets.py',(ROOT/'web_assets.py').read_bytes()+b'\n# unrelated drift')

class StartupPackagingTests(unittest.TestCase):
 def test_exact_scope_and_frozen_authorities(self):
  from startup_bundle_audit_guard import before_startup_bundle
  from lab_comparison_audit_guard import before_lab_comparison
  a=json.loads((ROOT/'docs/startup-bundle-source-hashes.json').read_text())
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  for p,want in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAudits']}.items():self.assertEqual(hashlib.sha256(before_lab_comparison(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_startup_bundle(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  with self.assertRaises(AssertionError):before_startup_bundle('web_assets.py',(ROOT/'web_assets.py').read_bytes()+b'\n# unrelated drift')

class LabComparisonTests(unittest.TestCase):
 def test_presentation_delta_preserves_prior_source_and_frozen_authorities(self):
  from lab_comparison_audit_guard import before_lab_comparison
  from compact_slip_audit_guard import before_compact_slip
  a=json.loads((ROOT/'docs/lab-comparison-source-hashes.json').read_text())
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  for p,want in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAudits']}.items():self.assertEqual(hashlib.sha256(before_compact_slip(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_lab_comparison(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  with self.assertRaises(AssertionError):before_lab_comparison('web/ux-analytics.mjs',(ROOT/'web/ux-analytics.mjs').read_bytes()+b'\n// unrelated drift')

class CompactSlipTests(unittest.TestCase):
 def test_presentation_delta_preserves_prior_source_and_frozen_authorities(self):
  from compact_slip_audit_guard import before_compact_slip
  from milestone_labels_audit_guard import before_milestone_labels
  a=json.loads((ROOT/'docs/compact-slip-source-hashes.json').read_text())
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  for p,want in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAudits']}.items():self.assertEqual(hashlib.sha256(before_milestone_labels(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_compact_slip(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  with self.assertRaises(AssertionError):before_compact_slip('web/points.js',(ROOT/'web/points.js').read_bytes()+b'\n// unrelated drift')

class MilestoneLabelsTests(unittest.TestCase):
 def test_exact_contract_delta_preserves_prior_source_and_frozen_authorities(self):
  from milestone_labels_audit_guard import before_milestone_labels
  from runtime_influence_audit_guard import before_runtime_influence
  a=json.loads((ROOT/'docs/milestone-labels-source-hashes.json').read_text())
  self.assertEqual(a['preservedFrozen'],json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles'])
  for p,want in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAudits']}.items():self.assertEqual(hashlib.sha256(before_runtime_influence(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_milestone_labels(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  with self.assertRaises(AssertionError):before_milestone_labels('fanline_feed.py',(ROOT/'fanline_feed.py').read_bytes()+b'\n# unrelated drift')

class RuntimeInfluenceTests(unittest.TestCase):
 def test_live_reader_identities_match_current_source_without_historical_projection(self):
  audit=json.loads((ROOT/'docs/courtside-influence-map.json').read_text())
  for component in audit['components']:
   for path,want in component.get('sourceHashes',{}).items():
    self.assertEqual(hashlib.sha256((ROOT/path).read_bytes()).hexdigest(),want,(component['id'],path))
 def test_narrow_identity_review_preserves_historical_audits_and_frozen_authorities(self):
  from runtime_influence_audit_guard import before_runtime_influence
  from fanduel_cache_audit_guard import before_fanduel_cache
  a=json.loads((ROOT/'docs/runtime-influence-source-hashes.json').read_text())
  for p,want in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAudits']}.items():self.assertEqual(hashlib.sha256(before_fanduel_cache(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_runtime_influence(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  with self.assertRaises(AssertionError):before_runtime_influence('docs/courtside-influence-map.json',(ROOT/'docs/courtside-influence-map.json').read_bytes()+b'\n')

class FanDuelCacheRecoveryTests(unittest.TestCase):
 def test_recovery_delta_preserves_historical_audits_and_frozen_authorities(self):
  from fanduel_cache_audit_guard import before_fanduel_cache
  from sweat_score_audit_guard import before_sweat_score
  a=json.loads((ROOT/'docs/fanduel-cache-source-hashes.json').read_text())
  for p,want in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAudits']}.items():self.assertEqual(hashlib.sha256(before_sweat_score(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_fanduel_cache(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  with self.assertRaises(AssertionError):before_fanduel_cache('fanline_feed.py',(ROOT/'fanline_feed.py').read_bytes()+b'\n# unrelated drift')

class SweatScorePresentationTests(unittest.TestCase):
 def test_exact_presentation_scope_preserves_models_and_prior_audits(self):
  from sweat_score_audit_guard import before_sweat_score
  from shadow_collection_audit_guard import before_shadow_collection
  a=json.loads((ROOT/'docs/sweat-score-source-hashes.json').read_text())
  for p,want in {**a['sourceHashes'],**a['preservedFrozen'],**a['preservedAudits']}.items():self.assertEqual(hashlib.sha256(before_shadow_collection(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  for p,want in a['priorHashes'].items():self.assertEqual(hashlib.sha256(before_sweat_score(p,(ROOT/p).read_bytes())).hexdigest(),want,p)
  with self.assertRaises(AssertionError):before_sweat_score('web/points.js',(ROOT/'web/points.js').read_bytes()+b'\n// unrelated drift')
