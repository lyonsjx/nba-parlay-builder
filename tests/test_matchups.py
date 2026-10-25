import unittest
from datetime import datetime, timezone
from unittest.mock import patch, Mock

from matchups import tonight_date, normalize_scoreboard, normalize_roster
from analytics import analyze


def game(game_id='0022600093', starts='2026-10-22T02:00:00Z'):
    return {'gameId':game_id,'gameTimeUTC':starts,'gameStatus':1,'gameStatusText':'10:00 pm ET',
            'homeTeam':{'teamId':1610612747,'teamCity':'Los Angeles','teamName':'Lakers','teamTricode':'LAL','score':0},
            'awayTeam':{'teamId':1610612744,'teamCity':'Golden State','teamName':'Warriors','teamTricode':'GSW','score':0}}


class MatchupTests(unittest.TestCase):
    def test_tonight_uses_toronto_date_after_utc_midnight(self):
        self.assertEqual(tonight_date(datetime(2026,10,22,2,tzinfo=timezone.utc)),'2026-10-21')
        self.assertEqual(tonight_date(datetime(2026,10,22,5,tzinfo=timezone.utc)),'2026-10-22')

    def test_late_west_coast_games_belong_to_tonight(self):
        normalized=normalize_scoreboard({'scoreboard':{'gameDate':'2026-10-21','games':[game()]}},'2026-10-21')
        self.assertEqual(len(normalized),1)
        self.assertEqual(normalized[0]['home']['abbreviation'],'LAL')
        self.assertEqual(normalized[0]['away']['id'],'1610612744')

    def test_wrong_slate_date_is_not_treated_as_tonight(self):
        with self.assertRaises(ValueError):
            normalize_scoreboard({'scoreboard':{'gameDate':'2026-10-20','games':[game()]}},'2026-10-21')
        result=normalize_scoreboard({'scoreboard':{'gameDate':'2026-10-21','games':[game(starts='2026-10-23T02:00:00Z')]}},'2026-10-21')
        self.assertEqual(result,[])

    def test_empty_slate_and_duplicate_game_records(self):
        self.assertEqual(normalize_scoreboard({'scoreboard':{'gameDate':'2026-10-21','games':[]}},'2026-10-21'),[])
        self.assertEqual(len(normalize_scoreboard({'scoreboard':{'gameDate':'2026-10-21','games':[game(),game()]}},'2026-10-21')),1)

    def test_roster_uses_source_ids_and_excludes_supplemental_entries(self):
        main={'PLAYER_ID':1629029,'PLAYER':'Luka Dončić','NUM':'77','POSITION':'G','SUPPLEMENTAL_STATUS':0}
        supplemental={'PLAYER_ID':123,'PLAYER':'Supplemental Player','SUPPLEMENTAL_STATUS':1}
        roster=normalize_roster([main,main,supplemental,{'PLAYER':'No ID'}])
        self.assertEqual(roster,[{'id':'1629029','name':'Luka Dončić','position':'G','jersey':'77'}])

    def test_upcoming_opponent_comparison_preserves_recent_form_sample(self):
        logs=[{'id':str(i),'date':'2026-01-01','venue':'home','opponent':opponent,
               **{k:float(i) for k in ('PTS','REB','AST','FG3M','PRA','PR','PA','RA','STL','BLK','TOV','MIN')}} for i,opponent in [(1,'BOS'),(2,'GSW'),(3,'CHI')]]
        report=analyze(logs,window=10,comparison_opponent='GSW')
        self.assertEqual(report['summary']['n'],3)
        comparison=next(s for s in report['segments'] if s['label']=='Tonight vs GSW')
        self.assertEqual(comparison['n'],1)
        self.assertEqual(comparison['mean'],2)

    def test_roster_requests_use_slate_season_not_research_season(self):
        import server
        schedule={'date':'2026-10-21','season':'2026-27','games':normalize_scoreboard({'scoreboard':{'gameDate':'2026-10-21','games':[game()]}},'2026-10-21')}
        endpoint=Mock();endpoint.get_normalized_dict.return_value={'CommonTeamRoster':[{'PLAYER_ID':1629029,'PLAYER':'Luka Dončić','SUPPLEMENTAL_STATUS':0}]}
        with patch.object(server,'fetch_tonight',return_value=schedule), patch.object(server,'fetch_matchup_data',side_effect=lambda key,ttl,load:load()), patch.object(server.commonteamroster,'CommonTeamRoster',return_value=endpoint) as request:
            result=server.fetch_game_roster('0022600093')
        self.assertEqual(len(result['teams']),2)
        self.assertEqual([call.kwargs['team_id'] for call in request.call_args_list],['1610612744','1610612747'])
        self.assertTrue(all(call.kwargs['season']=='2026-27' for call in request.call_args_list))


if __name__=='__main__':unittest.main()
