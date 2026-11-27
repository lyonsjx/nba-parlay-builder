import io
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from test_core import NOW, POLICY, START, log, market, projection, quote

from courtside.application import Application
from courtside.domain import Leg, Scenario, utc
from courtside.entry import record
from courtside.injuries import parse_report
from courtside.matchup_trial import empty_bins, zone_deltas
from courtside.nba import game_shots, load_tracking, members, season_roster
from courtside.odds import parse_board, sync_odds
from courtside.paper import evidence
from courtside.pricing import correlation_grid
from courtside.profile import profile
from courtside.scenarios import eligible_history
from courtside.store import Store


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
        self.assertEqual(self.store.status()["counts"]["markets"], 1)

    def test_board_received_at_tip_is_excluded_from_pregame_capture(self):
        event = {
            "id": "one", "sport_key": "basketball_nba", "commence_time": START,
            "home_team": "Boston Celtics", "away_team": "Toronto Raptors", "bookmakers": [],
        }
        with patch("courtside.odds.datetime") as clock:
            clock.now.side_effect = [datetime.fromisoformat(t) for t in (NOW, NOW, START)]
            report = sync_odds(self.store, datetime.fromisoformat(NOW).date(), "book",
                               lambda path, params: [event] if path == "events" else event)
        self.assertEqual(report["started_games"], ["game-A"])
        self.assertEqual(report["games"], 0)

    def test_capture_command_freezes_a_qualifying_single_at_original_board_price(self):
        from courtside.__main__ import main

        self.store.import_bundle({"schema_version": 1, "logs": [asdict(log(i)) for i in (1, 2, 3)]})
        event = {
            "id": "one", "sport_key": "basketball_nba", "commence_time": START,
            "home_team": "Boston Celtics", "away_team": "Toronto Raptors",
        }
        group = {
            "key": "player_points", "last_update": NOW,
            "outcomes": [{"name": side, "description": "Player Alpha", "point": 0.5, "price": 1.91}
                         for side in ("Over", "Under")],
        }
        board = {**event, "bookmakers": [{"key": "book", "markets": [group]}]}

        def capture(store, day, book):
            return sync_odds(store, day, book, lambda path, _: [event] if path == "events" else board)

        with (
            patch("sys.argv", ["courtside", "--db", str(self.store.path), "--capture-prices",
                               "--odds-book", "book"]),
            patch("courtside.odds.sync_odds", capture),
            patch("courtside.odds.datetime") as odds_clock,
            patch("courtside.__main__.datetime") as cli_clock,
            redirect_stdout(io.StringIO()),
        ):
            odds_clock.now.return_value = cli_clock.now.return_value = datetime.fromisoformat(NOW)
            main()
        [card] = self.store.paper_forecasts(NOW)
        [pick] = card["singles"]
        self.assertEqual((pick["market"]["line"], pick["decimal_odds"]), (0.5, 1.91))
        self.assertEqual(card["slices"], [])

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

    def test_tracking_keeps_rebound_chances_without_touches(self):
        source = {
            "gameId": self.g["id"],
            "gameStatus": 3,
            "awayTeam": {
                "teamId": "team-A",
                "players": [
                    {"personId": "A", "statistics": {"minutes": "12:00", "reboundChancesTotal": 0}},
                    {"personId": "B", "statistics": {"minutes": "08:00", "touches": 1}},
                ],
            },
            "homeTeam": {"teamId": "other", "players": []},
        }
        rows = load_tracking(self.g, "/box", lambda _: {"game": source})
        self.assertEqual(rows["team-A", "A"], {"touches": None, "rebound_chances": 0})
        self.assertIsNone(rows["team-A", "B"]["rebound_chances"])

    def test_guard_roster_uses_same_team_and_season(self):
        team = {"id": "1", "slug": "test"}
        row = {"PLAYER_ID": 20, "PLAYER": "Bench Guard", "POSITION": "G-F", "TeamID": 1, "SEASON": 2026}
        data = {
            "team": {
                "id": 1,
                "roster": [
                    row,
                    {**row, "PLAYER_ID": 21, "TeamID": 2},
                    {**row, "PLAYER_ID": 22, "SEASON": 2025},
                ],
            }
        }
        roster = season_roster(team, "2026-27", lambda path: data)
        self.assertEqual([(p["id"], p["position"]) for p in roster], [("20", "G-F")])
        with self.assertRaisesRegex(ValueError, "team mismatch"):
            season_roster({**team, "id": "8"}, "2026-27", lambda path: data)

    def test_first_game_guard_pullup_mix_uses_opportunities_and_matching_peers(self):
        earlier = dict(
            self.g,
            id="earlier",
            status=3,
            startsAt="2026-11-19T23:00:00Z",
            positions={"team-A": {"A": "G", "B": "F"}, "other": {"C": "G"}},
            roster_positions={"team-A": {"B": "G-F"}},
        )
        actions = [
            {
                "actionNumber": i,
                "isFieldGoal": 1,
                "shotValue": 2,
                "shotResult": result,
                "subType": style,
                "teamId": tid,
                "personId": pid,
                "xLegacy": x,
                "yLegacy": y,
            }
            for i, (tid, pid, style, result, x, y) in enumerate(
                [
                    ("team-A", "A", "Pullup Jump Shot", "Made", 120, 100),
                    ("team-A", "A", "Running Pull-Up Jump Shot", "Missed", 120, 100),
                    ("team-A", "A", "Jump Shot", "Made", 120, 100),
                    ("team-A", "A", "Layup", "Made", 5, 8),
                    ("team-A", "A", None, "Made", 120, 100),
                    ("team-A", "A", "Pullup Jump Shot", "Made", None, None),
                    ("team-A", "B", "Driving Layup Shot", "Missed", 5, 8),
                    ("other", "C", "Jump Shot", "Missed", 120, 100),
                ]
            )
        ]
        shots = game_shots(
            {"gameId": "earlier", "actions": actions}, earlier, {"team-A": {}, "other": {}}
        )
        earlier["rosters"] = {
            **earlier["rosters"],
            "team-A": {**earlier["rosters"]["team-A"], "unknown": "Unlisted Position"},
        }
        unknown = dict(shots[0], shooter="unknown", event_id="u")
        self.store.save_nba_game(earlier, [], [*shots, unknown], NOW)
        # A position at the other end of the court and a generic jump shot cannot identify a pull-up.
        args = {
            "game_id": "game-A",
            "player_id": "A",
            "team_id": "team-A",
            "shot_type": "pbp_pull_up",
            "shooters": "guards",
        }
        result = self.app.research(args)
        self.assertIsNone(result["projection"])
        m = result["matchup"]
        mid = next(z for z in m["zones"] if z["zone"] == "mid_range")
        self.assertEqual((mid["player"]["share"], mid["player"]["fg_pct"]), (2 / 4, 1 / 2))
        self.assertEqual(mid["player"]["games_above_reference"], 1)
        self.assertEqual(mid["player"]["reference"]["share"], 0)
        self.assertEqual((m["player_games"], m["opponent_games"]), (1, 1))
        self.assertEqual(mid["defense"]["share"], 2 / 5)
        self.assertEqual(mid["all_types_allowed"]["share"], 4 / 6)
        self.assertEqual(m["unknown_position_attempts"]["defense"], 1)
        self.assertEqual(
            m["samples"]["defense"], {"attempts": 7, "measured": 6, "located": 5, "games": 1}
        )
        self.assertEqual(m["unlocated"], 1)
        empty = self.app.research(dict(args, absent_teammates=["B"]))["matchup"]
        self.assertEqual(empty["samples"]["player"]["located"], 0)
        self.assertEqual(empty["samples"]["defense"], m["samples"]["defense"])
        hist = self.app.research(dict(args, game_id="history:team-A"))["matchup"]
        self.assertIsNone(hist["opponent"])
        self.assertEqual(hist["samples"]["player"], m["samples"]["player"])

    def test_legacy_games_and_later_revision_do_not_create_observed_style_zeros(self):
        g = dict(self.g, id="past", status=3, startsAt="2026-11-19T23:00:00Z")
        row = {
            "team": "team-A",
            "shooter": "A",
            "event_id": "1",
            "made": True,
            "zone": "mid_range",
            "passer": None,
        }
        self.store.save_nba_game(g, [], [row], NOW)
        later = "2026-11-21T18:05:00Z"
        self.store.save_nba_game(g, [], [dict(row, subtype="Jump Shot")], later)
        for bad in [
            dict(g, id="other-season", season="2025-26"),
            dict(g, id="future-final", startsAt=START),
        ]:
            self.store.save_nba_game(bad, [], [dict(row, subtype="Pullup Jump Shot")], NOW)
        args = {"game_id": "game-A", "player_id": "A", "team_id": "team-A"}

        def mid(app, **options):
            view = app.research(dict(args, **options))["matchup"]
            return next(z["player"] for z in view["zones"] if z["zone"] == "mid_range")

        self.assertEqual(mid(self.app)["share"], 1)
        self.assertIsNone(mid(self.app, shot_type="pbp_pull_up")["share"])
        self.assertIsNone(mid(self.app, shot_type="all")["reference"]["share"])
        self.assertEqual(mid(Application(self.store, later), shot_type="pbp_pull_up")["share"], 0)
        self.assertIsNone(mid(Application(self.store, later), shot_type="catch_and_shoot")["share"])

    def test_three_appearance_paper_card_keeps_live_gate_and_price_freshness(self):
        m = market(line=0.5)
        self.store.import_bundle(
            {"schema_version": 1, "markets": [asdict(m)], "logs": [asdict(log(i)) for i in (1, 2)]}
        )
        self.assertEqual(self.app.paper_card()["singles"], [])
        self.store.import_bundle({"schema_version": 1, "logs": [asdict(log(3))]})
        early = self.app.paper_card()["singles"][0]
        self.assertEqual(early["evidence"]["games"], 3)
        self.assertLess(early["evidence"]["effective_games"], 20)
        self.assertFalse(self.app.state()["card"]["singles"])
        approved_small = replace(projection(), evidence=early["evidence"])
        self.assertEqual(
            Application(self.store, NOW, [approved_small], POLICY).state()["card"]["exclusions"][0][
                "reason"
            ],
            "insufficient_independent_history",
        )
        later = Application(self.store, "2026-11-21T18:17:00Z")
        self.assertFalse(later.paper_card()["singles"])
        expired = later.paper_card(save=False, include_scores=True)
        self.assertFalse(expired["scores"])
        self.assertFalse(expired["singles"])
        self.assertFalse(expired["slices"])
        saved = expired["saved_price_scores"][m.id]
        self.assertEqual(saved["observed_at"], m.observed_at)
        self.assertEqual(saved["over"]["p"] + saved["under"]["p"], 1)
        self.assertAlmostEqual(saved["over"]["ev"], saved["over"]["p"] * m.over_odds - 1)
        fresh = market(stat="assists", line=0.5, observed_at=later.as_of)
        self.store.import_bundle({"schema_version": 1, "markets": [asdict(fresh)]})
        mixed = later.paper_card(save=False, include_scores=True)
        self.assertEqual(set(mixed["scores"]), {fresh.id})
        self.assertEqual(mixed["saved_price_scores"], {m.id: saved})
        self.assertEqual(mixed["singles"], later.paper_card(save=False)["singles"])

    def test_new_wire_board_requalifies_an_unchanged_line_on_the_research_shortlist(self):
        from courtside.bookfeeds import SOURCE

        offer = market(book="fanduel", source=SOURCE, line=0.5)
        self.store.import_bundle({"schema_version": 1, "logs": [asdict(log(i)) for i in (1, 2, 3)]})
        def board(stamp, version):
            self.store.save_boards("fanduel", stamp, {"game-A": [asdict(offer)]}, started=stamp,
                                   wire_version=(version, utc(offer.observed_at)))
        board(NOW, 1)
        when = "2026-11-21T18:20:00Z"
        app = Application(self.store, when)
        self.assertFalse(app.paper_card(save=False)["singles"])
        board(when, 2)
        card = app.paper_card(save=False, include_scores=True)
        self.assertIn(offer.id, card["scores"])
        self.assertEqual(card["singles"][0]["market"]["observed_at"], offer.observed_at)
        self.assertEqual(utc(card["singles"][0]["market"]["confirmed_at"]), utc(when))
        self.assertFalse(Application(self.store, "2026-11-21T18:36:00Z").paper_card(save=False)["singles"])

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
