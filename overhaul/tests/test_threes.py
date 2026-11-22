import tempfile
import unittest
from datetime import date
from pathlib import Path

from courtside.domain import Scenario
from courtside.shooting_feed import DISTANCE, STYLE, game_partition, parse, query
from courtside.store import Store
from courtside.threes import overlap_bounds, three_matchup
from test_core import log

GID = "0022600001"
STAMP = "2026-11-20T10:00:00+00:00"
AFTER = "2026-11-20T11:00:00+00:00"


class ThreeTests(unittest.TestCase):
    def test_query_rejects_wrong_filter_date_and_conflicting_events(self):
        _, params = query(date(2026, 11, 18), "2026-27", "Regular Season", "chart")
        headers = [
            "GAME_ID",
            "GAME_EVENT_ID",
            "PLAYER_ID",
            "TEAM_ID",
            "SHOT_MADE_FLAG",
            "SHOT_ATTEMPTED_FLAG",
            "SHOT_ZONE_BASIC",
            "SHOT_TYPE",
            "GAME_DATE",
        ]
        row = [GID, 42, 5, 6, 1, 1, "Left Corner 3", "3PT Field Goal", "20261118"]
        table = {"name": "Shot_Chart_Detail", "headers": headers, "rowSet": [row, row]}
        fixture = {"parameters": params, "resultSets": [table]}
        self.assertEqual(
            parse(fixture, params, "chart"), {GID: {"42": ["6", "5", 1, "left_corner_three"]}}
        )
        with self.assertRaisesRegex(ValueError, "different Date"):
            parse(fixture, {**params, "DateFrom": "11/19/2026"}, "chart")
        table["rowSet"].append([*row[:4], 0, *row[5:]])
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            parse(fixture, params, "chart")

    def test_daily_batch_corrections_are_atomic_asof_and_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "store.db")
            store.save_nba_game({"id": GID}, [], [], STAMP)
            key = ("2026-11-18", "2026-27", "Regular Season")
            initial = {"open": ("nba1", {"5": ["6", 1, 2]}), "tight": ("nba2", {"5": ["6", 0, 1]})}
            self.assertEqual(store.save_shooting(*key, initial, STAMP, STAMP), 2)
            self.assertEqual(store.save_shooting(*key, initial, AFTER, AFTER), 0)
            correction = {"open": ("nba1", {"5": ["6", 1, 3]})}
            with self.assertRaisesRegex(ValueError, "Empty"):
                store.save_shooting(*key, {**correction, "tight": ("nba2", {})}, AFTER, AFTER)
            self.assertEqual(store.shooting(key[1], AFTER)[key]["open"]["5"][2], 2)
            store.save_shooting(*key, correction, AFTER, AFTER)
            self.assertEqual(store.shooting(key[1], STAMP)[key]["open"]["5"][2], 2)
            self.assertEqual(store.shooting(key[1], AFTER)[key]["open"]["5"][2], 3)

    def test_location_style_and_possession_denominators_and_scope(self):
        player = log(1, game_id=GID, player_id="p", team_id="T", three_made=1, three_attempts=3)
        other = log(1, game_id=GID, player_id="q", team_id="U", three_made=0, three_attempts=0)
        g = {
            "id": GID,
            "season": "2026-27",
            "startsAt": "2026-11-19T01:00:00Z",
            "status": 3,
            "home": {"id": "U", "three_made": 0, "three_attempts": 0},
            "away": {"id": "T", "three_made": 1, "three_attempts": 3},
            "rosters": {"T": {"p": "Shooter"}, "U": {"q": "Other"}},
            "positions": {"T": {"p": "G"}, "U": {"q": "F"}},
        }
        chart = {
            "1": ["T", "p", 1, "left_corner_three"],
            "2": ["T", "p", 0, "left_corner_three"],
            "3": ["T", "p", 0, "above_break_three"],
        }
        daily = {k: {} for k in (*STYLE, *DISTANCE)}
        daily.update(
            chart={GID: chart},
            possessions={GID: {"T": 100, "U": 90}},
            overall={"p": ["new_team", 1, 3]},
            catch={"p": ["new_team", 1, 2]},
            pull={"p": ["new_team", 0, 1]},
            open={"p": ["new_team", 1, 2]},
        )

        def report(selected=None):
            return three_matchup(
                {GID: [player, other]},
                {GID: g},
                {game_partition(g): daily},
                {"id": "U", "abbreviation": "OPP"},
                Scenario("p", "T"),
                selected,
                {},
            )

        shooter = report()["player"]
        self.assertEqual(shooter["style"]["rows"]["catch"]["pct"], 0.5)
        self.assertEqual(shooter["zones"]["rows"]["left_corner_three"]["share"], 2 / 3)
        defense = report(set())["opponent_samples"]["guard"]
        self.assertEqual(report(set())["player"]["box"]["appearances"], 0)
        self.assertEqual(defense["style"]["rows"]["catch"]["a100"], 2)
        self.assertIsNone(defense["distance"]["rows"]["open"]["a100"])
        self.assertEqual(defense["distance"]["rows"]["unknown"]["attempts"], 1)
        self.assertEqual(report()["league"]["forward"]["box"]["rows"]["all"]["a100"], 0)
        del daily["pull"]
        self.assertEqual(report()["player"]["style"]["appearances"], 0)
        self.assertEqual(report()["player"]["box"]["attempts"], 3)

    def test_joint_bounds_and_confirmed_tags(self):
        full = {
            "zones": {"left_corner_three": (1, 3), "above_break_three": (2, 4)},
            "style": {"catch": (2, 4), "pull": (1, 3)},
        }
        key = ("catch", "left_corner_three", "made")
        bounds = overlap_bounds(full, [])
        self.assertEqual((bounds[*key, "low"], bounds[*key, "high"]), (0, 1))
        tagged = overlap_bounds(full, [("left_corner_three", "catch", 1)])
        self.assertEqual((tagged[*key, "low"], tagged[*key, "high"]), (1, 1))
        self.assertIsNone(overlap_bounds(full, [("left_corner_three", "catch", 1)] * 2))
