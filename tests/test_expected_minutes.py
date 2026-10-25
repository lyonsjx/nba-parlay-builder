"""Availability, cross-fitting, uncertainty and scoring tests for offline study."""
from copy import deepcopy
from datetime import date,timedelta
import json,unittest
import numpy as np
from expected_minutes_data import player_features,FEATURES
from expected_minutes_model import fit_minutes,predict_minutes,Residuals,minutes_features,fit_probability,predict_probability,PROB_METHODS
from expected_minutes_research import forecast_uncertainty,minute_score,minute_comparison


def game(i,minute=30,team='AAA'):
    return {'date':(date(2024,1,1)+timedelta(days=i)).isoformat(),'id':str(i),'team':team,'MIN':minute}
def history():return [game(i,30+i%3) for i in reversed(range(12))]
def sample(n=180):
    rng=np.random.default_rng(72);X=rng.normal(size=(n,len(FEATURES)));last10=rng.uniform(20,38,n)
    return {'X':X,'actual':np.clip(last10+2*X[:,0]+rng.normal(0,3,n),1,55),'last10':last10,'last5':last10+1,'season_blend':last10-1,
        'date':np.array([(date(2024,1,1)+timedelta(days=i%80)).isoformat() for i in range(n)]),
        'player':np.array([str(i%40) for i in range(n)]),'game':np.array([str(i) for i in range(n)]),'role':np.array(['stable']*n)}
def prob_sample():
    d=sample();n=len(d['actual']);d.update(p=np.linspace(.2,.95,n),y=(np.arange(n)%4!=0).astype(int),
      minutesX=np.zeros((n,6)),pointX=np.zeros((n,3)),roleX=np.zeros((n,5)),contextX=np.zeros((n,2)),contextNames=['context_a','context_b'])
    return d

class Features(unittest.TestCase):
    def features(self,cur=None,prior=None,team='AAA'):
        return player_features(history() if cur is None else cur,[] if prior is None else prior,'2025-01-01',team,'2024-12-31')
    def test_previous_current_and_recent_means(self):
        cur=history();prior=[{**g,'date':g['date'].replace('2024','2023'),'MIN':24} for g in cur]
        x,b,role,through=self.features(cur,prior);self.assertEqual(b['previous_season'],24);self.assertAlmostEqual(b['last10'],np.mean([g['MIN'] for g in cur[:10]]));self.assertEqual(x[FEATURES.index('prior_missing')],0)
    def test_missing_prior_uses_explicit_indicator_and_recent_fallback(self):
        x,b,_,_=self.features();self.assertEqual(x[FEATURES.index('prior_missing')],1);self.assertEqual(b['previous_season'],b['last10'])
    def test_missing_current_uses_prior_without_zero_minutes(self):
        x,b,_,_=self.features([],history());self.assertEqual(x[FEATURES.index('current_missing')],1);self.assertGreater(b['current_season'],0)
    def test_same_date_and_future_player_history_rejected(self):
        for day in ('2025-01-01','2025-01-02'):
            cur=history();cur[0]['date']=day;self.assertRaises(ValueError,self.features,cur)
    def test_same_date_team_rest_rejected(self):self.assertRaises(ValueError,player_features,history(),[],'2025-01-01','AAA','2025-01-01')
    def test_low_or_nonfinite_earlier_minutes_rejected(self):
        for value in (0,float('nan')):
            cur=history();cur[0]['MIN']=value;self.assertRaises(ValueError,self.features,cur)
    def test_insufficient_history_rejected(self):self.assertRaises(ValueError,self.features,history()[:9])
    def test_order_invariant(self):
        a=self.features(history());b=self.features(list(reversed(history())));np.testing.assert_array_equal(a[0],b[0]);self.assertEqual(a[1:],b[1:])
    def test_team_change_does_not_require_current_game_stats(self):
        x,b,role,_=self.features(team='BBB');self.assertEqual(role,'new_team');self.assertEqual(x[11],1);self.assertEqual(x[13],0);self.assertEqual(x[28],1)
    def test_role_stability_and_shift_categories(self):
        pri=[{**g,'date':g['date'].replace('2024','2023'),'MIN':25} for g in history()]
        self.assertEqual(self.features([game(i,34) for i in reversed(range(12))],pri)[2],'minutes_up')
        self.assertEqual(self.features([game(i,17) for i in reversed(range(12))],pri)[2],'minutes_down')
        self.assertEqual(self.features([game(i,25) for i in reversed(range(12))],pri)[2],'stable')
    def test_exact_ewma_weights(self):
        cur=history();_,b,_,_=self.features(cur);w=.85**np.arange(10);self.assertAlmostEqual(b['ewma10'],np.dot(w,[g['MIN'] for g in cur[:10]])/w.sum())
    def test_rest_is_capped_calendar_gap_not_medical_label(self):
        x,_,_,_=self.features();self.assertEqual(x[18],14);self.assertEqual(x[19],1);self.assertFalse(any('injur' in s for s in FEATURES))

