import copy
from datetime import date,timedelta
import hashlib
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np

from joint_data import DEFAULT_SETTINGS,generate_season,pregame_legs,grade_ticket,independence,sample_ticket,relationship,write_jsonl,read_jsonl,stable_seed
from joint_models import features,fit_logistic,logistic_predict,fit_simulation,GameSimulator,estimate_joint_probability,save_model,load_model,FEATURE_NAMES
from joint_evaluation import calibration,score,paired_interval,pair_statistics
from joint_backtest import development,holdout
from recommendations import assess_leg,model_context


def game(identity,day,team='A',opponent='B',i=0):
    return {'id':identity,'date':day,'team':team,'opponent':opponent,'venue':'home','MIN':30,
        'PTS':25 if i%7 else 10,'REB':8 if i%6 else 2,'AST':6 if i%8 else 1,'FG3M':3 if i%5 else 0,'opportunities':18}


def fixture_data():
    prior={};current={}
    for match in range(2):
        for side in range(2):
            team=f'{match}{side}';opponent=f'{match}{1-side}'
            for member in range(4):
                player=f'{team}{member}'
                prior[player]=[game('p'+str(i),(date(2024,4,30)-timedelta(days=i)).isoformat(),team,opponent,i) for i in range(30)]
                current[player]=[game(f'g{match}-{d}',f'2024-10-{22+d}',team,opponent,member+d) for d in range(3)]
    return current,prior


def leg(player='p',metric='PTS',game_id='g',team='A',p=.8):
    return {'gameId':game_id,'playerId':player,'team':team,'metric':metric,'threshold':20 if metric=='PTS' else 2,
        'probability':p,'recentMean':25,'relativeDifficulty':.8,'recentMinutes':30,'opportunitiesPerMinute':.6}


class JointDatasetTests(unittest.TestCase):
    def settings(self):return {**DEFAULT_SETTINGS,'replicates':1,'sixSevenReplicates':1}
    def test_future_and_current_results_cannot_change_own_or_earlier_ticket_selection(self):
        current,prior=fixture_data();original,_,_=generate_season(current,prior,self.settings())
        changed=copy.deepcopy(current)
        for games in changed.values():
            for g in games:
                if g['date']>='2024-10-23':g.update(PTS=0,REB=0,AST=0,FG3M=0,MIN=1)
        modified,_,_=generate_season(changed,prior,self.settings())
        for day in ('2024-10-22','2024-10-23'):
            a=[(r['id'],r['legs'],r['independence']) for r in original if r['date']==day]
            b=[(r['id'],r['legs'],r['independence']) for r in modified if r['date']==day]
            self.assertEqual(a,b)
        self.assertTrue(all(l['latestHistoryDate']<r['date'] for r in original for l in r['legs']))
    def test_actual_participant_universe_does_not_define_pregame_candidates(self):
        current,prior=fixture_data();original,_,_=generate_season(current,prior,self.settings())
        deleted=copy.deepcopy(current);deleted.pop('000')
        modified,_,_=generate_season(deleted,prior,self.settings())
        a=[(r['id'],r['legs']) for r in original if r['date']=='2024-10-22']
        b=[(r['id'],r['legs']) for r in modified if r['date']=='2024-10-22'];self.assertEqual(a,b)
        missing=[r for r in modified if r['date']=='2024-10-22' and any(l['playerId']=='000' for l in r['legs'])]
        self.assertTrue(missing);self.assertTrue(all(r['outcome'] is None for r in missing))
    def test_same_date_inputs_are_rejected_and_prior_overlap_is_rejected(self):
        current,prior=fixture_data();fixture={'id':'g','date':'2024-10-22','teams':('00','01')}
        with self.assertRaisesRegex(ValueError,'strictly precede'):pregame_legs('000',fixture,[current['000'][0]],prior['000'],self.settings())
        prior['000'][0]['date']='2024-10-22'
        with self.assertRaisesRegex(ValueError,'overlaps'):generate_season(current,prior,self.settings())
    def test_reproducible_sampling_all_sizes_and_all_relationships(self):
        current,prior=fixture_data();a,_,counts=generate_season(current,prior,self.settings());b,_,_=generate_season(current,prior,self.settings())
        self.assertEqual(a,b);self.assertEqual({len(r['legs']) for r in a},set(range(2,9)))
        self.assertEqual(set(c for r in a for c in r['samplingCategories']),{'same_player','teammates','opponents','cross_game','mixed_slate'})
        self.assertEqual(len({r['id'] for r in a}),len(a));self.assertGreater(counts['structurallyUnavailable'],0)
        for row in a:
            self.assertEqual(len({(l['playerId'],l['metric']) for l in row['legs']}),len(row['legs']))
            self.assertTrue(all(l['probability']<=.95 for l in row['legs']))
    def test_production_marginal_matches_shared_posterior_with_role_change(self):
        current,prior=fixture_data();history=prior['000'];fixture={'id':'0022400001','date':'2024-10-22','teams':('00','01')}
        for changed in (False,True):
            past=copy.deepcopy(history)
            if changed:
                
                for g in past:g['team']='OLD'
            earlier=[game('earlier','2024-10-20','00','01',i=1)] if changed else []
            legs=pregame_legs('000',fixture,earlier,past,self.settings())
            self.assertTrue(legs)
            for l in legs:
                from datetime import datetime
                now=datetime.fromisoformat('2024-10-22T18:00:00+00:00')
                quote={'metric':l['metric'],'threshold':l['threshold'],'team':'00','startsAt':'2024-10-22T23:00:00Z','gameStatus':1,'decimal':2,'breakEven':50,'checkedAt':now.isoformat()}
                actual=assess_leg(quote,model_context(fixture['date'],fixture),{'games':earlier},{'games':past},now=now)
                self.assertEqual(actual['roleChanged'],changed)
                self.assertAlmostEqual(l['probability'],actual['estimatedHit']/100)
    def test_grading_requires_all_players_and_stats_even_when_another_leg_missed(self):
        legs=[leg('a'),leg('b')];observed={('g','a'):game('g','2024-10-22',i=1),('g','b'):game('g','2024-10-22',i=1)}
        self.assertEqual(grade_ticket(legs,observed),1);observed[('g','a')]['PTS']=0;self.assertEqual(grade_ticket(legs,observed),0)
        del observed[('g','b')];self.assertIsNone(grade_ticket(legs,observed))
        observed[('g','b')]=game('g','2024-10-22',i=1);observed[('g','b')]['PTS']=None;self.assertIsNone(grade_ticket(legs,observed))
        observed[('g','b')]['PTS']=25;observed[('g','b')]['MIN']=float('nan');self.assertIsNone(grade_ticket(legs,observed))
    def test_exact_independence_and_relationship_types(self):
        a=leg();self.assertAlmostEqual(independence([a,leg('b',p=.7)]),.56)
        for b,expected in [(leg(metric='AST'),'same_player'),(leg('b'),'teammates'),(leg('b',team='B'),'opponents'),(leg('b',game_id='g2'),'cross_game')]:self.assertEqual(relationship(a,b),expected)
        with self.assertRaises(ValueError):independence([leg(p=float('nan'))])
    def test_compressed_archive_is_byte_reproducible_and_lossless(self):
        with TemporaryDirectory() as folder:
            a=Path(folder)/'a.gz';b=Path(folder)/'b.gz';rows=[{'date':'2024-10-22','outcome':None,'p':.7}]
            write_jsonl(a,rows);write_jsonl(b,rows);self.assertEqual(a.read_bytes(),b.read_bytes());self.assertEqual(read_jsonl(a),rows)


