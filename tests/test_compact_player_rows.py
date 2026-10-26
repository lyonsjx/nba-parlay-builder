"""Descriptive market history, isolated fixtures and scoped source preservation."""
import copy
import hashlib
import json
import unittest
from pathlib import Path
from market_player_history import recent_performances
from compact_player_rows_audit_guard import before_compact_player_rows
from player_context_sync_audit_guard import before_player_context_sync

ROOT = Path(__file__).resolve().parents[1]
MODEL = {'currentSeason': '2026-27', 'seasonType': 'Regular Season', 'asOfDate': '2026-10-26'}


def game(i, **kw):
    return dict(id=f'002260{i:04}', date=f'2026-10-{i+15:02}', MIN=24,
                PTS=i, REB=2, AST=3, FG3M=1, result='W', team='CHA', opponent='CLE', **kw)


def payload(games):
    return {'player': {'id': '101'}, 'season': '2026-27', 'seasonType': 'Regular Season',
            'games': games, 'fetchedAt': '2026-10-26T04:00:00Z'}


def recent(data, metric='PTS'):
    return recent_performances(data, '101', MODEL, '0022600999', metric)


class CompactPlayerRowsTests(unittest.TestCase):
    def test_newest_is_last_and_only_five_actual_appearances(self):
        x = recent(payload([game(i) for i in [7, 3, 5, 1, 6, 2, 4]]))
        self.assertEqual([g['value'] for g in x['games']], [3, 4, 5, 6, 7])

    def test_short_season_never_padded_or_backfilled(self):
        for n in range(6):
            self.assertEqual(len(recent(payload([game(i) for i in range(1, n+1)]))['games']), n)
        prior = {**game(1), 'date': '2026-04-01'}
        self.assertEqual(recent(payload([prior]))['games'], [])

    def test_real_zero_count_retained_missing_values_not_zero(self):
        x = recent(payload([{**game(1), 'PTS': 0}, {**game(2), 'PTS': None}, {**game(3), 'PTS': False}]))
        self.assertEqual([g['value'] for g in x['games']], [0])

    def test_dnp_unfinished_game_day_future_and_selected_game_excluded(self):
        bad = [{**game(2), 'MIN': 0}, {**game(3), 'result': None},
               {**game(4), 'date': '2026-10-26'}, {**game(5), 'date': '2026-10-27'},
               {**game(6), 'id': '0022600999'}]
        self.assertEqual([g['value'] for g in recent(payload([game(1), *bad]))['games']], [1])

    def test_wrong_player_season_competition_missing_source(self):
        for change in [{'player': {'id': '102'}}, {'season': '2025-26'}, {'seasonType': 'Playoffs'}]:
            self.assertFalse(recent({**payload([game(1)]), **change})['available'])
        self.assertFalse(recent(None)['available'])

    def test_duplicate_games_once_conflicts_omitted(self):
        a, b = game(1), game(2)
        self.assertEqual([g['value'] for g in recent(payload([a, a, b, {**b, 'PTS': 99}]))['games']], [1])

    def test_selected_category_and_combinations_from_actual_stats(self):
        for metric, value in [('PTS', 1), ('REB', 2), ('AST', 3), ('FG3M', 1), ('PRA', 6), ('PR', 3), ('PA', 4), ('RA', 5)]:
            self.assertEqual(recent(payload([game(1)]), metric)['games'][0]['value'], value)
        self.assertEqual(recent(payload([game(1)]), 'STL')['games'], [])

    def test_team_change_keeps_player_history_without_claiming_current_assignment(self):
        x = recent(payload([{**game(1), 'team': 'NYK'}, game(2)]))
        self.assertEqual([g['team'] for g in x['games']], ['NYK', 'CHA'])

    def test_display_payload_has_no_side_effects_and_retains_staleness(self):
        data = {**payload([game(1)]), 'stale': True}; before = copy.deepcopy(data)
        x = recent(data); self.assertEqual(data, before); self.assertTrue(x['stale'])

    def test_reviewed_scope_and_original_model_hashes(self):
        a = json.loads((ROOT/'docs/compact-player-rows-source-hashes.json').read_text())
        for p, h in {**a['sourceHashes'], **a['preservedFrozen'], **a['preservedAuthority']}.items():
            self.assertEqual(hashlib.sha256(before_player_context_sync(p,(ROOT/p).read_bytes())).hexdigest(), h, p)
        for p, h in a['priorHashes'].items():
            self.assertEqual(hashlib.sha256(before_compact_player_rows(p, (ROOT/p).read_bytes())).hexdigest(), h, p)
