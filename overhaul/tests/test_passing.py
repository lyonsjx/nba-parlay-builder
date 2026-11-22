import tempfile
import unittest
from dataclasses import asdict
from datetime import date
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

from courtside.nba import sync
from courtside.passing import passing_query, passing_rows, sync_passing
from courtside.store import Store
from test_core import log
from test_ingestion import game


def daily(params, rows):
    return {
        "parameters": params,
        "resultSets": [
            {
                "name": "LeagueDashPtStats",
                "headers": ["TEAM_ID", "PLAYER_ID", "GP", "AST", "POTENTIAL_AST", "MIN"],
                "rowSet": rows,
            }
        ],
    }


class PassingTests(unittest.TestCase):
    def test_backfill_reconciles_counts_and_preserves_versions_on_refresh(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "test.sqlite")
            g = dict(
                game(),
                id="0022600001",
                status=3,
                startsAt="2025-11-19T01:00:00Z",
                season="2025-26",
            )
            rows = [asdict(log(1, game_id=g["id"], player_id=p)) for p in ("A", "B", "C", "D")]
            for r in rows:
                r.update(assists=0, played_at=g["startsAt"])
            stamp = "2025-11-19T05:00:00+00:00"
            store.save_nba_game(g, rows, [], stamp)
            tracked = [
                ["team-A", "A", 1, 0, 0, 30],
                ["team-A", "B", 1, 2, 3, 30],
                ["other", "C", 1, 0, 4, 30],
            ]

            def read(url):
                params = dict(parse_qsl(urlsplit(url).query))
                self.assertEqual(params["DateFrom"], "11/18/2025")
                rows = tracked if params["TeamID"] == "0" else [tracked[2]]
                return daily(params, rows)

            report = sync_passing(store, read=read)
            self.assertEqual((report["matched"], report["appearances"]), (2, 4))
            self.assertEqual([r.potential_assists for r in store.load("logs")], [0, None, 4, None])
            self.assertIsNone(store.load("logs", stamp)[0].potential_assists)
            self.assertEqual(sync_passing(store, read=read)["games_updated"], 0)

            before_correction = store.latest_nba_game(g["id"])[3]
            tracked[0][4] = 2
            self.assertEqual(sync_passing(store, read=read)["games_updated"], 1)
            self.assertEqual(store.load("logs", before_correction)[0].potential_assists, 0)
            self.assertEqual(store.load("logs")[0].potential_assists, 2)
            with self.assertRaisesRegex(ValueError, "changed during passing import"):
                store.save_nba_game(g, rows, [], stamp, expected_previous=before_correction)
            self.assertFalse(store.save_nba_game(g, rows, [], "2090-01-01T00:00:00Z"))
            rows[0]["assists"] = 1
            store.save_nba_game(g, rows, [], "2090-01-01T00:00:01Z")
            self.assertIsNone(store.load("logs")[0].potential_assists)

    def test_regular_refresh_retains_box_and_retries_after_passing_outage(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "test.sqlite")
            g = dict(
                game(), id="0022500001", status=3, startsAt="2025-11-19T01:00:00Z", season="2025-26"
            )
            logs = [asdict(log(1, game_id=g["id"], played_at=g["startsAt"], assists=1))]
            snapshot = (g, logs, [], "2025-11-19T05:00:00Z")

            def unavailable(url):
                raise TimeoutError("passing request timed out")

            def passing(url):
                return daily(dict(parse_qsl(urlsplit(url).query)), [["team-A", "A", 1, 1, 3, 30]])

            day = date(2025, 11, 18)
            with (
                patch("courtside.nba.schedule", return_value=[g]),
                patch("courtside.nba.ingest_game", return_value=snapshot),
            ):
                report = sync(store, day, 0, passing_read=unavailable)
                self.assertEqual(report["saved"], 1)
                self.assertTrue(report["passing"]["warnings"])
                self.assertIsNone(store.load("logs")[0].potential_assists)
                self.assertEqual(sync(store, day, 0, passing_read=passing)["passing"]["matched"], 1)
                self.assertTrue(sync(store, day, 0, passing_read=unavailable)["passing"]["warnings"])
                self.assertEqual(store.load("logs")[0].potential_assists, 3)

    def test_reject_wrong_partition_duplicate_and_unusable_daily_values(self):
        params = passing_query(date(2026, 11, 18), "2026-27", "Regular Season")
        row = [10, 11, 1, 1, 2, 30]
        with self.assertRaisesRegex(ValueError, "different passing query"):
            passing_rows(daily({**params, "DateTo": ""}, [row]), params)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            passing_rows(daily(params, [row, row]), params)
        for invalid in ([10, 11, 2, 1, 2], [10, 11, 1, 1, None], [10, 11, 1, 1, -1]):
            self.assertIsNone(passing_rows(daily(params, [[*invalid, 30]]), params)["11"])
