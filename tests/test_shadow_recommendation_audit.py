import unittest,copy
from shadow_recommendation_audit import summarize

def record(id='1',book='fanduel',actual=2,threshold=5,primary=True,eligible=True,state='lost'):
    leg={'id':'leg','gameId':'game','gameLabel':'AAA @ BBB','playerId':'player','name':'Player','metric':'PTS','threshold':threshold,'recommendation':{'estimatedHit':85,'effectiveGames':5,'current':{'n':0}}}
    return {'id':id,'book':book,'predictedAt':'2026-10-22T12:00:00Z','slate':'2026-10-22','primary':primary,'eligible':eligible,'state':state,'legs':[leg],
            'search':{'algorithm':'old-beam'},'settlement':{'allGamesFinal':True,'outcome':int(state=='won'),'legs':[{'id':'leg','actual':actual,'status':state}]}}
class AuditTests(unittest.TestCase):
    def test_overlap_is_counted_as_ticket_exposure_not_independent_milestones(self):
        a=record();b=record('2',book='bet365');later=record('3',primary=False)
        r=summarize([later,b,a]);self.assertEqual(r['settledSnapshots'],3);self.assertEqual(r['gradablePrimary'],2)
        self.assertEqual(r['milestones']['n'],1);self.assertEqual(r['dominantMisses'][0]['primaryTicketsAffected'],2)
        self.assertEqual([v['n'] for v in r['byBook']],[1,1]);self.assertEqual(r['primaryTicketsWithUnder10EffectiveGames'],2)
    def test_different_thresholds_are_kept_and_first_capture_is_deterministic(self):
        first=record('a',actual=6,threshold=5,state='won');late=record('b',book='bet365',actual=6,threshold=5,state='won');late['legs'][0]['recommendation']['estimatedHit']=50
        other=record('c',actual=6,threshold=10)
        r=summarize([late,other,first]);self.assertEqual(r['milestones']['n'],2);self.assertEqual(r['milestones']['hits'],1);self.assertAlmostEqual(r['milestones']['predicted'],.85)
    def test_pending_dnp_diagnostics_and_nonprimary_are_excluded(self):
        r=summarize([record('a',state='pending'),record('b',state='ungradable'),record('c',eligible=False),record('d',primary=False)])
        self.assertEqual(r['gradablePrimary'],0);self.assertEqual(r['milestones']['n'],0);self.assertIsNone(r['milestones']['observed'])
    def test_mismatched_grade_or_missing_stat_cannot_be_scored_as_loss(self):
        a=record(actual=10);b=record('b');b['settlement']['legs'][0]['actual']=None
        c=record('c');c['settlement']['allGamesFinal']=False
        r=summarize([a,b,c]);self.assertEqual(len(r['gradingIssues']),3);self.assertEqual(r['gradablePrimary'],0)
    def test_probability_bins_have_no_boundary_double_count(self):
        rows=[]
        for i,p in enumerate([0,60,70,80,90,100]):
            r=record(str(i));r['legs'][0]['playerId']=str(i);r['legs'][0]['recommendation']['estimatedHit']=p;rows.append(r)
        bins=summarize(rows)['calibration'];self.assertEqual([v['n'] for v in bins],[1,1,1,1,2])
    def test_input_snapshots_remain_unchanged(self):
        records=[record()];before=copy.deepcopy(records);summarize(records);self.assertEqual(before,records)
if __name__=='__main__':unittest.main()
