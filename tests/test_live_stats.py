import copy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from live_stats import LiveStats, find_event, normalize_summary


GAME = {'id':'0022600005', 'startsAt':'2026-10-22T02:00:00Z',
        'away':{'abbreviation':'GSW'}, 'home':{'abbreviation':'LAL'}}
ROSTER = {'teams':[{'team':GAME['away'], 'players':[{'id':'201939', 'name':'Stephen Curry'}]},
                   {'team':GAME['home'], 'players':[{'id':'1629029', 'name':'Luka Dončić'}]}]}


def competition():
    return {'id':'123', 'date':'2026-10-22T02:00Z',
            'competitors':[{'homeAway':'away', 'team':{'abbreviation':'GS'}, 'score':'50'},
                           {'homeAway':'home', 'team':{'abbreviation':'LAL'}, 'score':'48'}],
            'status':{'period':2, 'displayClock':'0:00', 'type':{'state':'in', 'name':'STATUS_HALFTIME', 'description':'Halftime'}}}


def payload():
    return {'header':{'id':'123', 'competitions':[competition()]}, 'boxscore':{'players':[
        {'team':{'abbreviation':'GS'}, 'statistics':[
            {'labels':['AST','PTS','3PT','REB','MIN','PF','TO','BLK','STL'], 'athletes':[
                {'athlete':{'id':'unrelated-espn-id', 'displayName':'Stephen Curry'}, 'didNotPlay':False,
                 'reason':"COACH'S DECISION", 'stats':['4','12','2-5','3','16:23','2','1','0','0']}]}]},
        {'team':{'abbreviation':'LAL'}, 'statistics':[
            {'labels':['PTS','REB','AST','3PT','MIN'], 'athletes':[
                {'athlete':{'displayName':'Luka Doncic'}, 'stats':['0','2','3','0-2','12']}]}]}]}}