class Regression(unittest.TestCase):
    def test_regularized_and_robust_fits_converge(self):
        d=sample()
        for method in ('ridge','huber'):
            m=fit_minutes(d,method,.1);p=predict_minutes(m,d);self.assertTrue(np.isfinite(p).all());self.assertTrue(((p>=0)&(p<=48)).all())
    def test_json_roundtrip(self):
        d=sample();m=fit_minutes(d,'ridge',.1);np.testing.assert_array_equal(predict_minutes(m,d),predict_minutes(json.loads(json.dumps(m)),d))
    def test_target_actual_minutes_not_used_in_prediction(self):
        d=sample();m=fit_minutes(d,'ridge',.1);before=predict_minutes(m,d);d['actual'][:]=60;np.testing.assert_array_equal(before,predict_minutes(m,d))
    def test_point_constraints_and_simple_baseline(self):
        d=sample();d['last10'][0]=100;d['last10'][1]=-10;p=predict_minutes({'method':'last10'},d);self.assertEqual(p[0],48);self.assertEqual(p[1],0)
    def test_unknown_regression_rejected(self):self.assertRaises(ValueError,fit_minutes,sample(),'unknown',.1)

class Uncertainty(unittest.TestCase):
    def bank(self):return Residuals([('2023-01-01','stable',float(x)) for x in np.linspace(-2,2,200)])
    def test_same_date_calibration_rejected(self):self.assertRaises(ValueError,self.bank().distribution,'2023-01-01','stable',30,4)
    def test_sparse_calibration_rejected(self):self.assertRaises(ValueError,Residuals().distribution,'2024-01-01','stable',30,4)
    def test_width_grows_with_historical_variability(self):
        bank=self.bank();a=bank.distribution('2024-01-01','stable',30,3);b=bank.distribution('2024-01-01','stable',30,6);self.assertGreater(b[2]-b[1],a[2]-a[1])
    def test_role_specific_pool_and_fallback(self):
        bank=self.bank();a=bank.distribution('2024-01-01','stable',30,4);b=bank.distribution('2024-01-01','new_team',30,4);self.assertEqual(a[3],200);np.testing.assert_array_equal(a[0],b[0])
    def test_prediction_interval_bounds(self):
        bank=self.bank();a=bank.distribution('2024-01-01','stable',48,40);self.assertTrue(((a[0]>=0)&(a[0]<=60)).all());self.assertGreaterEqual(a[1],0);self.assertLessEqual(a[2],60)
    def test_target_date_errors_committed_after_all_forecasts(self):
        d=sample(4);d['date'][:]='2024-02-01';point=np.full(4,30.);a=forecast_uncertainty(d,point,self.bank(),True);other=deepcopy(d);other['actual'][:]=100;b=forecast_uncertainty(other,point,self.bank(),True)
        for key in ('draws','lower','upper','calibrationThrough'):np.testing.assert_array_equal(a[key],b[key])
        self.assertTrue((a['calibrationThrough']<d['date']).all())
    def test_asymmetric_empirical_errors_are_not_forced_gaussian(self):
        bank=Residuals([('2023-01-01','stable',float(x)) for x in np.arange(200)/100]);draws,lo,hi,_,_=bank.distribution('2024-01-01','stable',20,3);self.assertGreater(lo,20)
    def test_projection_distribution_features_are_nonlinear(self):
        d=sample(2);draws=np.array([[20]*10,[50]*10]);unc,point,role=minutes_features(d,draws,np.array([15,40]),np.array([25,60]),np.array([20,50]));self.assertEqual(unc.shape,(2,6));self.assertTrue((abs(unc[:,0])<=1).all());self.assertTrue(((unc[:,2:4]>=0)&(unc[:,2:4]<=1)).all());self.assertEqual(role.shape,(2,5))

class ProbabilityAndScores(unittest.TestCase):
    def test_every_probability_method_zero_correction_preserves_bayesian(self):
        d=prob_sample()
        for kind in PROB_METHODS:
            model=fit_probability(d,kind,.1);model['coefficients']=[0.]*len(model['coefficients']);np.testing.assert_allclose(predict_probability(model,d),d['p'],atol=1e-14)
    def test_threshold_monotonicity_for_all_methods(self):
        d=prob_sample()
        for kind in PROB_METHODS:
            model=fit_probability(d,kind,.01);self.assertTrue((np.diff(predict_probability(model,d))>=0).all())
    def test_probability_schema_guard(self):
        d=prob_sample();m=fit_probability(d,'combined',.1);d['contextNames']=['wrong','context_b'];self.assertRaises(ValueError,predict_probability,m,d)
    def test_minutes_error_scores(self):
        s=minute_score(np.array([20,30]),np.array([22,26]));self.assertEqual(s['mae'],3);self.assertAlmostEqual(s['rmse'],np.sqrt(10));self.assertEqual(s['bias'],-1)
    def test_paired_grouped_zero_difference(self):
        d=sample();c=minute_comparison(d,d['last10'],d['last10']);self.assertEqual(c['maeDifference'],0);self.assertEqual(c['rmseDifference'],0)
        for value in c['intervals'].values():self.assertEqual(value['mae'],[0.,0.]);self.assertEqual(value['rmse'],[0.,0.])

if __name__=='__main__':unittest.main()
