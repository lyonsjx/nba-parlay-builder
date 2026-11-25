import unittest
from copy import deepcopy

from courtside.bookfeeds import matched_wire_boards
from test_core import NOW, START
from test_ingestion import game


class FanLineTests(unittest.TestCase):
    def setUp(self):
        self.market = {
            "league": "nba",
            "event_id": "feed-event",
            "home_team": "Boston Celtics",
            "away_team": "Toronto Raptors",
            "start_time": START,
            "market_id": "market",
            "category": "player_prop",
            "period": "game",
            "status": "OPEN",
            "inplay": False,
            "market_name": "Player Alpha - Points",
            "market_type": "PLAYER_E_TOTAL_POINTS",
            "updated_at": NOW,
            "selections": [
                {
                    "name": "Player Alpha Over",
                    "status": "ACTIVE",
                    "handicap": 13.5,
                    "american": 100,
                    "selection_id": 11,
                },
                {
                    "name": "Player Alpha Under",
                    "status": "ACTIVE",
                    "handicap": 13.5,
                    "american": -128,
                    "selection_id": 12,
                },
            ],
        }

    def parse(self, *markets, when=NOW):
        data = {
            "ok": True,
            "state": "nj",
            "sequence": 10,
            "markets": list(markets),
        }
        return dict(matched_wire_boards(data, [game()], when))

    def test_standard_contract_and_source_time(self):
        (row,) = self.parse(self.market)["game-A"]
        self.assertEqual(
            (row["player_id"], row["book"], row["line"], row["observed_at"]),
            ("A", "fanduel", 13.5, NOW),
        )
        self.assertEqual(row["over_odds"], 2)
        self.assertAlmostEqual(row["under_odds"], 1 + 100 / 128)

    def milestone(self, name="2+ Assists", kind="TO_RECORD_2+_ASSISTS"):
        return {**self.market, "market_name": name, "market_type": kind,
                "selections": [{"name": "Player Alpha", "status": "ACTIVE", "selection_id": 21,
                                "american": -136}]}

    def test_milestone_is_the_offered_over_only(self):
        for name, kind, stat, threshold in [("2+ Assists", "TO_RECORD_2+_ASSISTS", "assists", 2),
                                            ("10+ Points", "TO_SCORE_10+_POINTS", "points", 10),
                                            ("4+ Rebounds", "TO_RECORD_4+_REBOUNDS", "rebounds", 4),
                                            ("1+ Threes", "1+_MADE_THREES", "threes", 1)]:
            with self.subTest(name=name):
                row, = self.parse(self.milestone(name, kind))["game-A"]
                self.assertEqual((row["stat"], row["threshold"], row["line"]), (stat, threshold, threshold - 0.5))
                self.assertAlmostEqual(row["over_odds"], 1 + 100 / 136)
                self.assertNotIn("under_odds", row)
                self.assertEqual(row["selection_id"], "21")

    def test_milestone_rejects_wrong_contract_and_unavailable_selections(self):
        market = self.milestone()
        invalid = [{"market_name": "3+ Assists"}, {"period": "half"},
                   {"market_type": "PLAYER_A_ASSISTS"}, {"updated_at": START}]
        for field, value in [("american", 0), ("name", "Unknown"), ("status", "SUSPENDED")]:
            invalid.append({"selections": [{**market["selections"][0], field: value}]})
        for change in invalid:
            with self.subTest(change=change):
                self.assertEqual(self.parse({**market, **change})["game-A"], [])
        self.assertEqual(self.parse(market, market)["game-A"], [])

    def test_combination_requires_the_exact_two_sided_contract(self):
        name = self.market["market_name"].rpartition(" - ")[0]
        combined = {**self.market, "market_type": "PLAYER_A_TOTAL_POINTS_+_REBOUNDS",
                    "market_name": name + " - Pts + Reb"}
        row, = self.parse(combined)["game-A"]
        self.assertEqual(row["stat"], "points_rebounds")
        self.assertFalse(self.parse({**combined, "market_name": name + " - Pts + Ast"})["game-A"])

    def test_ambiguous_mismatched_or_unavailable_contract(self):
        for change in [
            {"period": "half"},
            {"status": "SUSPENDED"},
            {"market_type": "PLAYER_POINTS_ALTERNATE"},
            {"market_name": "Unknown - Points"},
            {"updated_at": START},
            {"selections": self.market["selections"][:1]},
        ]:
            with self.subTest(change=change):
                self.assertEqual(self.parse({**self.market, **change})["game-A"], [])
        changed = deepcopy(self.market)
        changed["selections"][1]["handicap"] = 14.5
        self.assertEqual(self.parse(changed)["game-A"], [])
        self.assertEqual(self.parse(self.market, self.market)["game-A"], [])

    def test_identity_and_tip_gates(self):
        self.assertFalse(self.parse({**self.market, "home_team": "Chicago Bulls"}))
        self.assertFalse(self.parse({**self.market, "inplay": True}))
        self.assertFalse(self.parse(self.market, when=START))
        self.assertFalse(
            self.parse(self.market, {**self.market, "event_id": "other-event"})
        )

    def test_refresh_withdraws_a_disappearing_fixture_and_preserves_history(self):
        from datetime import datetime, timedelta
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from courtside.bookfeeds import sync_fanline
        from courtside.store import Store

        first = datetime.fromisoformat(NOW)
        later = first + timedelta(minutes=2)
        with TemporaryDirectory() as directory:
            store = Store(Path(directory) / "test.sqlite")
            store.save_nba_game(game(), [], [], first - timedelta(seconds=1))
            data = {"ok": True, "state": "nj", "sequence": 10, "markets": [self.market, self.milestone()]}
            with (
                patch(
                    "courtside.bookfeeds.read_board",
                    side_effect=[data, {**data, "sequence": 11, "markets": []}],
                ),
                patch("courtside.bookfeeds.datetime") as clock,
            ):
                clock.now.side_effect = [first, first, later, later]
                capture = sync_fanline(store)
                self.assertEqual((capture["markets"], capture["milestones"]), (1, 1))
                self.assertEqual(sync_fanline(store)["markets"], 0)
            alt, = store.fanduel_milestones([game()], first)
            self.assertEqual(alt["threshold"], 2)
            self.assertEqual(store.fanduel_milestones([game()], later), [])
            self.assertEqual(len(store.board_markets(first)), 1)
            self.assertEqual(store.board_markets(later), [])

    def test_fanduel_never_uses_shared_quota_even_when_wire_fails(self):
        from datetime import date
        from unittest.mock import Mock, patch

        from courtside.odds import sync_odds

        shared = Mock(side_effect=AssertionError("Shared request made for FanDuel"))
        day = date(2026, 11, 21)
        with patch("courtside.bookfeeds.sync_fanline") as wire:
            wire.return_value = {"markets": 1}
            self.assertEqual(sync_odds(None, day, " FanDuel ", request=shared), {"markets": 1})
            wire.assert_called_once_with(None, day)
            wire.side_effect = ValueError("FanLine unavailable")
            with self.assertRaisesRegex(ValueError, "FanLine unavailable"):
                sync_odds(None, day, "fanduel", request=shared)
        with self.assertRaisesRegex(ValueError, "one sportsbook"):
            sync_odds(None, day, "draftkings,fanduel", request=shared)
        shared.assert_not_called()
