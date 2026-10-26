"""Report-local reuse must preserve scores and observe every subsequent correction."""
from copy import deepcopy
import unittest
from unittest.mock import patch
import test_shadow_pilot as fixtures
import shadow_pilot_evaluation as evaluation

class NoReuse(dict):
 def __contains__(self,key):return False

class ReportReuseTests(unittest.TestCase):
 setUp=fixtures.PilotArchiveTests.setUp
 tearDown=fixtures.PilotArchiveTests.tearDown
 archive=fixtures.PilotArchiveTests.archive
 def rows(self):
  result=[]
  for i,kind in enumerate(('original','expanded','outside')):
   _,row,_=self.archive(kind,offset=i*10)
   row.update(state='won' if i%2 else 'lost',settlement={'outcome':i%2})
   row['collection']={'origin':'automated' if i<2 else 'manual','trigger':'scheduled'}
   self.assertTrue(evaluation.prospective(row));result.append(row)
  return result
 def test_identical_output_with_fewer_cohort_evaluations(self):
  rows=self.rows();before=deepcopy(rows)
  with patch.object(evaluation,'cohort',wraps=evaluation.cohort) as calls:
   expected=evaluation.summary(rows,_cohorts=NoReuse());uncached=calls.call_count;calls.reset_mock()
   actual=evaluation.summary(rows);reused=calls.call_count
  self.assertEqual(actual,expected);self.assertLess(reused,uncached/2);self.assertEqual(rows,before)
 def test_next_report_observes_settlement_correction_and_deleted_record(self):
  rows=self.rows();before=evaluation.summary(rows)
  rows[0].update(state='won',settlement={'outcome':1})
  after=evaluation.summary(rows)
  self.assertNotEqual(before['cohorts'],after['cohorts'])
  self.assertEqual(after,evaluation.summary(rows,_cohorts=NoReuse()))
  rows.pop();self.assertEqual(evaluation.summary(rows)['collection']['primary'],2)
 def test_report_sections_are_independent_mutable_values(self):
  report=evaluation.summary(self.rows());same=report['cohorts']['2 legs'];other=report['cohorts'][evaluation.COHORTS[0]]
  self.assertEqual(same,other);same['models']['A']['n']=-99
  self.assertNotEqual(same,other)

if __name__=='__main__':unittest.main()
