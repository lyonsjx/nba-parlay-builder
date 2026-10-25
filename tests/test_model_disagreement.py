import copy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import numpy as np
from model_disagreement import align_predictions, cohort, contrast, digest, probability, spread, support
from disagreement_research import Inputs, exact_leg_rows, read_snapshot, sha


def event(i=0, **changes):
    r={'id':str(i),'unit':'individual','date':'2025-11-01','players':[str(i)],'games':['g'],
       'outcome':1,'category':'PTS','models':{'bayesian':.8,'candidate':.7},'flags':{}}
    return {**r,**changes}


class ComparablePredictionTests(unittest.TestCase):
    def row(self,**kw):
        return {'unit':'individual','event':'same','cutoff':'2026-10-24T18:00:00Z',
          'informationHash':'snapshot','model':'a','probability':.8,**kw}
    def test_identical_event_and_cutoff(self):
        rows=[self.row(),self.row(model='b')];paired,audit=align_predictions(rows,['a','b'])
        self.assertEqual(len(paired),1);self.assertEqual(audit['incompleteGroups'],0)
    def test_individual_never_paired_with_joint(self):
        paired,a=align_predictions([self.row(),self.row(unit='joint',model='b')],['a','b'])
        self.assertFalse(paired);self.assertEqual(a['incompleteGroups'],2)
    def test_cutoff_mismatch_not_nearest_join(self):
        p,_=align_predictions([self.row(),self.row(model='b',cutoff='2026-10-24T18:00:01Z')],['a','b'])
        self.assertFalse(p)
    def test_snapshot_mismatch_not_paired(self):
        p,_=align_predictions([self.row(),self.row(model='b',informationHash='different')],['a','b']);self.assertFalse(p)
    def test_different_contract_not_paired(self):
        p,_=align_predictions([self.row(),self.row(model='b',event='other_threshold')],['a','b']);self.assertFalse(p)
    def test_duplicate_requires_explicit_snapshot_selection(self):
        with self.assertRaises(ValueError):align_predictions([self.row(),self.row()],['a'])
    def test_missing_identity_rejected(self):
        for k in ('unit','event','cutoff','informationHash'):
            with self.subTest(k=k),self.assertRaises(ValueError):align_predictions([self.row(**{k:''})],['a'])
    def test_nonprobabilities_rejected(self):
        for p in (float('nan'),float('inf'),-1,1.1,None,True):
            self.assertFalse(probability(p))
            with self.assertRaises(ValueError):align_predictions([self.row(probability=p)],['a'])


class DisagreementTests(unittest.TestCase):
    def test_exact_absolute_relative_and_range(self):
        d=spread({'a':.8,'b':.6,'c':.9},'a');self.assertAlmostEqual(d['range'],.3)
        self.assertAlmostEqual(d['absoluteFromBaseline'],.2);self.assertAlmostEqual(d['relativeFromBaseline'],.25)
        self.assertEqual(d['minimumModels'],['b']);self.assertEqual(len(d['pairs']),3)
    def test_relative_near_zero_withheld(self):
        self.assertIsNone(spread({'a':0.,'b':.05},'a')['relativeFromBaseline'])
        self.assertIsNone(spread({'a':.99,'b':.9},'a')['relativeFromBaseline'])
    def test_tied_minimum_not_independent_vote(self):
        d=spread({'A':.8,'B':.7,'C':.7,'H':.7},'A');self.assertEqual(d['minimumModels'],['B','C','H'])
        self.assertAlmostEqual(d['range'],.1)
    def test_missing_support_not_imputed(self):
        self.assertFalse(spread({'A':.8,'H':.8},'A',['A','B','C','H'])['complete'])
        s=support([event(models={'A':.8,'H':.8})],['A','B','C','H'])
        self.assertEqual(s['complete'],0);self.assertEqual(s['perModel']['B'],0)
    def test_no_joint_individual_pooling(self):
        with self.assertRaises(ValueError):cohort([event(),event(1,unit='joint')],'bayesian',['bayesian','candidate'])
    def test_no_unpaired_support_scores(self):
        with self.assertRaises(ValueError):cohort([event(models={'bayesian':.8})],'bayesian',['bayesian','candidate'])
    def test_pending_not_a_loss(self):
        with self.assertRaises(ValueError):cohort([event(outcome=None)],'bayesian',['bayesian','candidate'])
    def test_scores_identical_population_and_minimum_not_automatically_best(self):
        d=cohort([event()], 'bayesian',['bayesian','candidate'])
        self.assertAlmostEqual(d['scores']['bayesian']['brier'],.04)
        self.assertAlmostEqual(d['scores']['candidate']['brier'],.09)
        self.assertGreater(d['minimumDiagnostic']['scores']['brier'],d['scores']['bayesian']['brier'])
        self.assertAlmostEqual(d['paired']['candidate']['brier']['strict']['difference'],.05)
    def test_overlap_suppresses_false_precision(self):
        rs=[event(i,date=f'2025-{10+i//28:02}-{1+i%28:02}',players=['same']) for i in range(80)]
        d=cohort(rs,'bayesian',['bayesian','candidate'])
        self.assertEqual(d['overlapComponents'],1)
        self.assertIsNone(d['paired']['candidate']['brier']['strict']['lower'])
        self.assertIsNotNone(d['paired']['candidate']['brier']['2WeekSensitivity'])
    def test_unknown_flags_not_stable(self):
        d=cohort([event()],'bayesian',['bayesian','candidate'])
        self.assertEqual(d['associations']['roleChange']['unknown'],1)
        self.assertEqual(d['associations']['roleChange']['False']['n'],0)
    def test_empty_cohort(self):
        d=cohort([],'bayesian',['bayesian','candidate']);self.assertEqual(d['n'],0);self.assertIsNone(d['meanRange'])
    def test_contrast_is_difference_of_group_means(self):
        r=[event(i) for i in range(4)]
        d=contrast(r,np.array([1.,3.,2.,8.]),np.array([1,1,0,0],bool),np.array([0,0,1,1],bool),np.zeros(4))
        self.assertEqual(d['difference'],-3);self.assertIsNone(d['lower'])
    def test_agreement_can_have_large_error(self):
        d=cohort([event(models={'bayesian':.99,'candidate':.99},outcome=0)],'bayesian',['bayesian','candidate'])
        self.assertEqual(d['meanRange'],0);self.assertGreater(d['scores']['bayesian']['brier'],.98)


