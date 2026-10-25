import math
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import points_feed
from recommendations import assess_leg, model_context, beta_cdf, beta_quantile

NOW = datetime(2027,3,1,18,tzinfo=timezone.utc)
GAME = {'id':'0022600700','status':1,'startsAt':'2027-03-01T23:00:00Z',
        'home':{'id':'1','abbreviation':'LAL'},'away':{'id':'2','abbreviation':'GSW'}}
CONTEXT = model_context('2027-03-01',GAME)
ROW = {'id':'leg','playerId':'p','name':'Player','metric':'PTS','threshold':20,'team':'LAL',
       'decimal':2.0,'american':100,'breakEven':50,'checkedAt':NOW.isoformat(),
       'startsAt':GAME['startsAt'],'gameStatus':1}


def games(n, hits=None, *, prior=False, minutes=30, team='LAL', metric='PTS'):
    hits = n if hits is None else hits
    end = datetime(2026,3,1) if prior else datetime(2027,2,28)
    return [{'id':('prior-' if prior else 'current-')+str(i),
             'date':(end-timedelta(days=i)).date().isoformat(),'team':team,'MIN':minutes,
             'venue':'home' if i%2 else 'away','opponent':'GSW',metric:20 if i<hits else 19}
            for i in range(n)]


def assess(current, prior, row=None):
    return assess_leg(row or ROW,CONTEXT,{'games':current},{'games':prior},now=NOW)


