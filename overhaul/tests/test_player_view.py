import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

from courtside.application import Application
from courtside.domain import Scenario
from courtside.player_dashboard import breakdown
from courtside.player_view import court_zones, player_view, totals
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

    def test_unpriced_matchup_lists_both_named_teams_and_rosters(self):
        state = Application(self.store, NOW).state()
        self.assertEqual(state["markets"], [])
        matchup, = state["games"]
        for side in ("away", "home"):
            team = self.upcoming[side]
            tid = matchup[side + "_id"]
            self.assertEqual(tid, team["id"])
            self.assertEqual(state["teams"][tid]["nickname"], team["nickname"])
            roster = {p["id"] for p in state["players"] if p["game_id"] == matchup["id"] and p["team_id"] == tid}
            self.assertEqual(roster, set(self.upcoming["rosters"][tid]))

    def test_combo_board_is_visible_for_research_and_excluded_from_anchor_selection(self):
        combo = market(stat="points_rebounds")
        self.store.save_board(combo.game_id, combo.book, NOW, [asdict(combo)])
        app = Application(self.store, NOW)
        state = app.state()
        self.assertEqual(state["combo_markets"][0]["line"], combo.line)
        self.assertFalse(state["markets"])
        self.assertFalse(app.paper_card()["singles"])
        after = Application(self.store, START).state()
        self.assertEqual(after["saved_pregame_markets"][0]["stat"], combo.stat)

    def test_stat_totals_require_reconciled_official_extras(self):
        row = log(1)
        key = "/".join((row.game_id, row.team_id, row.player_id))
        values = totals(row, {key: [row.points, row.rebounds, row.assists, 1, 0, 42.6]})
        self.assertEqual(values["points_rebounds_assists"], row.points + row.rebounds + row.assists)
        self.assertEqual(values["rebounds_assists"], row.rebounds + row.assists)
        self.assertEqual(values["fantasy"], 42.6)
        self.assertEqual(values["triple_double"], 0)
        self.assertIsNone(totals(row, {})["double_double"])
        self.assertIsNone(totals(row, {key: [999, 0, 0, 1, 1, 55]})["fantasy"])

    def test_season_breakdowns_preserve_ties_and_as_of_cutoff(self):
        data = {"Catch and shoot": {"player": {"T/P": [12, 3]}, "defense": {"A": [9, 3], "B": [6, 2], "C": [4, 2]}}}
        self.store.save_dashboard("2026-27", "Regular Season", {"styles": data}, NOW, NOW)
        self.assertEqual(self.store.dashboard("2026-27", "Regular Season", "2020-01-01T00:00:00Z"), ({}, None))
        snapshot, _ = self.store.dashboard("2026-27", "Regular Season", START)
        row, = breakdown(snapshot["styles"], "T/P", "A", total_points=20)
        self.assertEqual((row["rank"], row["per_game"], row["share"]), (2, 4, 0.6))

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

    def test_points_page_keeps_matchup_and_two_sided_reference_at_scheduled_tip(self):
        m = market(line=13.5, over_odds=2, under_odds=1 + 100 / 128)
        self.store.save_board(m.game_id, m.book, NOW, [asdict(m)])
        self.store.save_board(m.game_id, m.book, START, [asdict(replace(m, line=14.5))])
        before = Application(self.store, NOW).state()
        self.assertEqual(before["saved_pregame_markets"], [])
        self.assertEqual([r["line"] for r in before["markets"]], [13.5])

        for status in (1, 2, 3):
            with self.subTest(status=status):
                stamp = f"2026-11-22T00:0{status}:00Z"
                self.store.save_nba_game(dict(self.upcoming, status=status), [], [], stamp)
                app = Application(self.store, stamp)
                state = app.state()
                p, = [p for p in state["players"] if p["id"] == m.player_id]
                self.assertEqual(p["game_id"], self.upcoming["id"])
                self.assertTrue(p["pregame_closed"])
                self.assertEqual(state["markets"], [])
                self.assertEqual(state["saved_pregame_markets"], [asdict(m)])
                self.assertFalse(app.paper_card()["singles"])
                view = app.research(dict(player_id=p["id"], team_id=p["team_id"], game_id=p["game_id"], view="prop"))
                self.assertEqual(view["opponent"]["abbr"], self.upcoming["home"]["abbreviation"])

    def test_early_game_status_cannot_reveal_quotes_received_after_view_time(self):
        m = market()
        self.store.save_nba_game(dict(self.upcoming, status=2), [], [], "2026-11-21T18:01:00Z")
        self.store.save_board(m.game_id, m.book, "2026-11-21T18:02:00Z", [asdict(m)])
        state = Application(self.store, "2026-11-21T18:01:00Z").state()
        self.assertFalse(state["saved_pregame_markets"])
        self.assertFalse(state["markets"])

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

    def test_scoring_uses_made_points_and_ranks_by_complete_team_games(self):
        games, boxes = {}, {}
        for i, (opponent, twos, threes, locations) in enumerate(
            (
                ("D1", 1, 1, ["restricted_area", "left_corner_three"]),
                ("D1", 0, 0, []),
                ("D2", 1, 0, ["restricted_area"]),
                ("D2", 1, 0, [None]),  # This game's made two has no location.
                ("D3", 1, 0, ["paint"]),
            ),
            1,
        ):
            row = log(i, two_made=twos, three_made=threes)
            g = game()
            g["id"] = row.game_id
            g["away"]["score"] = row.points
            g["home"]["id"] = opponent
            games[row.game_id] = g
            boxes[row.game_id] = [row]
            shots = [
                {
                    "event_id": str(j),
                    "team": row.team_id,
                    "shooter": row.player_id,
                    "made": True,
                    "zone": z,
                    "passer": None,
                }
                for j, z in enumerate(locations)
            ]
            shots.append(
                {
                    "event_id": "miss",
                    "team": row.team_id,
                    "shooter": row.player_id,
                    "made": False,
                    "zone": "mid_range",
                    "passer": None,
                }
            )
            self.store.save_nba_game(g, [asdict(row)], shots, NOW)

        def scoring(opponent, sample):
            return court_zones(
                self.store, games, boxes, Scenario("A", "team-A"), sample, opponent, "2026-27", NOW
            )["points"]

        first = scoring("D1", {"1", "4"})
        self.assertEqual((first["player_games"], first["eligible_player_games"]), (1, 2))
        self.assertEqual(first["player_count"], 5)
        self.assertEqual(first["zones"]["left_corner_three"]["player"], 3 / 5)
        self.assertEqual(first["zones"]["mid_range"]["player"], 0)
        self.assertEqual(first["zones"]["restricted_area"]["per_game"], 1)
        self.assertEqual(first["zones"]["restricted_area"]["rank"], 2)
        self.assertEqual(first["zones"]["backcourt"]["rank"], 1)  # Three-way measured zero.
        second = scoring("D2", {"2"})
        self.assertEqual((second["defense_games"], second["eligible_defense_games"]), (1, 2))
        self.assertEqual(second["zones"]["restricted_area"]["rank"], 3)
        self.assertEqual(second["zones"]["restricted_area"]["per_game"], 2)
        self.assertIsNone(second["zones"]["restricted_area"]["player"])
        missing = scoring(None, set())
        self.assertIsNone(missing["zones"]["restricted_area"]["rank"])
        self.assertIsNone(missing["zones"]["restricted_area"]["per_game"])
