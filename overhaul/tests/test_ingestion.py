import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

from courtside.application import Application
from courtside.domain import Leg, Scenario
from courtside.entry import record
from courtside.injuries import parse_report
from courtside.nba import members
from courtside.odds import parse_board
from courtside.matchup_trial import zone_deltas, empty_bins
from courtside.pricing import correlation_grid
from courtside.paper import evidence
from courtside.profile import profile
from courtside.scenarios import eligible_history
from courtside.store import Store
from test_core import NOW, START, log, market, projection, quote, POLICY


def game():
    def team(tid, abbr, name):
        return dict(id=tid, abbreviation=abbr, name=name, nickname=name.split()[-1])

    return dict(
        id="game-A",
        status=1,
        startsAt=START,
        season="2026-27",
        source="fixture",
        away=team("team-A", "TOR", "Toronto Raptors"),
        home=team("other", "BOS", "Boston Celtics"),
        rosters={"team-A": {"A": "Player Alpha", "B": "Other Beta"}, "other": {"C": "Test Guard"}},
        inactive=[],
    )


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "store.sqlite")
        self.g = game()
        self.store.save_nba_game(self.g, [], [], NOW)
        self.app = Application(self.store, NOW)

    def test_last_full_board_withdraws_markets_and_older_asof_survives(self):
        self.store.save_board("game-A", "book", NOW, [asdict(market())])
        later = "2026-11-21T18:05:00+00:00"
        self.store.save_board("game-A", "book", later, [])
        self.assertEqual(self.store.board_markets(later), [])
        self.assertEqual(len(self.store.board_markets(NOW)), 1)

    def test_provider_join_requires_two_sides_one_player_one_main_line(self):
        outcomes = [
            dict(name=s, point=3.5, description=n, price=1.91)
            for n in ("Player Alpha", "Unknown Name")
            for s in ("Over", "Under")
        ]
        outcomes.append(dict(name="Under", point=8.5, description="Other Beta", price=2))
        group = dict(key="player_assists", last_update=NOW, outcomes=outcomes)
        event = dict(
            id="fd-event",
            sport_key="basketball_nba",
            commence_time=START,
            home_team="Boston Celtics",
            away_team="Toronto Raptors",
            bookmakers=[dict(key="book", markets=[group, {**group, "key": "player_assists_alternate"}])],
        )
        markets, skipped = parse_board(event, self.g, "book", NOW)
        self.assertEqual([(r["player_id"], r["line"]) for r in markets], [("A", 3.5)])
        self.assertEqual(skipped, 2)
        with self.assertRaises(ValueError):
            parse_board({**event, "away_team": "New York Knicks"}, self.g, "book", NOW)

    def test_final_revision_replaces_whole_game_and_replay_is_idempotent(self):
        g = dict(self.g, id="past", status=3)
        row = asdict(log(1, {}))
        self.assertTrue(self.store.save_nba_game(g, [row], [], NOW))
        later = "2026-11-21T18:05:00+00:00"
        self.assertFalse(self.store.save_nba_game(g, [dict(row, available_at=later)], [], later))
        self.store.save_nba_game(g, [], [], later)
        self.assertEqual(len(self.store.load("logs", NOW)), 1)
        self.assertEqual(self.store.load("logs", later), [])

    def test_inactive_distinct_from_coach_decision(self):
        def member(i, minutes):
            return dict(
                personId=i, firstName="Player", familyName=str(i), statistics={"minutes": minutes}
            )

        _, statuses = members(
            {"players": [member(1, "05:03"), member(2, "")], "inactives": [member(3, "")]}
        )
        self.assertEqual(statuses, {"1": "played", "2": "dnp", "3": "out"})

    def test_report_requires_correct_game_date_team_and_player(self):
        source = "Injury Report: 11/21/26 12:45 PM 11/21/2026 TOR@BOS Toronto Raptors Alpha, Player Available Beta, Other Out Boston Celtics Alpha, Player Out Guard, Test Questionable 11/22/2026 TOR@BOS Toronto Raptors Alpha, Player Out"
        published, status = parse_report(source, [self.g])
        self.assertEqual(status, {"game-A": {"A": "Available", "B": "Out", "C": "Questionable"}})
        self.store.save_report(published, NOW, {"players": status, "url": "example"})
        a = next(p for p in self.app.state()["players"] if p["id"] == "A")
        self.assertEqual(a["inactive"], ["B"])
        self.assertNotIn("B", [p["id"] for p in self.app.state()["players"]])
        self.assertFalse(self.store.latest_report("2026-11-21T17:55:00Z"))

    def test_event_classification_requires_matching_shooter_team_game_and_event(self):
        g = dict(self.g, id="earlier", status=3, startsAt="2026-11-19T23:00:00Z")
        shots = [
            dict(
                team="team-A",
                shooter="A",
                made=True,
                passer="B",
                zone="right_corner_three",
                event_id=str(i),
            )
            for i in range(2)
        ]
        self.store.save_nba_game(g, [], shots, NOW)
        classes = [
            dict(
                game_id="earlier",
                event_id=str(i),
                team="team-A",
                shooter=pid,
                shot_type="catch_and_shoot",
                source="test tracking",
                available_at=NOW,
            )
            for i, pid in enumerate(("A", "B"))
        ]
        self.store.import_bundle(dict(schema_version=1, shot_classifications=classes))
        view = profile(self.store, [g], self.g, Scenario("A", "team-A"), NOW, "catch_and_shoot")
        self.assertEqual(view["attempts"], 1)
        self.assertEqual(view["classified"]["offense"], 1)
        self.assertEqual(view["all_attempts"]["offense"], 2)

    def test_prices_and_exact_pair_can_be_entered_then_repriced(self):
        args = dict(
            kind="market",
            player_id="A",
            team_id="team-A",
            game_id="game-A",
            book="Local Book",
            over=110,
            under=-120,
        )
        for stat, line in (("points", 20.5), ("rebounds", 6.5)):
            record(self.app, dict(args, stat=stat, line=line))
        legs = [Leg(m, "over").key for m in self.app.current_markets()]
        record(self.app, dict(kind="pair", legs=legs, price=255))
        self.assertEqual(self.store.load("quotes")[0].decimal_odds, 3.55)
        later = Application(self.store, "2026-11-21T18:05:00Z")
        record(later, dict(args, stat="points", line=21.5))
        with self.assertRaises(ValueError):
            record(later, dict(kind="pair", legs=legs, price=255))

    def test_grading_keeps_same_player_slices_and_standalones_separate(self):
        m1, m2 = market(), market(stat="rebounds", line=5.5, over_odds=1.8)
        q = quote(Leg(m1, "over"), Leg(m2, "over"))
        self.store.import_bundle(
            dict(schema_version=1, markets=[asdict(m1), asdict(m2)], quotes=[asdict(q)])
        )
        card = Application(self.store, NOW, [projection()], POLICY).state()["card"]
        self.store.record_forecast("paper:test", NOW, {**card, "model_version": "fixture"})
        before = evidence(self.store, NOW)
        self.assertEqual(before["pending_or_ungraded"], 2)
        self.store.import_bundle(
            dict(
                schema_version=1,
                logs=[
                    asdict(
                        replace(
                            log(1, {}),
                            game_id=m1.game_id,
                            played_at=START,
                            available_at="2026-11-22T03:00:00Z",
                        )
                    )
                ],
            )
        )
        after = evidence(self.store, "2026-11-22T04:00:00Z")
        self.assertEqual([after[k][0]["predictions"] for k in ("singles", "slices")], [1, 1])

    def test_opponent_feature_is_zero_for_league_average_defense(self):
        league = empty_bins()
        league["mid_range"] = [100, 43]
        league["above_break_three"] = [100, 34]
        delta = zone_deltas(league, league, league, 12)
        self.assertAlmostEqual(delta["points"], 0.0)
        self.assertAlmostEqual(delta["threes"], 0.0)

    def test_correlation_grid_handles_sides_and_constant_props(self):
        a, b = market(stat="points", line=10.5), market(stat="assists", line=2.5)
        draws = [{"points": 9, "assists": 2}, {"points": 12, "assists": 3}]
        grid = correlation_grid(draws, [a, b])[0]["cells"]
        self.assertEqual(grid[0][2], {"phi": 1, "cohit": 0.5, "conditional": 1})
        self.assertEqual(grid[0][3]["phi"], -1)
        self.assertIsNone(grid[0][1])
        self.assertIsNone(correlation_grid([draws[0]], [a, b])[0]["cells"][0][2]["phi"])

    def test_known_matchup_cannot_admit_prices_for_another_roster(self):
        self.store.import_bundle(dict(schema_version=1, markets=[asdict(market(team_id="wrong-team"))]))
        self.assertEqual(self.app.state()["markets"], [])

    def test_latest_early_exit_removes_previous_eligible_revision(self):
        a = log(1, {})
        b = replace(a, available_at=NOW, early_exit_ids=(a.player_id,))
        self.assertEqual(eligible_history([a, b], Scenario(a.player_id, a.team_id), NOW), [])
