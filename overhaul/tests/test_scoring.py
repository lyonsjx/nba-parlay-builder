import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

from test_core import NOW, START, log
from test_ingestion import game

from courtside.application import Application
from courtside.store import Store

PAST = "2026-11-19T23:00:00Z"
LATER = "2026-11-21T18:05:00Z"


class PointsMatchupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "scoring.db")
        self.target = game()
        self.target["roster_positions"] = {"team-A": {"A": "G-F"}}
        self.store.save_nba_game(self.target, [], [], NOW)

    def final(self, gid="first", *, received=NOW, missing_position=False, change_score=0, **changes):
        away = {**self.target["away"], "score": 15 + change_score}
        home = {**self.target["home"], "score": 6}
        context = {
            **self.target,
            "id": gid,
            "status": 3,
            "startsAt": PAST,
            "away": away,
            "home": home,
            "positions": {
                "team-A": {"A": "F", "B": "" if missing_position else "C"},
                "other": {"C": "PF"},
            },
            **changes,
        }

        def row(pid, tid, mins, twos, threes, free, statuses):
            return asdict(
                replace(
                    log(1, statuses),
                    game_id=gid,
                    player_id=pid,
                    team_id=tid,
                    played_at=context["startsAt"],
                    available_at=received,
                    minutes=mins,
                    two_made=twos,
                    three_made=threes,
                    ft_made=free,
                )
            )

        rows = [
            row("A", "team-A", 30, 2, 1, 4, {"B": "played"}),
            row("B", "team-A", 10, 2, 0, 0, {"A": "played"}),
            row("C", "other", 24, 1, 1, 1, {}),
        ]
        self.store.save_nba_game(context, rows, [], received)

    def scoring(self, now=NOW, **changes):
        payload = {"player_id": "A", "team_id": "team-A", "game_id": self.target["id"], **changes}
        return Application(self.store, now).research(payload)["matchup"]["scoring"]

    def test_one_game_free_throws_role_precedence_direction_and_zero(self):
        self.final()
        result = self.scoring(shot_type="catch_and_shoot")
        rows = {r["position"]: r for r in result["rows"]}
        self.assertEqual(result["player"]["position"], "guard")
        self.assertEqual(result["player"]["per_game"], 11)
        self.assertAlmostEqual(result["player"]["per_36"], 13.2)
        self.assertEqual(rows["all"]["opponent"]["per_game_min"], 15)
        self.assertEqual(rows["all"]["league"]["per_game_min"], 6)
        self.assertEqual(rows["guard"]["opponent"]["per_game_min"], 11)
        self.assertEqual(rows["guard"]["opponent"]["per_game_max"], 11)
        self.assertEqual(rows["forward"]["opponent"]["per_game_min"], 0)
        self.assertIsNone(rows["forward"]["opponent"]["per_36"])
        self.assertEqual(rows["forward"]["league"]["per_36"], 9)
        no_match = self.scoring(absent_teammates=["B"])
        self.assertIsNone(no_match["player"]["per_game"])
        self.assertEqual(no_match["rows"], result["rows"])

    def test_partial_position_bounds_keep_all_games_and_ignore_standalone_rows(self):
        self.final()
        self.final("second", missing_position=True)
        # A hand import that duplicates an NBA identity has no authority over a team box.
        self.store.import_bundle(
            {"schema_version": 1, "logs": [asdict(replace(log(1), game_id="first", two_made=12))]}
        )
        result = self.scoring()
        rows = {r["position"]: r["opponent"] for r in result["rows"]}
        self.assertEqual(
            result["coverage"]["opponent"],
            {
                "games": 2,
                "fully_positioned_games": 1,
                "unavailable_games": 0,
                "unassigned_points": 4,
                "unassigned_minutes": 10,
            },
        )
        self.assertEqual((rows["guard"]["per_game_min"], rows["guard"]["per_game_max"]), (11, 13))
        self.assertEqual((rows["center"]["per_game_min"], rows["center"]["per_game_max"]), (2, 4))
        self.assertEqual(rows["center"]["minutes"], 10)
        self.assertAlmostEqual(rows["center"]["per_36"], 14.4)
        self.assertEqual(result["player"]["points"], 22)

    def test_cutoff_revisions_score_reconciliation_and_reference_team_games(self):
        self.final(change_score=1)
        self.final(received=LATER)
        self.final("future-final", startsAt=START, received="2026-11-22T04:00:00Z")
        self.final("prior-season", season="2025-26")
        self.final("live", status=2)
        original = self.scoring()
        self.assertEqual(original["coverage"]["opponent"]["unavailable_games"], 1)
        self.assertIsNone(original["rows"][0]["opponent"]["per_game_min"])
        self.assertEqual(self.scoring(LATER)["rows"][0]["opponent"]["per_game_min"], 15)
        # In a neutral matchup both scoring teams contribute separate defense exposures.
        other = {**self.target["home"], "id": "new-team", "score": 0}
        neutral = {
            **self.target,
            "id": "neutral",
            "status": 3,
            "startsAt": PAST,
            "home": other,
            "away": {**self.target["away"], "score": 0},
            "rosters": {"team-A": {"A": "A"}, "new-team": {"D": "D"}},
        }
        zero = replace(
            log(1),
            game_id="neutral",
            played_at=PAST,
            available_at=LATER,
            two_made=0,
            three_made=0,
            ft_made=0,
        )
        self.store.save_nba_game(
            neutral, [asdict(zero), asdict(replace(zero, team_id="new-team", player_id="D"))], [], LATER
        )
        result = self.scoring(LATER)
        self.assertEqual(result["coverage"]["league"]["games"], 3)
        self.assertEqual(result["rows"][0]["league"]["per_game_min"], 2)