class SeasonBlendTests(unittest.TestCase):
    def test_prior_is_twenty_games_and_current_weight_follows_player_appearances(self):
        for n in (0,5,10,20,40):
            with self.subTest(n=n):
                result = assess(games(n,n//2),games(80,60,prior=True))
                self.assertEqual(result['priorGames'],20)
                self.assertAlmostEqual(result['currentWeight'],100*n/(20+n))
                self.assertAlmostEqual(result['priorWeight'],2000/(20+n))
                expected = (20*60.5/81+n//2)/(20+n)
                self.assertAlmostEqual(result['estimatedHit'],100*expected)
                self.assertEqual(result['current']['n'],n)

    def test_small_prior_is_not_inflated_and_rookie_is_not_given_fabricated_history(self):
        result = assess(games(5,2),games(3,2,prior=True))
        self.assertEqual(result['priorGames'],3)
        self.assertEqual(result['priorWeight'],37.5)
        rookie = assess(games(5,2),[])
        self.assertEqual(rookie['priorWeight'],0)
        self.assertEqual(rookie['currentWeight'],100)
        self.assertAlmostEqual(rookie['estimatedHit'],100*2.5/6)
        self.assertEqual(rookie['evidence'],'Limited')
        self.assertEqual(assess([],[])['status'],'empty')

    def test_extreme_hit_rates_are_smoothed_and_intervals_enclose_mean(self):
        for hits in (0,80):
            result = assess([],games(80,hits,prior=True))
            self.assertGreater(result['estimatedHit'],0)
            self.assertLess(result['estimatedHit'],100)
            self.assertLess(result['lower'],result['estimatedHit'])
            self.assertGreater(result['upper'],result['estimatedHit'])
        prior_only = assess([],games(80,40,prior=True))
        later = assess(games(40,20),games(80,40,prior=True))
        self.assertLess(later['upper']-later['lower'],prior_only['upper']-prior_only['lower'])

    def test_team_and_meaningful_minutes_changes_shrink_prior_and_widen_interval(self):
        stable = assess(games(5,4),games(80,64,prior=True))
        moved = assess(games(5,4),games(80,64,prior=True,team='BOS'))
        minutes = assess(games(5,4,minutes=40),games(80,64,prior=True))
        for result in (moved,minutes):
            self.assertEqual(result['priorGames'],5)
            self.assertEqual(result['evidence'],'Limited')
            self.assertTrue(result['roleChanged'])
            self.assertGreater(result['upper']-result['lower'],stable['upper']-stable['lower'])
        # A noisy one-game minutes change cannot trigger the rule.
        self.assertFalse(assess(games(1,1,minutes=40),games(80,64,prior=True))['roleChanged'])

    def test_current_team_change_is_flagged_and_does_not_keep_full_prior(self):
        result = assess(games(10,8,team='BOS'),games(80,64,prior=True))
        self.assertEqual(result['priorGames'],5)
        self.assertIn('Current-season sample includes another team',result['flags'])

    def test_current_games_count_once_and_splits_do_not_add_evidence(self):
        current = games(10,8)
        result = assess(current+[current[0]],games(80,64,prior=True)+[current[0]])
        self.assertEqual(result['current']['n'],10)
        self.assertEqual(result['prior']['n'],80)
        self.assertEqual(result['effectiveGames'],30)

    def test_same_day_partial_and_future_games_do_not_leak_into_estimate(self):
        current = games(5,3)
        extra = [{**current[0],'id':day,'date':day} for day in ('2027-03-01','2027-03-02')]
        self.assertEqual(assess(current+extra,games(80,64,prior=True)),assess(current,games(80,64,prior=True)))

    def test_old_season_age_does_not_block_prior_but_missing_and_stale_sources_do(self):
        result = assess([],games(80,64,prior=True))
        self.assertTrue(result['eligible'])
        missing = assess_leg(ROW,CONTEXT,None,{'games':games(80,64,prior=True)},now=NOW)
        self.assertEqual(missing['status'],'unavailable')
        self.assertIsNone(missing['estimatedHit'])
        stale = assess_leg(ROW,CONTEXT,{'games':[],'stale':True},{'games':games(80,64,prior=True)},now=NOW)
        self.assertFalse(stale['eligible'])
        self.assertEqual(stale['status'],'stale')
        self.assertIsNotNone(stale['estimatedHit'])

    def test_stale_quotes_and_started_games_keep_reference_estimates_without_signal(self):
        for changes,tier in (({'priceStale':True},'Stale price'),({'offerUnavailable':True},'Stale price'),
                             ({'checkedAt':'2027-03-01T16:00:00Z'},'Stale price'),({'gameStatus':2},'Pregame only'),
                             ({'startsAt':'2027-03-01T17:00:00Z'},'Pregame only'),({'gameStatus':3},'Pregame only')):
            with self.subTest(changes=changes):
                result=assess(games(40,36),games(80,72,prior=True),{**ROW,**changes})
                self.assertEqual(result['tier'],tier)
                self.assertFalse(result['eligible'])
                self.assertIsNotNone(result['estimatedHit'])

    def test_actual_book_price_drives_edge_and_return_not_hit_rate_alone(self):
        current,prior=games(40,32),games(80,64,prior=True)
        fair=assess(current,prior)
        expensive=assess(current,prior,{**ROW,'decimal':1.1,'breakEven':100/1.1})
        self.assertEqual(fair['estimatedHit'],expensive['estimatedHit'])
        self.assertGreater(fair['estimatedROI'],0)
        self.assertLess(expensive['estimatedROI'],0)
        self.assertEqual(expensive['tier'],'Below price')
        self.assertEqual(fair['tier'],'Model edge')
        self.assertEqual(fair['evidence'],'Stronger')

    def test_estimator_uses_each_stat_and_inclusive_x_plus(self):
        for metric in ('PTS','REB','AST','FG3M','PRA','PR','PA','RA','STL','BLK','TOV'):
            with self.subTest(metric=metric):
                result=assess(games(10,4,metric=metric),games(80,64,prior=True,metric=metric),{**ROW,'metric':metric})
                self.assertEqual(result['current']['hits'],4)
                self.assertEqual(result['prior']['hits'],64)

    def test_season_context_uses_slate_date_and_competition(self):
        self.assertEqual(model_context('2027-04-01',GAME)['currentSeason'],'2026-27')
        self.assertEqual(model_context('2027-10-22',GAME)['priorSeason'],'2026-27')
        self.assertEqual(model_context('2027-04-22',{'id':'0042600001'})['seasonType'],'Playoffs')

    def test_beta_intervals_match_analytic_distributions(self):
        for p in (.05,.5,.95):
            self.assertAlmostEqual(beta_quantile(p,1,1),p)
            self.assertAlmostEqual(beta_quantile(p,.5,.5),math.sin(math.pi*p/2)**2)
            self.assertAlmostEqual(beta_quantile(p,5,1),p**.2)
        for a,b in ((2,20),(20,2),(100,100),(5,30)):
            for p in (.05,.5,.95):
                self.assertAlmostEqual(beta_cdf(beta_quantile(p,a,b),a,b),p,places=5)
        # Extreme tails can be closer to 1 than float spacing permits. Check
        # quantile symmetry directly instead of an unstable CDF round trip.
        for p in (.05,.5,.95):
            self.assertAlmostEqual(beta_quantile(p,20,.1),1-beta_quantile(1-p,.1,20),places=12)


class BlendFeedTests(unittest.TestCase):
    def run_board(self, season='2025-26', kind='Regular Season', fail=None):
        key='test'
        roster={'teams':[{'side':'home','team':GAME['home'],'players':[{'id':'101','name':'Player'}]}]}
        calls=[]
        def load(player,log_season,log_kind):
            calls.append((log_season,log_kind))
            if (log_season,log_kind)==fail: raise RuntimeError('Unavailable')
            data=games(80,64,prior=True) if log_season=='2025-26' else games(10,8) if log_season=='2026-27' else []
            # Feed fixtures now satisfy the real intake contract; model-only
            # fixtures above retain their deliberately minimal inputs.
            for i,g in enumerate(data):g.update(id=('002250' if log_season=='2025-26' else '002260')+f'{i:04d}',REB=5,AST=4,FG3M=2)
            return {'games':data}
        prices={'rows':[{**ROW,'book':'fanduel','playerId':'101'}],'fetchedAt':NOW.isoformat()}
        real_assess=assess_leg
        def score(*args,**kwargs):return real_assess(*args,**kwargs,now=NOW)
        with patch('data_quality.time.time',return_value=NOW.timestamp()),patch.dict(points_feed.JOBS,{key:{}},clear=True),patch.object(points_feed,'load_prices',return_value=prices),patch.object(points_feed,'assess_leg',side_effect=score):
            points_feed.run_board(key,GAME,'2027-03-01',season,kind,'PTS',lambda _:roster,load,None,False)
            result=points_feed.JOBS[key]
        self.assertEqual(result['status'],'ready',result)
        self.last_job=result
        return result['rows'][0],calls

    def test_research_season_stays_exact_while_recommendation_is_independent(self):
        old,calls=self.run_board()
        current,current_calls=self.run_board('2026-27')
        older,older_calls=self.run_board('2024-25','Playoffs')
        self.assertEqual(old['season']['n'],80)
        self.assertEqual(current['season']['n'],10)
        self.assertEqual(older['season']['n'],0)
        self.assertEqual(old['recommendation'],current['recommendation'])
        self.assertEqual(old['recommendation'],older['recommendation'])
        self.assertEqual(len(calls),2)
        self.assertEqual(len(current_calls),2)
        self.assertEqual(len(older_calls),3)

    def test_failed_current_request_is_not_counted_as_no_appearances(self):
        row,_=self.run_board(fail=('2026-27','Regular Season'))
        self.assertEqual(row['historyStatus'],'ready')
        self.assertEqual(row['recommendation']['status'],'unavailable')
        self.assertIsNone(row['recommendation']['estimatedHit'])

    def test_unavailable_research_season_does_not_block_valid_model_inputs(self):
        row,_=self.run_board('2024-25',fail=('2024-25','Regular Season'))
        self.assertEqual(row['historyStatus'],'unavailable')
        self.assertEqual(row['recommendation']['status'],'ready')

    def test_snapshot_with_old_quote_cannot_retain_model_edge(self):
        row,_=self.run_board()
        row.update(tier='Model edge',startsAt='2099-01-01T00:00:00Z')
        with patch.object(points_feed,'quote_is_fresh',return_value=False):
            snapshot=points_feed.snapshot({'rows':[row]})
        self.assertEqual(snapshot['rows'][0]['tier'],'Stale price')
        self.assertFalse(snapshot['rows'][0]['recommendation']['eligible'])
        self.assertTrue(row['recommendation']['eligible'])

    def test_archive_failure_does_not_break_prices_or_model_results(self):
        import sqlite3
        with patch.object(points_feed.FORECAST_STORE,'record',side_effect=sqlite3.OperationalError('Read only')):
            row,_=self.run_board()
        self.assertEqual(row['recommendation']['status'],'ready')
        self.assertIn('could not be archived',self.last_job['forecastArchiveWarning'])


if __name__=='__main__':unittest.main()
