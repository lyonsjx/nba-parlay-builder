import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

from courtside.domain import Scenario
from courtside.player_view import player_view
from courtside.store import Store
from test_core import NOW, START, log, market
from test_ingestion import game


class PlayerViewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "data.sqlite")
        self.upcoming = game()
        self.store.save_nba_game(self.upcoming, [], [], NOW)

    def test_archives_require_receipt_before_tip_and_respect_withdrawn_board(self):
        official = dict(self.upcoming, startsAt=START)
        m = market(game_id=official["id"], starts_at=START)
        key = (m.game_id, m.team_id, m.player_id, m.stat, m.book)
        self.store.save_board(m.game_id, m.book, NOW, [asdict(m)])
        self.store.save_board(m.game_id, m.book, START, [asdict(replace(m, line=30.5))])
        self.assertEqual(self.store.historical_lines([official])[key]["line"], m.line)
        self.store.save_board(m.game_id, m.book, "2026-11-21T22:00:00Z", [])
        self.assertEqual(self.store.historical_lines([official]), {})
        self.store.import_bundle(
            {"schema_version": 1, "markets": [asdict(replace(m, observed_at=START))]}
        )
        self.assertEqual(self.store.historical_lines([official]), {})

    def test_player_history_assist_destinations_and_unpriced_peers(self):
        opp = self.upcoming["home"]["id"]
        stat = Scenario("A", "team-A", absent_teammates=("B",))
        rows, games, boxes = [], [], {}
        for i in (1, 2):
            gid = f"002000000{i}"
            p = replace(log(i), game_id=gid)
            g = dict(
                self.upcoming,
                id=gid,
                startsAt=p.played_at,
                status=3,
                positions={"team-A": {"A": "G", "B": "G"}, opp: {}},
            )
            shots = [
                {
                    "event_id": "12",
                    "team": "team-A",
                    "shooter": "B",
                    "passer": "A",
                    "made": True,
                    "zone": "restricted_area",
                }
            ]
            b = replace(p, player_id="B", assists=0)
            self.store.save_nba_game(g, [asdict(p), asdict(b)], shots, NOW)
            rows.append(p)
            games.append(g)
            boxes[gid] = [p, b]
        groups = {"all": rows, "without": [rows[0]]}
        v = player_view(self.store, games, self.upcoming, stat, groups, boxes, "Regular Season", NOW)
        self.assertEqual([r["matched"] for r in v["games"]], [True, False])
        self.assertEqual(v["games"][0]["values"]["points_assists"], rows[0].points + rows[0].assists)
        assist = v["court"]["assists"]
        self.assertEqual((assist["player_count"], assist["defense_count"]), (1, 2))
        self.assertEqual(assist["zones"]["restricted_area"], {"player": 1, "defense": 1, "rank": 1})
        self.assertIsNone(v["peers"][0]["distance"])
        self.assertIsNotNone(v["peers"][1]["distance"])
        self.assertEqual(v["peers"][1]["lines"], {})
        playoffs = player_view(self.store, games, self.upcoming, stat, groups, boxes, "Playoffs", NOW)
        self.assertFalse(playoffs["games"])
        self.assertIsNone(playoffs["court"]["shots"]["zones"]["paint"]["player"])
