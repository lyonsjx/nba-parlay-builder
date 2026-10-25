import copy
from datetime import datetime, timedelta, timezone
import gzip
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import backtest
from recommendations import assess_leg, model_context


def game(identity, day, points=20, minutes=30, team='LAL'):
    return {'id':identity,'date':day,'PTS':points,'MIN':minutes,'team':team,'opponent':'GSW','venue':'home'}


def prior(n=40):
    return [game('prior-'+str(i),(datetime(2024,4,1)-timedelta(days=i)).date().isoformat(),20 if i%4 else 10) for i in range(n)]


class WalkForwardTests(unittest.TestCase):
    def run_test(self,current,previous=None):
        observations=[]
        with patch.object(backtest,'TARGETS',{'PTS':[20]}):
            result=backtest.walk_forward({'p':current},{'p':previous if previous is not None else prior()},observer=observations.append)
        return result,observations

    def test_game_and_future_results_cannot_change_their_own_or_earlier_forecasts(self):
        current=[game('a','2024-10-22'),game('b','2024-10-24'),game('c','2024-10-26')]
        _,original=self.run_test(current)
        changed=copy.deepcopy(current);changed[1].update(PTS=0,MIN=1);changed[2].update(PTS=500,MIN=1)
        _,modified=self.run_test(changed)
        for i in (0,1):self.assertEqual(original[i]['probabilities'],modified[i]['probabilities'])
        self.assertNotEqual(original[2]['probabilities']['blend_20'],modified[2]['probabilities']['blend_20'])
        self.assertEqual([r['currentN'] for r in original],[0,1,2])

    def test_same_date_games_are_not_added_until_all_that_dates_forecasts_exist(self):
        _,rows=self.run_test([game('a','2024-10-22'),game('b','2024-10-22',0),game('c','2024-10-24')])
        self.assertEqual([r['currentN'] for r in rows],[0,0,2])
        self.assertEqual(rows[0]['probabilities'],rows[1]['probabilities'])

    def test_duplicate_player_game_ids_do_not_inflate_samples(self):
        a,b=game('a','2024-10-22'),game('b','2024-10-24')
        result,rows=self.run_test([a,copy.deepcopy(a),b])
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[1]['currentN'],1)
        self.assertEqual(result['counts']['duplicateAppearances'],1)

    def test_no_current_or_future_date_is_accepted_in_prior_season(self):
        with self.assertRaisesRegex(ValueError,'overlap'):
            self.run_test([game('a','2024-10-22')],prior()+[game('future','2024-10-23')])

    def test_cohort_selection_uses_past_minutes_and_not_current_minutes(self):
        history=[{**g,'MIN':10} for g in prior()]
        result,rows=self.run_test([game('a','2024-10-22',30,48)],history)
        self.assertEqual(rows,[])
        self.assertEqual(result['counts']['lowHistoricalMinutes'],1)
        result,rows=self.run_test([game('a','2024-10-22',0,1)])
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['outcome'],0)

    def test_appearance_count_includes_games_skipped_by_the_cohort(self):
        current=[game(str(i),(datetime(2024,10,22)+timedelta(days=2*i)).date().isoformat()) for i in range(12)]
        result,rows=self.run_test(current,[])
        self.assertEqual(result['counts']['insufficientHistory'],10)
        self.assertEqual([r['currentN'] for r in rows],[10,11])
        self.assertEqual(rows[0]['priorN'],0)
        self.assertEqual(result['counts']['noPriorSeason'],2)

    def test_backtest_probabilities_match_production_for_stable_and_changed_roles(self):
        for changed in (False,True):
            with self.subTest(changed=changed):
                current=[game(str(i),(datetime(2024,10,22)+timedelta(days=2*i)).date().isoformat(),20 if i%2 else 10,40 if changed else 30) for i in range(5)]
                history=prior();_,rows=self.run_test(current,history)
                for outcome in rows:
                    day=outcome['date'];now=datetime.fromisoformat(day+'T18:00:00+00:00')
                    context=model_context(day,{'id':'0022400001'})
                    quote={'metric':'PTS','threshold':20,'team':'LAL','startsAt':day+'T23:00:00Z','gameStatus':1,
                           'decimal':2,'breakEven':50,'checkedAt':now.isoformat()}
                    live=assess_leg(quote,context,{'games':current},{'games':history},now=now)
                    self.assertAlmostEqual(live['estimatedHit']/100,outcome['probabilities']['blend_20'])

    def test_scores_calibration_and_early_groups_count_nested_predictions_honestly(self):
        result,rows=self.run_test([game('a','2024-10-22',20),game('b','2024-10-24',19)])
        p0,p1=(r['probabilities']['blend_20'] for r in rows)
        s=result['overall']['blend_20']
        self.assertEqual(s['n'],2)
        self.assertAlmostEqual(s['brier'],((1-p0)**2+p1**2)/2)
        self.assertAlmostEqual(s['logLoss'],(-math.log(p0)-math.log(1-p1))/2)
        self.assertEqual(s['observed'],.5)
        self.assertEqual(result['first20']['blend_20']['n'],2)
        self.assertEqual(result['byPhase']['0–4']['blend_20']['n'],2)
        self.assertEqual(sum(week['blend_20'][1] for week in result['weeklyFirst20'].values()),2)
        self.assertEqual(sum(b['n'] for b in s['calibration']),2)

    def test_parameter_selection_uses_development_first_twenty_objective(self):
        result={'first20':{},'overall':{}}
        for weight in backtest.PRIOR_GRID:
            result['first20'][f'blend_{weight}']={'n':100,'brier':.1 if weight==10 else .2}
            result['overall'][f'blend_{weight}']={'n':100,'brier':.01 if weight==80 else .2}
        self.assertEqual(backtest.select_model(result),'blend_10')

    def test_week_blocks_keep_paired_comparisons_together(self):
        result={'overall':{'a':{'brier':.1},'b':{'brier':.2}},
                'weekly':{'week1':{'a':[1,10],'b':[2,10]},'week2':{'a':[2,20],'b':[4,20]}}}
        interval=backtest.paired_week_bootstrap(result,'a','b',repetitions=50)
        for key in ('difference','lower','upper'):self.assertAlmostEqual(interval[key],-.1)
        self.assertEqual(interval['blocks'],2)

    def test_first_twenty_uncertainty_uses_its_own_paired_week_scores(self):
        result={'overall':{'a':{'brier':.1},'b':{'brier':.2}},
                'first20':{'a':{'brier':.3},'b':{'brier':.2}},
                'weeklyFirst20':{'week1':{'a':[3,10],'b':[2,10]},'week2':{'a':[6,20],'b':[4,20]}}}
        interval=backtest.paired_week_bootstrap(result,'a','b',repetitions=50,scope='first20')
        for key in ('difference','lower','upper'):self.assertAlmostEqual(interval[key],.1)
        self.assertEqual(interval['scope'],'first20')

    def test_partial_league_response_is_rejected_instead_of_creating_missing_priors(self):
        with TemporaryDirectory() as folder:
            row={'PLAYER_ID':1,'GAME_ID':'g','GAME_DATE':'2024-01-01','MATCHUP':'LAL vs. GSW',
                 'PTS':20,'REB':4,'AST':4,'FG3M':2,'STL':1,'BLK':1,'TOV':2,'MIN':30}
            path=Path(folder)/'nba_2023-24_Regular_Season.json.gz'
            with gzip.open(path,'wt') as stream:json.dump({'season':'2023-24','seasonType':'Regular Season','rows':[row]},stream)
            with self.assertRaisesRegex(ValueError,'expected 1230'):
                backtest.load_season('2023-24',Path(folder))


if __name__=='__main__':unittest.main()
