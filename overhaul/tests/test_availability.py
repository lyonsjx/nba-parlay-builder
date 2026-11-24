import tempfile
import unittest
from copy import deepcopy
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from test_core import NOW, START, log, market
from test_ingestion import game

from courtside.application import Application
from courtside.availability import (
    RotationHistory,
    capture_lineups,
    refresh_availability,
    team_lineup,
)
from courtside.decision import ticket_read
from courtside.domain import utc
from courtside.store import Store
from courtside.ticket_watch import TicketWatch


class AvailabilityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "obs.db")
        self.g = game()
        self.tid = "team-A"
        self.g["rosters"][self.tid].update({k: "Player " + k for k in "CDEFG"})
        self.store.save_nba_game(self.g, [], [], NOW)
        self.now = utc(NOW)
        self.team = {
            "teamId": self.tid,
            "players": [
                {
                    "personId": k,
                    "teamId": self.tid,
                    "lineupStatus": "Confirmed",
                    "rosterStatus": "Inactive" if k == "G" else "Active",
                    "position": pos,
                    "timestamp": "2026-11-21T12:00:00",
                }
                for k, pos in zip("ABCDEFG", ["PG", "SG", "C", "PF", "SF", "", ""])
            ],
        }
        self.feed = {
            "games": [{"gameId": self.g["id"], "gameStatus": 1, "awayTeam": self.team}]
        }

    def capture(self, t=0, feed=None, delay=0):
        stamps = iter(self.now + timedelta(minutes=m) for m in (t, t + delay))
        return capture_lineups(
            self.store,
            self.now.date(),
            [self.g],
            read=lambda url: self.feed if feed is None else feed,
            clock=lambda: next(stamps),
        )

    def context(self, t=0):
        app = Application(self.store, (self.now + timedelta(minutes=t)).isoformat())
        return app.game_contexts()[0][0]

    def test_partial_projected_confirmed_and_absent_are_distinct(self):
        roster = self.g["rosters"][self.tid]
        self.capture()
        g = self.context()
        self.assertEqual(g["pregame"]["A"]["role"], "starter")
        self.assertEqual(g["pregame"]["F"]["role"], "bench")
        self.assertEqual(g["inactive"], ["G"])
        self.team["players"][0]["lineupStatus"] = "Expected"
        roles = team_lineup(self.team, self.tid, roster)
        self.assertEqual(
            (roles["F"]["certainty"], roles["F"]["roster_certainty"]),
            ("projected", "confirmed"),
        )
        self.team["players"][1]["position"] = ""
        self.assertFalse(
            any(p["role"] for p in team_lineup(self.team, self.tid, roster).values())
        )
        self.team["players"].append(self.team["players"][0])
        with self.assertRaises(ValueError):
            team_lineup(self.team, self.tid, roster)

    def test_asof_delayed_capture_withdrawal_cache_regression_and_tip(self):
        self.capture(delay=1)
        self.assertIsNone(self.context()["pregame"]["A"]["role"])
        self.capture(t=5)
        for p in self.team["players"]:
            p["timestamp"] = "2026-11-21T11:00:00"
        self.capture(t=8)
        self.assertEqual(
            self.context(9)["pregame"]["A"]["lineup_checked"],
            (self.now + timedelta(minutes=5)).isoformat(),
        )
        self.capture(t=9, feed={"games": []})
        self.assertIsNone(self.context(10)["pregame"]["A"]["role"])
        self.assertEqual(self.context(7)["pregame"]["F"]["role"], "bench")
        self.assertEqual(self.capture(t=359, delay=1)["teams"], 0)
        self.assertEqual(self.context(360)["pregame"], {})

    def test_stale_role_and_stale_adverse_status_then_recovery(self):
        self.capture()
        at = self.context(21)
        self.assertIsNone(at["pregame"]["A"]["role"])
        self.assertEqual(at["availability"]["G"], "Availability unverified")
        report = {"url": "fixture", "players": {self.g["id"]: {"A": "Out"}}}
        self.store.save_report(NOW, NOW, report)
        conflict = self.context()
        self.assertEqual(conflict["availability"]["A"], "Conflicting reports")
        self.assertNotIn("A", conflict["inactive"])
        self.assertIn("A", self.context(21)["inactive"])
        self.assertEqual(
            self.context(125)["availability"]["A"], "Availability unverified"
        )
        self.capture(t=128)
        recovered = self.context(129)["pregame"]["A"]
        self.assertEqual(
            (
                recovered["status"],
                recovered["injury_status"],
                recovered["injury_fresh"],
            ),
            ("Available", "Out", False),
        )

    def test_role_history_requires_verified_five_and_prior_final(self):
        g = self.context()
        contexts, boxes = [], {}
        for i, role in enumerate(
            ("starter", "bench", "incomplete", "inactive", "future"), 1
        ):
            prior = deepcopy(g)
            dt = self.now + timedelta(days=i - 5 if i < 5 else 1)
            prior.update(id=str(i), startsAt=dt.isoformat(), status=3)
            five = "ABCDE" if role == "starter" else "BCDEF"
            prior["positions"] = {self.tid: {k: "G" for k in five}}
            if role == "incomplete":
                prior["positions"][self.tid].pop("F")
            prior["inactive"] = ["A"] if role == "inactive" else []
            boxes[str(i)] = [
                log(i, player_id=k, team_id=self.tid, minutes=10 * i)
                for k in "ABCDEF"
                if k not in prior["inactive"]
            ]
            contexts.append(prior)
        ev = RotationHistory(contexts, boxes, NOW).read(g, self.tid, "A")
        self.assertEqual(
            ev["minutes_by_role"],
            {"starter": {"games": 1, "mean": 10}, "bench": {"games": 1, "mean": 20}},
        )
        self.assertEqual(
            (ev["prior_inactive_games"], ev["last_known_role"]), (1, "bench")
        )

    def test_card_ticket_and_research_use_same_asof_role(self):
        self.capture()
        history = [asdict(log(i)) for i in range(1, 7)]
        m = market(line=0.5)
        self.store.import_bundle(
            {"schema_version": 1, "logs": history, "markets": [asdict(m)]}
        )
        app = Application(self.store, NOW)
        leg = {
            "game_id": m.game_id,
            "team_id": m.team_id,
            "player_id": m.player_id,
            "stat": m.stat,
            "line": m.line,
            "side": "over",
            "starts_at": START,
        }
        ticket = ticket_read(self.store, [leg], m.book, 2, self.now, self.now)
        rotation = ticket["legs"][0]["rotation"]
        self.assertEqual(rotation["role"], "starter")
        self.assertEqual(app.research(dict(leg, view="prop"))["rotation"], rotation)
        card = app.paper_card()
        self.assertEqual(card["singles"][0]["evidence"]["rotation"], rotation)
        t = self.now + timedelta(minutes=3)
        self.store.save_report(
            t.isoformat(),
            t.isoformat(),
            {"url": "fixture", "players": {m.game_id: {"A": "Questionable"}}},
        )
        self.assertFalse(Application(self.store, t.isoformat()).paper_card()["singles"])
        self.assertEqual(
            ticket_read(self.store, [leg], m.book, 2, t, t)["legs"][0]["source"],
            "unavailable",
        )
        self.assertEqual(
            ticket_read(self.store, [leg], m.book, 2, self.now, utc(START))["legs"][0][
                "rotation"
            ],
            rotation,
        )

    def test_monitor_uses_full_slate_and_survives_one_source_outage(self):
        with (
            patch("courtside.availability.capture_lineups", side_effect=OSError),
            patch(
                "courtside.availability.sync_report",
                return_value={"matched_players": 4},
            ),
            patch("courtside.availability.schedule", return_value=[self.g]) as schedule,
        ):
            watcher = TicketWatch(
                self.store, lambda: self.fail("Unexpected odds capture")
            )
            watcher.availability_pass(self.now)
            watcher.availability_pass(self.now + timedelta(minutes=5))
            result = watcher.status()["availability"]
            self.assertEqual(
                (result["upcoming"], result["injuries"]["matched_players"]), (1, 4)
            )
            self.assertTrue(result["warnings"])
            schedule.assert_called_once()
            self.assertEqual(
                refresh_availability(self.store, utc(START))["upcoming"], 0
            )
