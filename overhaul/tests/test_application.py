import tempfile
import unittest
from pathlib import Path

from courtside.application import Application
from courtside.assists import AssistedShot, assist_destinations
from courtside.demo import demo_bundle
from courtside.store import Store
from test_core import NOW, POLICY, market, projection, quote
from courtside.domain import Leg
from dataclasses import asdict


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "application.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def test_empty_workspace_does_not_invent_picks(self):
        state = Application(self.store, NOW).state()
        self.assertEqual(state["card"]["status"], "no_qualifying_selection")
        self.assertEqual(state["data_kind"], "empty")

    def test_demo_end_to_end_absences_minutes_and_no_promotion(self):
        self.store.import_bundle(demo_bundle(NOW))
        app = Application(self.store, NOW)
        state = app.state()
        self.assertEqual(state["data_kind"], "synthetic")
        self.assertEqual(len(state["players"]), 3)
        player = state["players"][0]
        request = {
            "player_id": player["id"],
            "team_id": player["team_id"],
            "game_id": player["game_id"],
            "absent_teammates": ["rotation-wing", "rotation-big"],
            "projected_minutes": 34,
        }
        result = app.research(request)
        self.assertEqual(result["comparison"]["groups"]["without"]["games"], 2)
        self.assertEqual(result["projection"]["projected_minutes"], 34)
        self.assertTrue(result["synthetic"])
        self.assertEqual(result["projection"]["status"], "research_only")
        self.assertEqual(len(result["markets"]), 4)
        self.assertEqual(app.state()["card"]["singles"], [])

    def test_unknown_player_cannot_borrow_other_players_data(self):
        self.store.import_bundle(demo_bundle(NOW))
        with self.assertRaises(ValueError):
            Application(self.store, NOW).research(
                {"player_id": "not-a-player", "team_id": "sample-team-0", "game_id": "sample-game-0"}
            )

    def test_approved_provider_reaches_daily_card_without_changing_anchor(self):
        first, second = (
            Leg(market(), "over"),
            Leg(market(stat="rebounds", line=5.5, over_odds=1.8), "over"),
        )
        self.store.import_bundle(
            {
                "schema_version": 1,
                "synthetic": True,
                "markets": [asdict(first.market), asdict(second.market)],
                "quotes": [asdict(quote(first, second))],
            }
        )
        app = Application(self.store, NOW, [projection()], POLICY)
        card = app.state()["card"]
        self.assertEqual(card["singles"][0]["key"], first.key)
        self.assertEqual(card["slices"][0]["anchor"]["key"], first.key)


class AssistTests(unittest.TestCase):
    def test_destinations_use_only_made_assisted_shots_and_report_missing_zones(self):
        a = AssistedShot("g", "1", "shooter", "passer", True, "left_corner_three", NOW, "test")
        b = AssistedShot("g", "2", "shooter", "passer", False, "left_corner_three", NOW, "test")
        c = AssistedShot("g", "3", "shooter", "passer", True, None, NOW, "test")
        report = assist_destinations([a, a, b, c], "passer", as_of=NOW)
        self.assertEqual(report["recorded_assists"], 2)
        self.assertEqual(report["located_assists"], 1)
        self.assertEqual(report["coverage"], 0.5)
        self.assertFalse(report["pass_release_location_available"])


if __name__ == "__main__":
    unittest.main()