class SavedProspectiveTests(unittest.TestCase):
    def fixture(self):
        return {'eligible':True,'capturedAt':'2026-10-24T18:00:00Z','predictedAt':'2026-10-24T18:00:01Z',
          'id':'ticket','book':'fanduel','cohort':{'modelId':'minutes-role-offset-v1','artifactSha256':'hash'},
          'baseline':{'modelId':'season-blend-v1','probabilities':[.8]},
          'legs':[{'id':'leg','gameId':'g','playerId':'p','metric':'PTS','threshold':20,'name':'Test',
            'startsAt':'2026-10-24T19:00:00Z','recommendation':{'version':'season-blend-v1','estimatedHit':80,
                'asOfDate':'2026-10-24','effectiveGames':20}}],
          'challenger':{'legs':[{'legId':'leg','status':'available','probability':.7,'artifactSha256':'hash',
            'context':{'minutesSD':5,'projectedMinutes':30},'provenance':[{'sha256':'old','fetchedAt':'2026-10-24T17:00:00Z'},
              {'sha256':'prior','fetchedAt':'2026-10-24T17:00:00Z'}]}]},
          'settlement':{'legs':[{'id':'leg','status':'won','gameStatus':3}]}}, {'eligible':True,'committedAt':'2026-10-24T18:00:02Z'}
    def test_saved_same_cutoff_leg(self):
        d,r=self.fixture();rows,reason=exact_leg_rows(d,r,'hash');self.assertIsNone(reason)
        self.assertEqual(rows[0]['outcome'],1);self.assertEqual(rows[0]['models'],{'bayesian':.8,'minutes_role':.7})
    def test_missing_receipt_no_reconstruction(self):
        d,r=self.fixture();self.assertFalse(exact_leg_rows(d,None,'hash')[0])
    def test_late_commit_or_prediction_excluded(self):
        for field in ('predictedAt','committedAt'):
            d,r=self.fixture();(d if field=='predictedAt' else r)[field]='2026-10-24T19:00:01Z'
            self.assertFalse(exact_leg_rows(d,r,'hash')[0])
    def test_history_fetched_after_snapshot_excluded(self):
        d,r=self.fixture();d['challenger']['legs'][0]['provenance'][0]['fetchedAt']='2026-10-24T18:00:01Z'
        self.assertEqual(exact_leg_rows(d,r,'hash')[1],'future_or_missing_provenance')
    def test_changed_baseline_excluded(self):
        d,r=self.fixture();d['baseline']['probabilities'][0]=.9
        self.assertEqual(exact_leg_rows(d,r,'hash')[1],'baseline_changed')
    def test_artifact_mismatch_excluded(self):
        d,r=self.fixture();self.assertEqual(exact_leg_rows(d,r,'different')[1],'model_identity')
    def test_contract_mismatch_excluded(self):
        d,r=self.fixture();d['challenger']['legs'][0]['legId']='wrong'
        self.assertEqual(exact_leg_rows(d,r,'hash')[1],'contract_order_mismatch')
    def test_pending_or_nonfinal_not_zero_outcome(self):
        for status,game in [('pending',2),('won',2),('ungradable',3)]:
            d,r=self.fixture();d['settlement']['legs'][0].update(status=status,gameStatus=game)
            self.assertIsNone(exact_leg_rows(d,r,'hash')[0][0]['outcome'])
    def test_source_input_hashes_detect_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'x';p.write_text('before');i=Inputs();i.use(str(p));p.write_text('after')
            with self.assertRaises(ValueError):i.verify()
    def test_only_verified_readonly_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'test.sqlite3'
            with sqlite3.connect(p) as db:db.execute('create table x(value)')
            v={'generation':'test','createdAt':'2026-10-24','verifiedAt':'2026-10-24','databases':{'test.sqlite3':{'integrity':'ok','sha256':sha(p)}}}
            (Path(tmp)/'OFFHOST-VERIFIED.json').write_text(json.dumps(v));before=p.read_bytes()
            db,_=read_snapshot(tmp,'test')
            with self.assertRaises(sqlite3.OperationalError):db.execute('insert into x values (1)')
            db.close();self.assertEqual(before,p.read_bytes())
            v['databases']['test.sqlite3']['sha256']='wrong';(Path(tmp)/'OFFHOST-VERIFIED.json').write_text(json.dumps(v))
            with self.assertRaises(ValueError):read_snapshot(tmp,'test')


if __name__=='__main__':unittest.main()