class LiveStatsTests(unittest.TestCase):
    def normalize(self, data=None, roster=None):
        return normalize_summary(data or payload(), GAME, roster or ROSTER, '123')

    def test_cross_midnight_event_uses_both_teams_and_start(self):
        event = {'id':'123', 'competitions':[competition()]}
        self.assertEqual(find_event({'events':[event]}, GAME), '123')
        for mutate in ('away', 'home', 'time'):
            wrong = copy.deepcopy(event)
            if mutate == 'time':wrong['competitions'][0]['date'] = '2026-10-23T02:00Z'
            else:wrong['competitions'][0]['competitors'][0 if mutate == 'away' else 1]['team']['abbreviation'] = 'BOS'
            with self.assertRaises(ValueError):find_event({'events':[wrong]}, GAME)
        with self.assertRaises(ValueError):find_event({'events':[event,event]}, GAME)

    def test_wrong_summary_cannot_be_assigned_to_selected_game(self):
        for field in ('id','teams'):
            data = payload()
            if field == 'id':data['header']['id'] = '456'
            else:data['header']['competitions'][0]['competitors'].reverse();data['header']['competitions'][0]['competitors'][0]['homeAway'] = 'away'
            with self.assertRaises(ValueError):self.normalize(data)

    def test_label_mapping_threes_made_combos_and_real_zero(self):
        result = self.normalize()
        curry = result['players']['201939']
        self.assertEqual(curry['metrics'], {'PTS':12,'REB':3,'AST':4,'STL':0,'BLK':0,'TOV':1,'FG3M':2,'PRA':19,'PR':15,'PA':16,'RA':7})
        self.assertEqual(curry['minutes'], '16:23')
        self.assertEqual(curry['fouls'], 2)
        self.assertEqual(curry['reason'], '')  # Provider reason can exist for active players.
        self.assertEqual(result['players']['1629029']['metrics']['PTS'], 0)
        self.assertNotIn('unrelated-espn-id', result['players'])

    def test_missing_stats_are_unknown_and_combos_require_all_components(self):
        data = payload()
        cells = data['boxscore']['players'][0]['statistics'][0]['athletes'][0]['stats']
        cells[0] = '--';cells[2] = '3-2';cells[4] = '--'
        row = self.normalize(data)['players']['201939']
        self.assertIsNone(row['metrics']['AST'])
        self.assertIsNone(row['metrics']['FG3M'])
        self.assertIsNone(row['metrics']['PRA'])
        self.assertEqual(row['metrics']['PR'], 15)
        self.assertIsNone(row['minutes'])

    def test_dnp_has_no_totals_even_when_provider_supplies_zeroes(self):
        data = payload()
        raw = data['boxscore']['players'][0]['statistics'][0]['athletes'][0]
        raw.update(didNotPlay=True, reason='Injury')
        row = self.normalize(data)['players']['201939']
        self.assertTrue(row['didNotPlay'])
        self.assertTrue(all(v is None for v in row['metrics'].values()))
        self.assertEqual(row['reason'], 'Injury')

    def test_ambiguous_names_and_team_mismatches_are_not_guessed(self):
        roster = copy.deepcopy(ROSTER)
        roster['teams'][0]['players'].append({'id':'other', 'name':'Stephen Curry Jr.'})
        self.assertNotIn('201939', self.normalize(roster=roster)['players'])
        data = payload()
        data['boxscore']['players'][0]['team']['abbreviation'] = 'LAL'
        self.assertNotIn('201939', self.normalize(data)['players'])

    def test_duplicate_box_rows_are_unknown_instead_of_double_counted(self):
        data = payload()
        group = data['boxscore']['players'][0]
        group['statistics'].append(copy.deepcopy(group['statistics'][0]))
        self.assertNotIn('201939', self.normalize(data)['players'])

    def test_halftime_is_explicit_and_final_does_not_become_halftime(self):
        result = self.normalize()
        self.assertTrue(result['game']['halftime'])
        self.assertEqual(result['game']['away']['score'], 50)
        data = payload();status = data['header']['competitions'][0]['status']
        status['type'] = {'state':'in', 'name':'STATUS_IN_PROGRESS', 'detail':'End of 2nd'}
        self.assertFalse(self.normalize(data)['game']['halftime'])
        status['period'] = 5;status['type'] = {'state':'post', 'completed':True, 'detail':'Final/OT'}
        self.assertEqual(self.normalize(data)['game']['status'], 3)
        self.assertFalse(self.normalize(data)['game']['halftime'])

    def test_cache_is_shared_across_stats_and_failures_preserve_snapshot_time(self):
        now = [1000];calls = [];broken = [False]
        def request(resource, params):
            calls.append((resource,params))
            if broken[0]:raise OSError('Offline')
            return {'events':[{'id':'123', 'competitions':[competition()]}]} if resource == 'scoreboard' else payload()
        with TemporaryDirectory() as directory:
            service = LiveStats(directory, request, lambda:now[0])
            first = service.get(GAME, ROSTER)
            self.assertEqual(calls[0], ('scoreboard', {'dates':'20261021'}))
            self.assertEqual(len(calls), 2)
            now[0] += 10
            self.assertTrue(service.get(GAME, ROSTER, refresh=True)['cached'])
            self.assertEqual(len(calls), 2)
            now[0] += 25;broken[0] = True
            stale = service.get(GAME, ROSTER)
            self.assertTrue(stale['stale'])
            self.assertEqual(stale['fetchedAt'], first['fetchedAt'])
            self.assertEqual(stale['players'], first['players'])
            now[0] += 1
            self.assertTrue(service.get(GAME, ROSTER)['stale'])
            self.assertEqual(len(calls), 3)  # Failure retry cooldown.
            now[0] += 31;broken[0] = False
            self.assertFalse(service.get(GAME, ROSTER)['stale'])

    def test_unavailable_live_totals_do_not_create_zero_snapshot(self):
        data = payload();data['boxscore']['players'] = []
        with self.assertRaises(ValueError):self.normalize(data)
        data['header']['competitions'][0]['status']['type'] = {'state':'pre'}
        self.assertEqual(self.normalize(data)['players'], {})

    def test_live_cache_allows_the_next_thirty_second_poll(self):
        now = [1000];calls = []
        def request(resource, params):
            calls.append(resource)
            return {'events':[{'id':'123', 'competitions':[competition()]}]} if resource == 'scoreboard' else payload()
        with TemporaryDirectory() as directory:
            service = LiveStats(directory, request, lambda:now[0])
            service.get(GAME, ROSTER)
            now[0] += 29  # Slightly early because of response latency / timer jitter.
            self.assertFalse(service.get(GAME, ROSTER)['cached'])
            self.assertEqual(calls, ['scoreboard','summary','summary'])


if __name__ == '__main__':unittest.main()
