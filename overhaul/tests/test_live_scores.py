import tempfile
import unittest
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock

from courtside.domain import utc
from courtside.live_scores import LiveScores, live_box
from courtside.store import Store
from test_core import NOW, START
from test_ingestion import game


class LiveScoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Store(Path(directory.name) / "live.sqlite3")
        self.gid = "0020000001"
        self.game = dict(game(), id=self.gid)
        self.store.save_nba_game(self.game, [], [], NOW)
        self.now = utc(START)
        self.payload = {
            "game": {
                "gameId": self.gid,
                "gameTimeUTC": START,
                "gameStatus": 2,
                "gameStatusText": "Q3 8:10",
                "awayTeam": {
                    "teamId": "team-A",
                    "score": 62,
                    "players": [
                        {
                            "personId": 1,
                            "played": "1",
                            "statistics": {"assists": 0, "reboundsTotal": 4},
                        },
                        {"personId": 2, "played": "0", "statistics": {"points": 0}},
                    ],
                },
                "homeTeam": {
                    "teamId": "other",
                    "score": 63,
                    "inactives": [{"personId": 3}],
                },
            },
            "playByPlay": {
                "gameId": self.gid,
                "actions": [{"description": "Rebound", "timeActual": START}],
            },
        }
        self.read = Mock(return_value=self.payload)
        self.scores = LiveScores(self.read)
        self.addCleanup(self.scores.pool.shutdown)

    def board(self, seconds=0):
        return self.scores.boards(
            self.store, [self.gid, self.gid], self.now + timedelta(seconds=seconds)
        )[self.gid]

    def test_box_identity_participation_and_zero_vs_missing(self):
        board = self.board()
        self.assertEqual(
            (board["phase"], board["clock"], board["home"]["score"]),
            ("live", "Q3 8:10", 63),
        )
        self.assertEqual(board["play"]["text"], "Rebound")
        players = board["players"]["team-A"]
        self.assertEqual(players["1"]["assists"], 0)
        self.assertIsNone(players["1"]["points"])
        self.assertTrue(players["1"]["played"])
        self.assertFalse(players["2"]["played"])
        self.assertTrue(board["players"]["other"]["3"]["inactive"])
        self.payload["playByPlay"]["gameId"] = "another-game"
        self.assertNotIn("play", live_box(self.game, self.now, self.read))
        self.payload["game"]["awayTeam"]["teamId"] = "another-team"
        with self.assertRaisesRegex(ValueError, "identity"):
            live_box(self.game, self.now, self.read)

    def test_deduplication_correction_delayed_feed_and_final_without_grading(self):
        first = self.board()
        self.assertEqual(self.board(5), first)
        self.assertEqual(self.read.call_count, 1)
        self.payload["game"]["awayTeam"]["players"][0]["statistics"][
            "reboundsTotal"
        ] = 3
        correction = self.board(21)
        self.assertEqual(correction["players"]["team-A"]["1"]["rebounds"], 3)
        self.read.side_effect = TimeoutError()
        delayed = self.board(42)
        self.assertTrue(delayed["stale"])
        self.assertEqual(delayed["checked"], correction["checked"])
        self.assertEqual(delayed["players"], correction["players"])
        self.read.side_effect = None
        self.payload["game"]["gameStatus"] = 3
        final = self.board(63)
        self.assertEqual(final["phase"], "final")
        self.assertFalse(final["graded"])
        self.assertFalse(final["stale"])
        self.payload["game"]["gameStatus"] = 2
        self.assertEqual(self.board(130)["phase"], "final")

    def test_schedule_and_request_bounds(self):
        self.assertEqual(self.board(-3600)["phase"], "scheduled")
        self.assertEqual(self.board(9 * 3600)["phase"], "waiting")
        self.assertEqual(self.scores.boards(self.store, ["0020000509"], self.now), {})
        with self.assertRaises(ValueError):
            self.scores.boards(self.store, ["../other"], self.now)
        self.read.assert_not_called()

    def test_older_live_box_is_ignored_and_retry_recovers(self):
        self.board()
        older = deepcopy(self.payload)
        older["playByPlay"]["actions"][0]["timeActual"] = (
            self.now - timedelta(minutes=1)
        ).isoformat()
        self.read.return_value = older
        self.assertTrue(self.board(20)["stale"])
        self.read.return_value = self.payload
        self.assertFalse(self.board(40)["stale"])
