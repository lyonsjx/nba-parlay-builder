import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch
import uuid

import requests
import moviodds_feed as feed
import points_feed
from points import categories_for_book, milestone_allowed, match_players
from betlog import ticket_snapshot, BetStore, grade_leg

NOW='2026-10-22T16:00:00Z'
GAME={'id':'0022600095','startsAt':'2099-10-22T23:00:00Z','status':1,
      'home':{'abbreviation':'LAL'},'away':{'abbreviation':'GSW'}}


def quote(metric='AST',target='3',**changes):
    group,name=feed.GROUPS[metric]
    return {'fixture_id':'123','group_id':group,'group_name':name,'market_id':group,'sel_id':'q1',
            'line':'Austin Reaves','side':target,'n2':'LAL Lakers','odds_dec':2.625,'ts':NOW,**changes}


def fixture(**changes):
    return {'id':'123','league':'NBA','home':'LAL Lakers','away':'GS Warriors',
            'kickoff_utc':GAME['startsAt'],'in_play':False,'quotes':[quote()],
            'group_status':{group:{'polled_at':NOW} for group,name in feed.GROUPS.values()},**changes}


class MoviTests(unittest.TestCase):
    def test_book_specific_milestones_do_not_change_fanduel(self):
        self.assertEqual(categories_for_book('bet365')['REB']['targets'],[3,5,7,10,13,15,17,20])
        self.assertTrue(milestone_allowed('AST',3,'bet365'))
        self.assertFalse(milestone_allowed('AST',3,'fanduel'))
        self.assertFalse(milestone_allowed('REB',4,'bet365'))
        self.assertTrue(milestone_allowed('REB',4,'fanduel'))
        self.assertTrue(milestone_allowed('FG3M',9,'bet365'))
        self.assertFalse(milestone_allowed('FG3M',9,'fanduel'))

    def test_only_exact_nba_teams_and_start_match(self):
        good=fixture()
        self.assertEqual(feed.matching_fixture({'matches':[good]},GAME)['id'],'123')
        for changes in ({'league':'WNBA'},{'home':'GS Warriors','away':'LAL Lakers'},
                        {'away':'BOS Celtics'},{'kickoff_utc':'2099-10-23T23:00:00Z'}):
            with self.assertRaises(RuntimeError):feed.matching_fixture({'matches':[fixture(**changes)]},GAME)
        with self.assertRaises(RuntimeError):feed.matching_fixture({'matches':[good,good]},GAME)

    def test_lakers_provider_alias_keeps_fixture_identity_guards(self):
        for home,away in (('LAL','GSW'),('GSW','LAL')):
            game={**GAME,'home':{'abbreviation':home},'away':{'abbreviation':away}}
            names={'LAL':'LA Lakers','GSW':'GS Warriors'}
            good=fixture(home=names[home],away=names[away])
            with self.subTest(home=home):
                self.assertEqual(feed.matching_fixture({'matches':[good]},game)['id'],'123')
                lakers_side='home' if home=='LAL' else 'away'
                for changes in ({lakers_side:'LA Clippers'},{lakers_side:'LA'},
                                {'home':good['away'],'away':good['home']},
                                {'league':'WNBA'},{'id':'unknown'},
                                {'kickoff_utc':'2099-10-23T23:00:00Z'}):
                    with self.subTest(changes=changes),self.assertRaises(RuntimeError):
                        feed.matching_fixture({'matches':[{**good,**changes}]},game)
                duplicate={**good,'id':'456',lakers_side:'Los Angeles Lakers'}
                with self.assertRaises(RuntimeError):
                    feed.matching_fixture({'matches':[good,duplicate]},game)

    def test_lakers_provider_alias_loads_core_markets_without_losing_team_or_age(self):
        quotes=[quote(metric,target,n2='LA Lakers',sel_id=metric)
                for metric,target in (('PTS','15'),('REB','5'),('AST','3'),('FG3M','2'))]
        payload={'server_time':NOW,'matches':[fixture(home='LA Lakers',quotes=quotes)]}
        response=Mock();response.json.return_value=payload
        roster=[{'team':{'id':'LAL-team','abbreviation':'LAL'},
                 'players':[{'id':'1630559','name':'Austin Reaves'}]}]
        with TemporaryDirectory() as directory,patch.object(feed,'CACHE',Path(directory)),patch.object(feed.requests,'get',return_value=response) as request:
            for metric in ('PTS','REB','AST','FG3M'):
                with self.subTest(metric=metric):
                    result=feed.load_prices(GAME,'2099-10-22',metric)
                    self.assertEqual(result['eventId'],'123')
                    self.assertEqual(result['fetchedAt'],NOW)
                    self.assertEqual(len(result['rows']),1)
                    row=result['rows'][0]
                    self.assertEqual((row['feedTeam'],row['metric'],row['checkedAt']),('LAL',metric,NOW))
                    self.assertFalse(row['priceStale'])
                    self.assertEqual(match_players(result['rows'],roster)[0]['playerId'],'1630559')
            self.assertEqual(request.call_count,1)
            payload['matches'][0]['group_status']['181447']={'polled_at':'2026-10-21T00:00:00Z'}
            self.assertTrue(feed.normalize_milestones(payload['matches'][0],'AST',NOW)[0]['priceStale'])

    def test_full_game_native_milestones_keep_exact_decimal_and_team(self):
        rows=feed.normalize_milestones(fixture(), 'AST', NOW)
        self.assertEqual(len(rows),1)
        row=rows[0]
        self.assertEqual((row['threshold'],row['american'],row['decimal'],row['book']),(3,163,2.625,'bet365'))
        self.assertEqual(row['checkedAt'],NOW)
        self.assertAlmostEqual(row['breakEven'],100/2.625)
        self.assertFalse(row['priceStale'])
        self.assertEqual(row['sourceSelectionId'],'q1')
        roster=[{'team':{'id':'LAL-team','abbreviation':'LAL'},'players':[{'id':'1630559','name':'Austin Reaves'}]},
                {'team':{'id':'GSW-team','abbreviation':'GSW'},'players':[{'id':'other','name':'Austin Reaves'}]}]
        self.assertEqual(match_players(rows,roster)[0]['playerId'],'1630559')

    def test_unique_live_record_replaces_pregame_fixture_id_at_tipoff(self):
        pre=fixture();live=fixture(id='456',in_play=True)
        data={'matches':[pre,live],'server_time':NOW}
        self.assertEqual(feed.matching_fixture(data,{**GAME,'status':2})['id'],'456')
        with self.assertRaises(RuntimeError):feed.matching_fixture(data,GAME)
        data['matches']=[live,{**live,'id':'789'}]
        with self.assertRaises(RuntimeError):feed.matching_fixture(data,{**GAME,'status':2})

    def test_period_markets_even_targets_unknown_teams_and_invalid_prices_are_excluded(self):
        bad=[quote(period='1'),quote(group_id='181553',group_name='1st Quarter Assists'),quote(target='4'),
             quote(target='Over 2.5'),quote(n2='Unknown'),quote(odds_dec=True),quote(odds_dec=float('nan')),
             quote(odds_dec=1),quote(fixture_id='another-game')]
        self.assertEqual(feed.normalize_milestones(fixture(quotes=bad),'AST',NOW),[])
        self.assertEqual(feed.normalize_milestones(fixture(),'TOV',NOW),[])
        self.assertEqual(feed.normalize_milestones(fixture(),'REB',NOW),[])

    def test_ambiguous_duplicate_contracts_are_not_guessed(self):
        self.assertEqual(feed.normalize_milestones(fixture(quotes=[quote(),quote(sel_id='another')]),'AST',NOW),[])

    def test_market_read_time_controls_freshness_instead_of_fixture_or_last_price_change(self):
        match=fixture(polled_at=NOW,quotes=[quote(ts='2026-10-21T00:00:00Z')])
        self.assertFalse(feed.normalize_milestones(match,'AST',NOW)[0]['priceStale'])
        match['group_status']['181447']={'polled_at':'2026-10-21T00:00:00Z'}
        self.assertTrue(feed.normalize_milestones(match,'AST',NOW)[0]['priceStale'])
        match['group_status']={}
        self.assertTrue(feed.normalize_milestones(match,'AST',NOW)[0]['priceStale'])
        match=fixture(quotes=[quote(suspended=True)])
        self.assertTrue(feed.normalize_milestones(match,'AST',NOW)[0]['offerUnavailable'])

    def test_shared_board_caches_categories_and_failed_refresh_does_not_reset_price_time(self):
        payload={'server_time':NOW,'matches':[fixture(quotes=[quote(),quote('REB',sel_id='r1')])]}
        response=Mock();response.json.return_value=payload
        with TemporaryDirectory() as directory,patch.object(feed,'CACHE',Path(directory)),patch.object(feed.requests,'get',return_value=response) as request:
            ast=feed.load_prices(GAME,'2099-10-22','AST')
            reb=feed.load_prices(GAME,'2099-10-22','REB')
            self.assertEqual(request.call_count,1)
            self.assertEqual(ast['rows'][0]['metric'],'AST')
            self.assertEqual(reb['rows'][0]['metric'],'REB')
            for path in Path(directory).glob('*.json'):
                data=__import__('json').loads(path.read_text());data['cachedAt']=time.time()-300
                path.write_text(__import__('json').dumps(data))
            request.side_effect=requests.Timeout()
            saved=feed.load_prices(GAME,'2099-10-22','AST',True)
            self.assertTrue(saved['stale'])
            self.assertEqual(saved['fetchedAt'],ast['fetchedAt'])
            self.assertEqual(saved['rows'],ast['rows'])

    def test_board_jobs_and_snapshots_are_isolated_by_book(self):
        with patch.dict(points_feed.JOBS,{},clear=True),patch.object(points_feed.threading,'Thread'):
            a=points_feed.get_board(GAME,'2099-10-22','2025-26','Regular Season',Mock(),Mock(),metric='REB')
            b=points_feed.get_board(GAME,'2099-10-22','2025-26','Regular Season',Mock(),Mock(),metric='REB',book='bet365')
            self.assertEqual(a['book'],'fanduel');self.assertEqual(b['book'],'bet365')
            self.assertEqual(len(points_feed.JOBS),2)
            self.assertEqual(points_feed.peek_board(GAME['id'],'2099-10-22','2025-26','Regular Season','REB','bet365')['book'],'bet365')


