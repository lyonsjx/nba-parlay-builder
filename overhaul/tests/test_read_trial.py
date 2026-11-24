from contextlib import closing
from dataclasses import asdict, replace
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from courtside.read_trial import (
    Offer,
    Read,
    Snapshot,
    evaluate,
    first_boards,
    fit,
    replay,
    top_card,
)
from courtside.store import Store
from test_core import log
from test_ingestion import game


def example(player, hit, *, stat="points", raw=0.8, recent=0.8, day="2026-11-02"):
    offer = Offer("game", "team", player, stat, 10.5, 2.0, 2.0)
    return Read(day, offer, 0.5, raw, recent, 8, hit)


class ReadTrialTest(TestCase):
    def test_first_window_uses_only_pregame_available_contracts(self):
        with TemporaryDirectory() as directory:
            db = Store(Path(directory) / "snapshot.db")
            with closing(db.connect()) as c, c:
                for minute, player, line, tip, received in [
                    ("59", "before-noon", 1.5, "23", "03"),
                    ("01", "listed", 5.5, "23", "03"),
                    ("03", "listed", 6.5, "23", "03"),
                    ("04", "whole", 7, "23", "03"),
                    ("05", "tipped", 4.5, "17", "03"),
                    ("06", "received-later", 2.5, "23", "05"),
                    ("20", "next-window", 2.5, "23", "03"),
                ]:
                    hour = "16" if minute == "59" else "17"
                    c.execute(
                        "INSERT INTO archived_fanduel_lines VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            "g",
                            "t",
                            player,
                            "points",
                            f"2026-11-02T{hour}:{minute}:00+00:00",
                            f"2026-11-02T{tip}:10:00+00:00",
                            line,
                            -110,
                            -110,
                            "fixture",
                            f"2026-11-{received}T00:00:00+00:00",
                        ),
                    )
            day = date(2026, 11, 2)
            board = first_boards(Snapshot(db.path), day, day, "2026-11-04T00:00:00Z")[
                str(day)
            ]
            self.assertEqual(board[0].minute, 15)
            self.assertEqual([(q.player, q.line) for q in board[1]], [("listed", 6.5)])

    def test_reconstructed_read_does_not_use_target_box_or_target_absences(self):
        with TemporaryDirectory() as directory:
            db = Store(Path(directory) / "snapshot.db")
            snapshot = "2026-11-04T00:00:00+00:00"
            for i in range(1, 4):
                row = log(i)
                earlier = dict(game(), id=row.game_id, status=3, startsAt=row.played_at)
                db.save_nba_game(earlier, [asdict(row)], [], row.available_at)
            day = date(2026, 11, 2)
            tip = "2026-11-02T23:00:00+00:00"
            target = dict(game(), status=3, startsAt=tip)
            row = log(
                4,
                game_id=target["id"],
                played_at=tip,
                available_at="2026-11-03T00:00:00Z",
                assists=3,
            )
            db.save_nba_game(target, [asdict(row)], [], "2026-11-03T00:00:00Z")
            with closing(db.connect()) as c, c:
                c.execute(
                    "INSERT INTO archived_fanduel_lines VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        target["id"],
                        row.team_id,
                        row.player_id,
                        "assists",
                        "2026-11-02T17:08:00+00:00",
                        tip,
                        4.5,
                        -110,
                        -110,
                        "fixture",
                        snapshot,
                    ),
                )

            def read():
                rows, _ = replay(Snapshot(db.path), day, day, snapshot, 100)
                self.assertEqual(len(rows), 1)
                return rows[0]

            first = read()
            target.update(inactive=["B"], positions={row.team_id: {row.player_id: "C"}})
            db.save_nba_game(
                target,
                [asdict(replace(row, minutes=40, assists=12))],
                [],
                "2026-11-03T03:00:00Z",
            )
            self.assertFalse(first.hit)
            self.assertEqual(replace(first, hit=True, minutes_actual=40), read())
            db.save_nba_game(
                dict(target, status=2), [asdict(row)], [], "2026-11-03T04:00:00Z"
            )
            self.assertIsNone(read().hit)

    def test_holdout_outcomes_cannot_change_weights(self):
        train = [example("a", True, raw=0.2), example("b", False, raw=0.8, recent=0.2)]
        self.assertEqual(fit(train)["points"], ("recent", 1.0))
        test = example("c", False, day="2026-11-03")
        first = evaluate([*train, test], date(2026, 11, 3))
        second = evaluate([*train, replace(test, hit=True)], date(2026, 11, 3))
        self.assertEqual(
            first["fitted_signal_and_weight"], second["fitted_signal_and_weight"]
        )
        self.assertGreater(
            first["methods"]["challenger"]["brier"],
            second["methods"]["challenger"]["brier"],
        )
        self.assertEqual(fit(train)["threes"][1], 0)

    def test_rank_before_grading_and_keep_one_pick_per_player(self):
        rows = [
            example("a", None, raw=0.99),
            example("a", True, stat="assists", raw=0.9),
            example("b", False, raw=0.1),
            example("c", False, raw=0.8),
            example("d", True, raw=0.7),
        ]
        result = top_card(rows, "raw", {})
        self.assertEqual(
            (result["selected"], result["graded"], result["wins"]), (3, 2, 1)
        )
        self.assertEqual(result["net_flat_units"], 0)
        self.assertEqual(top_card(rows, "market", {})["selected"], 0)
