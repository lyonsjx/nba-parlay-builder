"""Leakage, replay, numerical and grouping contracts for offline research."""
from copy import deepcopy
from datetime import date,timedelta
from pathlib import Path
import json,unittest
import numpy as np
from contextual_data import Context,team_games,build_season,FEATURE_NAMES,logical_hash,METRICS
from contextual_model import fit,predict,matrix,FAMILIES
from contextual_evaluation import compare,grouped_interval,overlap_count,take,masks
from recommendations import posterior_parameters,role_context


def team(day,who='AAA',other='BBB',points=110):
    return {'date':day,'id':day,'team':who,'opponent':other,
            'values':(110,100,points,44,25,35,12,3,.5),'duration':48,'possessionsProxy':100}

def game(day,i,value=20,team='AAA'):
    return {'date':day,'id':str(i),'team':team,'opponent':'BBB','venue':'home',
            'MIN':30,'PTS':value,'REB':6,'AST':4,'FG3M':2}

def fixture():
    prior={'1':[game((date(2023,11,1)+timedelta(days=i)).isoformat(),100+i) for i in reversed(range(12))]}
    current={'1':[game('2024-11-02',2,35),game('2024-11-01',1,10)],
             '2':[game('2024-11-01',1,45)]}
    prior['2']=deepcopy(prior['1'])
    tp=[team('2023-11-01'),team('2023-11-01','BBB','AAA')]
    tc=[team('2024-11-01'),team('2024-11-01','BBB','AAA'),team('2024-11-02'),team('2024-11-02','BBB','AAA')]
    return current,prior,tc,tp

def sample(n=400):
    rng=np.random.default_rng(91);p=rng.uniform(.3,.95,n);X=rng.normal(size=(n,len(FEATURE_NAMES)))
    X[:,12]=rng.integers(0,2,n);y=rng.binomial(1,np.clip(p+.08*X[:,0],.01,.99))
    return {'p':p,'X':X,'y':y,'date':np.array([(date(2024,11,1)+timedelta(days=i%80)).isoformat() for i in range(n)]),
            'player':np.array([str(i%40) for i in range(n)]),'game':np.array([str(i) for i in range(n)]),
            'representative':np.ones(n,bool),'currentN':np.arange(n)%40}

class TeamInputs(unittest.TestCase):
    def payload(self):
        rows=[]
        for t,o,pts,wl in [('AAA','BBB',22,'W'),('BBB','AAA',20,'L')]:
            for i in range(5):rows.append({'PLAYER_ID':str(i),'GAME_ID':'1','TEAM_ABBREVIATION':t,'GAME_DATE':'2024-11-01',
             'MATCHUP':f'{t} vs. {o}','WL':wl,'PTS':pts,'REB':8,'AST':5,'FG3M':2,'FG3A':6,'FGA':18,'FTA':4,'OREB':2,'TOV':3,'MIN':48})
        return {'rows':rows}
    def test_reconstruct_paired_proxies(self):
        rows,q=team_games(self.payload());self.assertEqual(q['games'],1);self.assertEqual(q['teamGames'],2)
        self.assertEqual(rows[0]['duration'],48);self.assertAlmostEqual(rows[0]['possessionsProxy'],103.8)
        self.assertAlmostEqual(rows[0]['values'][0],10000/103.8);self.assertEqual(rows[0]['values'][6],10)
    def test_duplicate_rejected(self):
        p=self.payload();p['rows'].append(p['rows'][0]);self.assertRaises(ValueError,team_games,p)
    def test_incomplete_pair_rejected(self):
        p=self.payload();p['rows']=p['rows'][:5];self.assertRaises(ValueError,team_games,p)
    def test_incomplete_minutes_rejected(self):
        p=self.payload();p['rows'][0]['MIN']=1;self.assertRaises(ValueError,team_games,p)
    def test_invalid_result_rejected(self):
        p=self.payload();p['rows'][0]['WL']='L';self.assertRaises(ValueError,team_games,p)
    def test_overtime_normalization(self):
        p=self.payload()
        for r in p['rows']:r['MIN']=53
        rows,_=team_games(p);self.assertEqual(rows[0]['duration'],53);self.assertAlmostEqual(rows[0]['values'][2],100*48/53)

