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
            data = {"ok": True, "state": "nj", "sequence": 10, "markets": [self.market]}
            with (
                patch(
                    "courtside.bookfeeds.read_board",
                    side_effect=[data, {**data, "sequence": 11, "markets": []}],
                ),
                patch("courtside.bookfeeds.datetime") as clock,
            ):
                clock.now.side_effect = [first, first, later, later]
                self.assertEqual(sync_fanline(store)["markets"], 1)
                self.assertEqual(sync_fanline(store)["markets"], 0)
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