class JointModelTests(unittest.TestCase):
    def training(self):
        rows=[]
        for i in range(100):
            legs=[leg('a',p=.7+(i%3)*.03),leg('a' if i%2 else 'b',metric='AST',p=.8)]
            rows.append({'date':(date(2024,10,22)+timedelta(days=i//5)).isoformat(),'legs':legs,'independence':independence(legs),'outcome':int(i%5!=0)})
        return rows
    def test_outcomes_are_not_features_and_fitted_parameters_round_trip(self):
        rows=self.training();X=features(rows[0]['legs']);self.assertEqual(len(X),len(FEATURE_NAMES))
        changed=copy.deepcopy(rows[0]);changed['outcome']=1-changed['outcome'];self.assertTrue(np.array_equal(X,features(changed['legs'])))
        model=fit_logistic(rows,.01)
        with TemporaryDirectory() as folder:
            path=Path(folder)/'model.json';save_model(path,model);loaded=load_model(path)
            self.assertEqual(model,loaded);self.assertEqual(logistic_predict(model,rows[0]['legs']),logistic_predict(loaded,rows[0]['legs']))
        for row in rows:
            p=logistic_predict(model,row['legs']);self.assertGreaterEqual(p,max(0,sum(l['probability'] for l in row['legs'])-1));self.assertLessEqual(p,.8)
    def test_small_sample_models_refuse_unsupported_fits(self):
        with self.assertRaisesRegex(ValueError,'Insufficient'):fit_logistic(self.training()[:4])
        with self.assertRaisesRegex(ValueError,'Insufficient'):fit_simulation([])
    def test_simulation_covariance_psd_marginals_and_known_correlated_pair(self):
        matrix=np.eye(4);matrix[0,1]=matrix[1,0]=.6
        model={'modelId':'game-simulation-v1','metrics':['PTS','REB','AST','FG3M'],'individual':matrix.tolist(),'team':np.zeros((4,4)).tolist(),'game':np.zeros((4,4)).tolist(),'draws':16384,'seed':11}
        sim=GameSimulator(model);legs=[leg(metric='PTS',p=.5),leg(metric='REB',p=.5)]
        cov=sim.covariance(legs);self.assertTrue(np.all(np.linalg.eigvalsh(cov)>0));self.assertTrue(np.allclose(np.diag(cov),1))
        self.assertAlmostEqual(sim.predict(legs),.25+math.asin(.6)/(2*math.pi),delta=.015)
        self.assertEqual(sim.predict(legs),GameSimulator(model).predict(legs))
        self.assertAlmostEqual(sim.predict([leg('a',p=.8),leg('b',game_id='g2',p=.7)]),.56)
        p=sim.predict(legs);self.assertGreaterEqual(sim.predict([legs[0],{**legs[1],'probability':.7}]),p)
    def test_fitted_factor_matrices_are_valid_and_serialize(self):
        rng=np.random.default_rng(3);residuals=[]
        for g in range(35):
            shared=rng.normal(size=4)*.2
            for p in range(6):residuals.append({'gameId':str(g),'date':(date(2024,10,22)+timedelta(days=g)).isoformat(),'team':'A' if p<3 else 'B','playerId':str(p),'z':(shared+rng.normal(size=4)).tolist()})
        model=fit_simulation(residuals,.5,256,10);sim=GameSimulator(model);legs=[leg('a'),leg('a',metric='REB'),leg('b',metric='AST'),leg('c',team='B',metric='FG3M')]
        self.assertGreaterEqual(np.linalg.eigvalsh(sim.covariance(legs)).min(),-1e-9);self.assertTrue(np.allclose(np.diag(sim.covariance(legs)),1))
        result=estimate_joint_probability(legs,{'model':model});self.assertEqual(result['modelId'],'game-simulation-v1');self.assertTrue(0<=result['probability']<=.8)
    def test_holdout_refuses_changed_code_and_development_refuses_retuning_after_holdout(self):
        with TemporaryDirectory() as folder:
            output=Path(folder);(output/'frozen-models.json').write_text(json.dumps({'settings':DEFAULT_SETTINGS,'sourceHashes':{}}))
            with self.assertRaisesRegex(ValueError,'changed after freezing'):holdout(output)
            (output/'results.json').write_text('{}')
            with self.assertRaisesRegex(ValueError,'already been evaluated'):development(output,DEFAULT_SETTINGS)


class JointEvaluationTests(unittest.TestCase):
    def test_correct_brier_log_loss_calibration_and_end_bins(self):
        s=score([.25,.75],[0,1]);self.assertAlmostEqual(s['brier'],.0625);self.assertAlmostEqual(s['logLoss'],-math.log(.75));self.assertAlmostEqual(s['ece'],.25)
        bins=calibration([0,1],[0,1]);self.assertEqual(bins[0]['n'],1);self.assertEqual(bins[-1]['n'],1)
        with self.assertRaises(ValueError):calibration([float('nan')],[0])
    def test_week_blocks_keep_duplicate_overlapping_tickets_together(self):
        dates=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(70) for _ in range(3)]
        result=paired_interval(dates,[-.01]*len(dates),repetitions=50)
        for k in ('difference','lower','upper'):self.assertAlmostEqual(result[k],-.01)
        self.assertEqual(result['blockWeeks'],2);self.assertLess(result['calendarWeeks'],len(dates))
        self.assertEqual(result,paired_interval(dates,[-.01]*len(dates),repetitions=50))
        self.assertIsNone(paired_interval(['2025-01-01'],[.1]))
    def test_pair_smoothing_small_cells_stay_finite(self):
        r=pair_statistics([0,0,0,0]);self.assertAlmostEqual(r['pA'],.5);self.assertAlmostEqual(r['pAB'],.25);self.assertAlmostEqual(r['lift'],1)
        r=pair_statistics([5,0,0,5]);self.assertGreater(r['lift'],1);self.assertLess(r['pBgivenA'],1)


class JointAdditionalControlsTests(unittest.TestCase):
    def test_calibration_control_uses_no_dependency_features_and_round_trips(self):
        rows=JointModelTests().training();model=fit_logistic(rows,.001,calibration_only=True)
        self.assertEqual(model['modelId'],'calibrated-independence-v1');self.assertEqual(model['featureNames'],['legs','baselineLogit'])
        a=rows[0]['legs'];b=[{**l,'playerId':'different'+str(i),'gameId':'different'+str(i),'team':'different'+str(i)} for i,l in enumerate(a)]
        self.assertEqual(logistic_predict(model,a),logistic_predict(model,b))
        with TemporaryDirectory() as folder:
            path=Path(folder)/'model.json';save_model(path,model);self.assertEqual(load_model(path),model)
    def test_dependency_analysis_refuses_to_classify_sparse_pairs_and_deduplicates(self):
        from joint_evaluation import dependency_analysis
        row={'date':'2025-01-01','legs':[leg('a'),leg('b',metric='REB')],'legOutcomes':[1,1]}
        settings={**DEFAULT_SETTINGS,'bootstrapRepetitions':20}
        groups,counts=dependency_analysis([row,row],'2024-25',settings)
        self.assertEqual(counts['distinctGradedPairs'],1)
        for group in groups:self.assertEqual(group['pairs'],1);self.assertEqual(group['classification'],'insufficient support');self.assertIsNone(group['associationLower'])


if __name__=='__main__':unittest.main()