class PregameLeakage(unittest.TestCase):
    def test_same_date_commit_rejected(self):
        c=Context([team('2023-11-01')]);c.commit([team('2024-11-01')]);self.assertRaises(ValueError,c.features,'2024-11-01','AAA','BBB','home')
    def test_future_prior_rejected(self):
        c=Context([team('2025-11-01')]);self.assertRaises(ValueError,c.features,'2024-11-01','AAA','BBB','home')
    def test_lag_and_finite(self):
        c=Context([team('2023-11-01')]);x,d=c.features('2024-11-01','AAA','BBB','away')
        self.assertEqual(len(x),len(FEATURE_NAMES));self.assertEqual(d,'2023-11-01');self.assertTrue(np.isfinite(x).all());self.assertEqual(x[12],0)
    def test_target_and_future_stats_do_not_change_features_or_selection(self):
        a=list(fixture());before,_=build_season(*a);b=deepcopy(a)
        for gs in b[0].values():
            for g in gs:
                if g['date']>='2024-11-02':g.update(PTS=1000,REB=100,AST=100,FG3M=50,MIN=1)
        # Corrupt finals on target date as well: they must not enter that date's context.
        for g in b[2]:
            if g['date']=='2024-11-02':g['values']=(200,150,200,100,100,100,50,90,1)
        after,_=build_season(*b)
        for m in METRICS:
            mask=before[m]['date']=='2024-11-02'
            for key in ('p','X','representative','contextThrough'):np.testing.assert_array_equal(before[m][key][mask],after[m][key][mask])
        self.assertFalse(np.array_equal(before['PTS']['y'],after['PTS']['y']))
    def test_same_date_sibling_final_does_not_enter_context(self):
        a=list(fixture());before,_=build_season(*a);b=deepcopy(a);b[0]['2'][0]['PTS']=0
        for g in b[2]:
            if g['date']=='2024-11-01':g['values']=(400,300,400,100,100,100,50,90,1)
        after,_=build_season(*b)
        for m in METRICS:
            mask=before[m]['date']=='2024-11-01'
            for key in ('p','X','representative'):np.testing.assert_array_equal(before[m][key][mask],after[m][key][mask])
    def test_baseline_is_production_posterior(self):
        current,prior,tc,tp=fixture();data,_=build_season(current,prior,tc,tp)
        for m,d in data.items():
            for i in range(len(d['p'])):
                player=d['player'][i];day=d['date'][i];target=d['target'][i];hist=sorted([g for g in current[player] if g['date']<day],key=lambda g:g['date'],reverse=True)
                pr=prior[player];role=role_context(hist,pr,'AAA');a,b,_=posterior_parameters(sum(g[m]>=target for g in hist),len(hist),sum(g[m]>=target for g in pr),len(pr),role['roleChanged'])
                self.assertEqual(d['p'][i],a/(a+b))
    def test_selection_one_contract_per_appearance_and_no_final_minutes_filter(self):
        current,prior,tc,tp=fixture();current['1'][0]['MIN']=1;data,_=build_season(current,prior,tc,tp)
        for m,d in data.items():
            selected=d['representative'];self.assertEqual(int(selected.sum()),3)
            self.assertEqual(len(set(zip(d['player'][selected],d['game'][selected]))),3)
    def test_prior_overlap_rejected(self):
        a=list(fixture());a[1]['1'][0]['date']='2025-01-01';self.assertRaises(ValueError,build_season,*a)
    def test_order_invariant_and_context_lag(self):
        a=list(fixture());before,_=build_season(*a)
        a[0]={p:list(reversed(gs)) for p,gs in reversed(list(a[0].items()))};after,_=build_season(*a)
        for m in METRICS:
            self.assertEqual(logical_hash(before[m]),logical_hash(after[m]));self.assertTrue((before[m]['contextThrough']<before[m]['date']).all())

class Models(unittest.TestCase):
    def test_fits_all_six_regularized_families(self):
        d=sample()
        for family in FAMILIES:
            m=fit(d,family,.01);p=predict(m,d)
            self.assertTrue(m['converged']);self.assertTrue(np.isfinite(p).all());self.assertTrue(((p>0)&(p<1)).all())
    def test_zero_correction_recovers_original_probability(self):
        d=sample();m=fit(d,'context_ridge',.01);m['coefficients']=[0.]*len(m['coefficients']);np.testing.assert_allclose(predict(m,d),d['p'],atol=1e-14)
    def test_json_roundtrip_and_frozen_scaling(self):
        d=sample();m=fit(d,'context_nonlinear',.01);frozen=json.dumps(m);x=predict(m,d);np.testing.assert_array_equal(predict(json.loads(frozen),d),x)
        extreme=deepcopy(d);extreme['X']*=100;predict(m,extreme);self.assertEqual(json.dumps(m),frozen)
    def test_monotone_for_same_player_game(self):
        d=sample();one={'p':np.linspace(.001,.999,200),'X':np.repeat(d['X'][:1],200,axis=0)}
        for family in FAMILIES:self.assertTrue((np.diff(predict(fit(d,family,.001),one))>=0).all())
    def test_invalid_family_or_parameters_rejected(self):
        d=sample();self.assertRaises(ValueError,matrix,d,'bogus');m=fit(d,'context_ridge',.01);m['scale'][0]=0;self.assertRaises(ValueError,predict,m,d)
    def test_stronger_penalty_shrinks_correction(self):
        d=sample();a=fit(d,'context_ridge',.001);b=fit(d,'context_ridge',1)
        self.assertLess(np.linalg.norm(b['coefficients'][1:]),np.linalg.norm(a['coefficients'][1:]))

class Evaluation(unittest.TestCase):
    def test_paired_identical_predictions_zero_difference(self):
        d=sample();c=compare(d,d['p'],d['p'])
        for k in ('brier','logLoss'):
            self.assertEqual(c['metrics'][k]['difference'],0)
            for g in ('2Week','4Week','playerCluster'):self.assertEqual(c['metrics'][k][g]['lower'],0);self.assertEqual(c['metrics'][k][g]['upper'],0)
    def test_sparse_groups_suppress_interval(self):
        self.assertIsNone(grouped_interval(np.array(['a']*20),np.zeros(20)))
    def test_strict_player_date_overlap_connects_rows(self):
        d=sample();self.assertEqual(overlap_count(d),40);d['date'][:]='2024-11-01';self.assertEqual(overlap_count(d),1)
    def test_range_masks_use_only_original_baseline(self):
        d=sample();before=masks(d);d['y']=1-d['y'];after=masks(d)
        for k in before:np.testing.assert_array_equal(before[k],after[k])
    def test_hash_includes_features_and_outcomes(self):
        d=sample();a=logical_hash(d);d['y'][0]=1-d['y'][0];self.assertNotEqual(a,logical_hash(d))

if __name__=='__main__':unittest.main()
