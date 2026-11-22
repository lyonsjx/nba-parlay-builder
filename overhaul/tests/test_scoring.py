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


class BoxMatchupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "scoring.db")
        self.target = game()
        self.target["rosters"]["team-A"]["D"] = "Fourth Player"
        self.target["roster_positions"] = {"team-A": {"A": "G-F"}}
        self.store.save_nba_game(self.target, [], [], NOW)

    def final(
        self,
        gid="first",
        *,
        received=NOW,
        missing_position=False,
        change_score=0,
        rebounds=(3, 8, 2),
        chances=(6, 14, 4),
        assists=(1, 1, 1),
        shots=(),
        teammate_status="dnp",
        **changes,
    ):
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
            row("A", "team-A", 30, 2, 1, 4, {"B": "played", "D": teammate_status}),
            row("B", "team-A", 10, 2, 0, 0, {"A": "played"}),
            row("C", "other", 24, 1, 1, 1, {}),
        ]
        for player, boards, tracked, ast in zip(rows, rebounds, chances, assists, strict=True):
            player.update(rebounds=boards, rebound_chances=tracked, assists=ast)
        self.store.save_nba_game(context, rows, shots, received)

    def report(self, name, now=NOW, **changes):
        payload = {"player_id": "A", "team_id": "team-A", "game_id": self.target["id"], **changes}
        return Application(self.store, now).research(payload)["matchup"][name]

    def test_one_game_free_throws_role_precedence_direction_and_zero(self):
        self.final()
        result = self.report("scoring", shot_type="catch_and_shoot")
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
        no_match = self.report("scoring", absent_teammates=["B"])
        self.assertIsNone(no_match["player"]["per_game"])
        self.assertEqual(no_match["rows"], result["rows"])

    def test_partial_position_bounds_keep_all_games_and_ignore_standalone_rows(self):
        self.final()
        self.final("second", missing_position=True)
        # A hand import that duplicates an NBA identity has no authority over a team box.
        self.store.import_bundle(
            {"schema_version": 1, "logs": [asdict(replace(log(1), game_id="first", two_made=12))]}
        )
        result = self.report("scoring")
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
        original = self.report("scoring")
        self.assertEqual(original["coverage"]["opponent"]["unavailable_games"], 1)
        self.assertIsNone(original["rows"][0]["opponent"]["per_game_min"])
        self.assertEqual(self.report("scoring", LATER)["rows"][0]["opponent"]["per_game_min"], 15)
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
        result = self.report("scoring", LATER)
        self.assertEqual(result["coverage"]["league"]["games"], 3)
        self.assertEqual(result["rows"][0]["league"]["per_game_min"], 2)

    def test_rebounds_and_chances_by_role_on_the_first_game(self):
        self.final(missing_position=True)
        report = self.report("rebounding", shot_type="pbp_pull_up", shooters="guards")
        for metric, lower, upper, reference in (("rebounds", 3, 11, 2), ("rebound_chances", 6, 20, 4)):
            result = report[metric]
            rows = {r["position"]: r for r in result["rows"]}
            self.assertEqual(result["player"]["per_game"], lower)
            self.assertEqual(result["player"]["games"], 1)
            self.assertEqual(rows["guard"]["opponent"]["per_game_min"], lower)
            self.assertEqual(rows["guard"]["opponent"]["per_game_max"], upper)
            self.assertAlmostEqual(rows["guard"]["opponent"]["per_36"], lower * 36 / 30)
            self.assertEqual(rows["all"]["opponent"]["per_game_min"], upper)
            self.assertEqual(rows["all"]["league"]["per_game_min"], reference)

    def test_chance_denominators_cover_partial_missing_and_true_zero(self):
        self.final(chances=(0, 12, 5))
        self.final("partial", chances=(10, None, 5), teammate_status="out")
        self.final("missing", chances=(None, None, 5))
        result = self.report("rebounding")
        chances = result["rebound_chances"]
        self.assertEqual(result["rebounds"]["coverage"]["opponent"]["games"], 3)
        c = chances["coverage"]["opponent"]
        self.assertEqual((c["games"], c["partial_games"], c["missing_games"]), (1, 1, 1))
        rows = {r["position"]: r["opponent"] for r in chances["rows"]}
        self.assertEqual(rows["guard"]["per_game_min"], 0)
        self.assertEqual(rows["guard"]["minutes"], 60)
        self.assertEqual(rows["guard"]["per_36"], 6)
        self.assertEqual(rows["all"]["per_game_min"], 12)
        self.assertEqual(chances["player"]["per_game"], 5)
        self.assertEqual(chances["player"]["games"], 2)
        self.assertIsNone(rows["forward"]["per_36"])
        split = self.report("rebounding", absent_teammates=["D"])
        self.assertEqual(split["rebound_chances"]["player"]["per_game"], 10)
        self.assertEqual(split["rebound_chances"]["rows"], chances["rows"])

    def test_rebound_box_reconciliation_and_as_of_tracking_revisions(self):
        bad = {**self.target["away"], "score": 15, "player_rebounds": 17}
        self.final(away=bad, chances=(None, None, 4))
        original = self.report("rebounding")
        self.assertEqual(original["rebounds"]["coverage"]["opponent"]["unavailable_games"], 1)
        self.assertIsNone(original["rebound_chances"]["player"]["rebound_chances"])
        self.assertEqual(self.report("scoring")["player"]["points"], 11)
        self.final(away={**bad, "player_rebounds": 11}, received=LATER, chances=(0, 0, 0))
        self.final("older", season="2025-26", chances=(100, 100, 100))
        self.final("live", status=2, chances=(100, 100, 100))
        self.assertIsNone(self.report("rebounding")["rebounds"]["player"]["per_game"])
        latest = self.report("rebounding", LATER)
        self.assertEqual(latest["rebounds"]["player"]["per_game"], 3)
        self.assertEqual(latest["rebound_chances"]["player"]["per_game"], 0)
        self.assertEqual(latest["rebound_chances"]["coverage"]["opponent"]["games"], 1)

    def test_assists_use_passer_role_basket_zone_and_all_official_credits(self):
        def made(event, passer, scorer, zone):
            return {
                "event_id": event,
                "team": "team-A",
                "passer": passer,
                "shooter": scorer,
                "zone": zone,
                "made": True,
            }

        rim = made("1", "A", "B", "restricted_area")
        corner = made("2", "B", "A", "right_corner_three")
        shots = [
            rim,
            rim,
            corner,
            made("3", "A", "B", None),
            {**rim, "event_id": "4", "made": False},
            {**rim, "event_id": "5", "shooter": "A"},
        ]
        self.final(assists=(3, 1, 0), shots=shots)
        report = self.report("assists", shot_type="pull_up")
        roles = {r["position"]: r for r in report["rows"]}
        self.assertEqual(report["player"]["per_game"], 3)
        self.assertAlmostEqual(roles["guard"]["opponent"]["per_36"], 3.6)
        self.assertEqual(roles["guard"]["opponent"]["locations"]["zones"]["restricted_area"], 1)
        self.assertEqual(roles["center"]["opponent"]["locations"]["zones"]["right_corner_three"], 1)
        location = roles["all"]["opponent"]["locations"]
        self.assertEqual((location["located"], location["unresolved"]), (2, 2))
        self.assertEqual(report["player"]["locations"]["unresolved"], 2)
        self.assertEqual(roles["all"]["league"]["per_game_min"], 0)
        self.assertEqual(
            report["recipients"],
            [
                {"recipient_id": "B", "zone": "restricted_area", "assists": 1},
                {"recipient_id": "B", "zone": None, "assists": 1},
            ],
        )
        self.final("second", teammate_status="out", assists=(0, 1, 0), shots=[corner])
        split = self.report("assists", absent_teammates=["D"])
        self.assertEqual((split["player"]["games"], split["player"]["assists"]), (1, 0))
        self.assertEqual(split["recipients"], [])
        self.assertEqual(split["rows"], self.report("assists")["rows"])

    def test_conflicting_and_overcredited_plays_cannot_create_zone_evidence(self):
        play = {
            "event_id": "1",
            "team": "team-A",
            "passer": "A",
            "shooter": "B",
            "zone": "paint",
            "made": True,
        }
        self.final(
            assists=(1, 1, 0),
            shots=[
                play,
                {**play, "event_id": "2"},
                {**play, "event_id": "3", "passer": "B", "shooter": "A"},
                {**play, "event_id": "3", "passer": "B", "shooter": "A", "zone": "mid_range"},
                {**play, "event_id": "4", "passer": "B", "shooter": "C"},
            ],
            missing_position=True,
        )
        report = self.report("assists")
        rows = {r["position"]: r["opponent"] for r in report["rows"]}
        self.assertEqual((rows["guard"]["per_game_min"], rows["guard"]["per_game_max"]), (1, 2))
        self.assertEqual(
            (rows["all"]["locations"]["located"], rows["all"]["locations"]["unresolved"]), (0, 2)
        )
        self.assertEqual(report["recipients"], [])

    def test_historical_recipients_use_the_same_official_credit_check(self):
        play = {
            "event_id": "8",
            "team": "team-A",
            "passer": "A",
            "shooter": "B",
            "zone": "paint",
            "made": True,
        }
        self.final(shots=[play, {**play, "event_id": "9"}], assists=(1, 1, 0))
        historical = {"game_id": "history:team-A"}
        self.assertIsNone(self.report("assists", **historical))
        self.assertEqual(self.report("destinations", **historical), [])
        sample = self.report("player_assists", **historical)
        self.assertEqual((sample["assists"], sample["locations"]["unresolved"]), (1, 1))

    def test_team_assist_revision_controls_rates_and_locations_at_decision_time(self):
        team = {**self.target["away"], "score": 15, "player_assists": 9}
        shot = {
            "event_id": "1",
            "team": "team-A",
            "passer": "A",
            "shooter": "B",
            "zone": "mid_range",
            "made": True,
        }
        self.final(away=team, shots=[shot])
        self.final(away={**team, "player_assists": 2}, shots=[shot], received=LATER)
        self.final("prior", season="2025-26", assists=(3, 2, 0), shots=[shot])
        self.final("ongoing", status=2, shots=[shot])
        old = self.report("assists")
        self.assertEqual(old["coverage"]["opponent"]["unavailable_games"], 1)
        self.assertIsNone(old["player"]["per_game"])
        self.assertEqual(old["player"]["locations"]["located"], 0)
        new = self.report("assists", LATER)
        self.assertEqual(new["coverage"]["opponent"]["games"], 1)
        self.assertEqual(new["rows"][0]["opponent"]["per_game_min"], 2)
        self.assertEqual(new["player"]["locations"]["located"], 1)