class Bet365JournalTests(unittest.TestCase):
    def draft(self,**changes):
        leg={'id':'ignored','book':'bet365','gameId':GAME['id'],'playerId':'1630559','name':'Austin Reaves',
             'gameLabel':'GSW @ LAL','startsAt':GAME['startsAt'],'metric':'REB','threshold':3,'american':163,'decimal':2.625}
        return {'requestId':str(uuid.uuid4()),'legs':[leg],'stake':20,'boostPercent':25,**changes}

    def test_ticket_keeps_book_milestone_exact_price_and_grades_inclusively(self):
        _,ticket=ticket_snapshot(self.draft())
        self.assertEqual(ticket['book'],'bet365')
        self.assertEqual(ticket['legs'][0]['id'],'bet365:'+GAME['id']+':1630559:REB:3')
        self.assertEqual(ticket['baseDecimal'],2.625)
        self.assertEqual(ticket['potentialReturn'],60.63)
        game={'id':GAME['id'],'status':3,'players':{'1630559':{'played':True,'statistics':{'reboundsTotal':3}}}}
        self.assertEqual(grade_leg(ticket['legs'][0],game,NOW)['status'],'won')
        game['players']['1630559']['statistics']['reboundsTotal']=2
        self.assertEqual(grade_leg(ticket['legs'][0],game,NOW)['status'],'lost')
        with TemporaryDirectory() as directory:
            store=BetStore(Path(directory)/'journal.sqlite3')
            saved=store.create(self.draft())
            self.assertEqual(store.list()[0]['book'],'bet365')
            self.assertEqual(saved['legs'][0]['decimal'],2.625)

    def test_mixed_books_invalid_targets_and_inconsistent_prices_cannot_be_logged(self):
        data=self.draft();other={**data['legs'][0],'book':'fanduel','threshold':4,'metric':'AST'}
        data.update(legs=data['legs']+[other],quotedAmerican='+450')
        with self.assertRaisesRegex(ValueError,'one sportsbook'):ticket_snapshot(data)
        for changes in ({'threshold':4},{'decimal':5},{'book':'unknown'},{'book':'fanduel'}):
            data=self.draft();data['legs'][0].update(changes)
            with self.assertRaises(ValueError):ticket_snapshot(data)


class LakersAliasAuditTests(unittest.TestCase):
    def test_exact_alias_scope_preserves_prior_source_and_models(self):
        import hashlib,json
        from bet365_alias_audit_guard import before_bet365_alias
        from connected_research_audit_guard import before_connected_research
        root=Path(__file__).resolve().parents[1]
        audit=json.loads((root/'docs/bet365-alias-source-hashes.json').read_text())
        self.assertEqual(audit['preservedFrozen'],json.loads((root/'deploy/artifacts.json').read_text())['frozenFiles'])
        for name,want in {**audit['sourceHashes'],**audit['preservedFrozen'],**audit['preservedAuthorities']}.items():
            self.assertEqual(hashlib.sha256(before_connected_research(name,(root/name).read_bytes())).hexdigest(),want,name)
        for name,want in audit['priorHashes'].items():
            raw=(root/name).read_bytes()
            self.assertEqual(hashlib.sha256(before_bet365_alias(name,raw)).hexdigest(),want,name)
            with self.assertRaises(AssertionError):before_bet365_alias(name,raw+b'\n# unrelated drift')


if __name__=='__main__':unittest.main()
