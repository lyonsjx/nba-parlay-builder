import gzip
import json
import tempfile
import unittest
from argparse import ArgumentTypeError
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from courtside.__main__ import handler_for, tailscale_origin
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

    def test_initial_state_compression_is_negotiated_and_decodes_to_the_same_workspace(self):
        self.store.import_bundle(demo_bundle(NOW))
        store = self.store
        handler = handler_for(store)
        handler.application = lambda _handler: Application(store, NOW)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                expected = None
                for encoding, compressed in [
                    ("identity", False), ("gzip, deflate, br", True),
                    ("gzip;q=0, *;q=1", False), ("br, gzip;q=0.5", True),
                ]:
                    with self.subTest(encoding=encoding):
                        conn = HTTPConnection(*server.server_address, timeout=3)
                        try:
                            conn.request("GET", "/api/state", headers={"Accept-Encoding": encoding})
                            response = conn.getresponse()
                            self.assertEqual(response.status, 200)
                            self.assertEqual(response.getheader("Vary"), "Accept-Encoding")
                            self.assertEqual(response.getheader("Content-Encoding"), "gzip" if compressed else None)
                            body = response.read()
                            self.assertEqual(len(body), int(response.getheader("Content-Length")))
                        finally:
                            conn.close()
                        value = json.loads(gzip.decompress(body) if compressed else body)
                        if expected is None:
                            expected = value
                        else:
                            self.assertEqual(value, expected)
            finally:
                server.shutdown()

    def test_browser_can_submit_through_only_the_configured_tailnet_origin(self):
        origin = tailscale_origin("https://preview.example.ts.net:9443/")
        self.assertEqual(tailscale_origin("https://preview.example.ts.net:443"), "https://preview.example.ts.net")
        for bad in ("http://preview.example.ts.net", "https://preview.example.ts.net.evil.test",
                    "https://user@preview.example.ts.net", "https://preview.example.ts.net/research"):
            with self.subTest(bad=bad), self.assertRaises(ArgumentTypeError):
                tailscale_origin(bad)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler_for(self.store, served_origin=origin)) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                for request_origin, expected in (
                    (origin, 200), ("https://other.example.ts.net:9443", 403),
                    ("https://preview.example.ts.net", 403),
                ):
                    conn = HTTPConnection(*server.server_address, timeout=3)
                    try:
                        conn.request("POST", "/api/paper-card", "{}", {
                            "Content-Type": "application/json", "Origin": request_origin,
                        })
                        self.assertEqual(conn.getresponse().status, expected)
                    finally:
                        conn.close()
            finally:
                server.shutdown()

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
