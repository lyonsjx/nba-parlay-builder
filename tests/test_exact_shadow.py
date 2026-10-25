import unittest,tempfile,copy,math
from pathlib import Path
from datetime import timedelta
from exact_shadow import ExactShadow
from sgp_validation import contract
import json
from test_shadow import NOW,history,leg,final
class ExactTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.legs=[leg(),leg('2')];self.store=ExactShadow(Path(self.tmp.name)/'exact.sqlite3',lambda pid,s,k:history()[0 if s=='2026-27' else 1],lambda gid,refresh=False:final(self.legs)[gid],clock=lambda:NOW)
  def enc(v):return json.dumps(v,separators=(',',':'))
  ticket_id=enc(sorted(enc([enc(list(contract(l)[:4])),l['threshold']]) for l in self.legs))
  self.job={'id':'job','slate':'2026-10-22','settings':{'book':'fanduel','strategy':'standard','funding':'cash','legCount':2,'lockedLegs':[]},'result':{'optimizerVersion':'exact-v1','selectionPolicyVersion':'policy-v1','primary':{'id':ticket_id,'legs':self.legs},'alternatives':[]}}
 def tearDown(self):self.tmp.cleanup()
 def test_exact_outputs_have_durable_receipts_and_pair_after_settlement(self):
  receipt=self.store.capture(self.job);self.assertEqual(receipt['supported'],1);self.assertEqual(self.store.capture(self.job)['stored'],1);self.assertEqual(len(self.store.store.records()),1);self.assertEqual(self.store.report()['primary'],1)
  self.store.settler.run_once(NOW+timedelta(days=1));c=self.store.report()['cohorts'][0];self.assertEqual(c['pairedSettled'],1);self.assertEqual(c['milestoneScores']['baseline']['n'],2)
 def test_unavailable_challenger_keeps_baseline_capture(self):
  self.store.history=lambda *args:None;self.store.capture(self.job);r=self.store.report();self.assertEqual(r['primary'],1);self.assertEqual(r['supportedPrimary'],0)
 def test_expired_ticket_never_enters_prospective_primary(self):
  self.store.clock=lambda:NOW+timedelta(days=1);self.store.capture(self.job);self.assertEqual(self.store.report()['primary'],0)
 def test_crash_without_receipt_cannot_be_repaired_by_retry(self):
  self.store.capture(self.job)
  with self.store.store.connect() as db:db.execute('DELETE FROM pilot_commits');db.execute('UPDATE forecasts SET is_primary=0')
  self.store.capture(self.job);self.assertEqual(self.store.report()['primary'],0)
 def test_optimizer_and_bonus_cohorts_are_separate_and_inputs_immutable(self):
  old=copy.deepcopy(self.job);self.store.capture(self.job);self.job['id']='new';self.job['settings']['funding']='bonus';self.store.capture(self.job);self.assertEqual(len(self.store.report()['cohorts']),2);self.assertEqual(old['result'],self.job['result'])

 def test_low_minutes_outside_training_support_are_withheld(self):
  from recommendations import assess_leg,model_context
  cur,old=history()
  for g in old['games']:g['MIN']=10
  self.store.history=lambda pid,s,k:cur if s=='2026-27' else old
  for l in self.legs:l['recommendation']=assess_leg(l,model_context('2026-10-22',{'id':l['gameId']}),cur,old,now=NOW)
  self.store.capture(self.job);r=self.store.store.records()[0];self.assertEqual(r['challenger']['status'],'unavailable');self.assertEqual(r['challenger']['legs'][0]['reason'],'outside_historical_minutes_support')
