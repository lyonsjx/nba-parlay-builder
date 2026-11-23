import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

from courtside.application import Application
from courtside.defense import current_defense
from courtside.domain import Leg, Scenario
from courtside.model import project
from courtside.store import Store
from courtside.strategy import daily_card
from test_core import NOW, log, market, projection
from test_ingestion import game


class DefenseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "db")
        self.target = game()
        self.target["roster_positions"] = {"team-A": {"A": "G"}}
        self.store.save_nba_game(self.target, [], [], NOW)
        for index, opp in enumerate(("other", "other", "peer", "peer"), start=1):
            row = log(
                index,
                rebounds=12 if opp == "other" else 3,
                assists=2 if opp == "other" else 8,
                rebound_chances=None,
            )
            context = {
                **self.target,
                "id": row.game_id,
                "status": 3,
                "startsAt": row.played_at,
                "home": {"id": opp, "abbreviation": opp.upper(), "score": 0},
                "away": {**self.target["away"], "score": row.points},
                "rosters": {"team-A": {"A": "Player A"}, opp: {}},
            }
            self.store.save_nba_game(context, [asdict(row)], [], row.available_at)

    def test_cohort_cutoff_missing_tracking_and_player_research(self):
        app = Application(self.store, NOW)
        games, _ = app.game_contexts()
        logs, boxes = self.store.log_history(NOW)
        history = current_defense(self.store, games, boxes, NOW)
        signal = history.estimate(self.target, "team-A", "A")
        self.assertGreater(signal["volume"]["rebounds"], 1)
        self.assertLess(signal["volume"]["assists"], 1)
        self.assertEqual(signal["inputs"]["rebounds"]["position"], "guard")
        self.assertNotIn("rebound_chances", signal["inputs"])
        self.assertNotIn("assist_zones", signal["inputs"])
        early = Application(self.store, "2026-10-30T00:00:00Z")
        games, _ = early.game_contexts()
        _, early_boxes = self.store.log_history(early.as_of)
        self.assertEqual(
            current_defense(self.store, games, early_boxes, early.as_of).estimate(
                self.target, "team-A", "A"
            )["inputs"],
            {},
        )
        self.assertFalse(
            history.estimate({**self.target, "season": "2027-28"}, "team-A", "A")[
                "inputs"
            ]
        )
        result = app.research(
            {"player_id": "A", "team_id": "team-A", "game_id": self.target["id"]}
        )
        self.assertEqual(result["projection"]["opponent_defense"], signal)
        adjusted = project(
            logs, Scenario("A", "team-A"), self.target["id"], NOW, defense=signal
        )
        baseline = project(logs, Scenario("A", "team-A"), self.target["id"], NOW)
        self.assertEqual(result["projection"]["mean"], adjusted.evidence["mean"])
        self.assertGreater(
            adjusted.evidence["mean"]["rebounds"], baseline.evidence["mean"]["rebounds"]
        )
        self.assertTrue(
            all(row["points"] >= 3 * row["threes"] for row in adjusted.draws)
        )
        anchor = market(stat="rebounds", line=1.5)
        self.store.import_bundle({"schema_version": 1, "markets": [asdict(anchor)]})
        preview = app.paper_card(save=False, include_scores=True, book=anchor.book)
        self.assertFalse(self.store.paper_forecasts(NOW))
        pick = app.paper_card()["singles"][0]
        self.assertEqual(preview["scores"][anchor.id][pick["side"]]["ev"], pick["expected_return_per_unit"])
        self.assertEqual(preview["singles"][0]["key"], pick["key"])
        self.assertEqual(pick["evidence"]["opponent_defense"], signal)
        self.assertEqual(pick["evidence"]["mean"], adjusted.evidence["mean"])

    def test_unpriced_correlated_partner_is_separate_from_priced_slice(self):
        a, b = market(), market(stat="rebounds", line=6.5)
        card = daily_card(
            [a, b],
            [projection()],
            [],
            as_of=NOW,
            slate_date="2026-11-21",
            research_only=True,
        )
        pick = card["singles"][0]
        partner = pick["research_partner"]
        self.assertEqual(partner["secondary"]["key"], Leg(b, "over").key)
        self.assertAlmostEqual(partner["minimum_decimal_odds"], 1.03 / 0.55)
        self.assertEqual(card["slices"], [])
        old = replace(b, observed_at="2026-11-21T15:00:00Z")
        preview = daily_card(
            [a, old],
            [projection()],
            [],
            as_of=NOW,
            slate_date="2026-11-21",
            research_only=True,
        )
        self.assertFalse(
            preview["singles"][0]["research_partner"]["secondary_price_fresh"]
        )
        self.assertFalse(preview["slices"])
