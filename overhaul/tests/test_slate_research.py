import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from courtside.application import Application
from courtside.line_archive import import_published_boards, valid_offer
from courtside.screener import slate_history
from courtside.store import Store
from test_core import NOW
from test_ingestion import game


class SlateResearchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.store = Store(self.folder / "test.db")
        self.revision = "a" * 40
        self.game = dict(game(), status=3, startsAt="2026-11-16T22:00:00Z")
        self.store.save_nba_game(self.game, [], [], NOW)
        self.board = dict(player="Player Alpha", source="fanduel", market="points", line=10.5,
                          over_price=-108, under_price=-120, event_away="TOR", event_home="BOS")

    def publish(self, rows, stamp="2026-11-16T21:00:00Z"):
        (self.folder / "manifest.json").write_text(json.dumps([
            dict(day="2026-11-16", revision=self.revision, published=stamp)]))
        (self.folder / f"20261116-{self.revision}.json").write_text(json.dumps(rows))
        return import_published_boards(self.store, self.folder, NOW)

    def test_public_archive_is_research_only_and_as_of_ingestion(self):
        result = self.publish([self.board, dict(self.board, source="other"), dict(self.board, player="Unknown")])
        self.assertEqual(result, {"inserted": 1, "unmatched_player": 1})
        self.assertEqual(self.publish([self.board]), {"already_saved": 1})
        key = (self.game["id"], "team-A", "A", "points", "fanduel")
        self.assertEqual(self.store.player_research_lines([self.game], NOW)[key]["line"], 10.5)
        self.assertFalse(self.store.player_research_lines([self.game], "2026-11-17T12:00:00Z"))
        self.assertFalse(self.store.historical_lines([self.game], as_of=NOW))
        self.assertFalse(Application(self.store, NOW).current_markets())
        with self.assertRaises(ValueError):
            self.publish([dict(self.board, line=11.5)])
        with closing(self.store.connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM archived_fanduel_lines").fetchone()[0], 1)

    def test_reject_late_one_sided_and_reversed_matchups(self):
        self.assertEqual(self.publish([self.board], self.game["startsAt"]), {"outside_pregame": 1})
        self.assertEqual(self.publish([dict(self.board, under_price=None), dict(self.board, event_home="TOR")]),
                         {"no_two_sided_fanduel_market": 1, "unmatched_event": 1})
        self.assertFalse(valid_offer([True, 100, -110]))
        self.assertFalse(valid_offer([4.2, 100, -110]))

    def test_screener_with_no_pending_games_or_model_does_not_save_forecasts(self):
        app = Application(self.store, NOW)
        self.assertFalse(slate_history(app)["history"])
        self.assertFalse(app.paper_card(save=False, include_scores=True)["scores"])
        self.assertFalse(self.store.paper_forecasts(NOW))
