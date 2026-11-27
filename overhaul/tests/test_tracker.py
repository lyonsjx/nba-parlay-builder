import json
import tempfile
import unittest
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

from courtside.application import Application
from courtside.paper import opportunities, record_opportunity
from courtside.bookfeeds import SOURCE
from courtside.domain import Leg, utc
from courtside.store import Store
from courtside.ticket_watch import TicketWatch
from courtside.tracker import receipt_result, record, report, update
from test_core import NOW, START, log, market, quote
from test_ingestion import game

CLOSE = "2026-11-21T23:58:00Z"
LATER = "2026-11-21T23:59:30Z"
FINAL = "2026-11-22T04:00:00Z"


class TrackerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / "test.db")
        self.store.save_nba_game(game(), [], [], NOW)
        self.prop = market(book="fanduel", source=SOURCE, observed_at=CLOSE)
        self.leg = dict(
            game_id="game-A",
            team_id="team-A",
            player_id="A",
            stat="points",
            side="over",
            line=20.5,
        )
        self.ticket = dict(
            id=str(uuid4()),
            placed=NOW,
            book="fanduel",
            american=110,
            stake=1,
            legs=[self.leg],
        )

    def capture(self, stamp=CLOSE, rows=None):
        self.store.save_board(
            "game-A", "fanduel", stamp, [asdict(self.prop)] if rows is None else rows
        )

    def test_scoped_opportunity_freezes_first_price_and_retains_pretip_updates_once(self):
        first = market(book="bet365 ontario", source="Observed by user",
                       observed_at=NOW, over_odds=2.5)
        history = [log(i) for i in (1, 2, 3)]
        self.store.import_bundle({
            "schema_version": 1, "logs": [asdict(row) for row in history],
            "markets": [asdict(first)],
        })
        app = Application(self.store, NOW)
        scope = {"book": "bet365 ontario", "games": ["game-A"]}
        self.assertIsNone(app.paper_card(scope=dict(scope, start="21:00"))["opportunity"])
        card = app.paper_card(scope=scope, include_scores=True)
        self.assertEqual(card["opportunity"]["side"], "over")
        self.assertEqual(card["opportunity"]["minutes_range"], [30, 30])
        record_opportunity(self.store, card, [first])
        change = asdict(market(book=first.book, source=first.source, observed_at=CLOSE))
        for _ in range(2):
            self.store.import_bundle({"schema_version": 1, "markets": [change]})
        at_close = report(self.store, FINAL)["opportunity_results"]
        self.assertEqual(at_close["fair_covered"], 1)
        self.assertEqual(at_close["raw_covered"], 1)
        self.assertAlmostEqual(at_close["avg_raw_clv"], 0.25)
        moved = dict(change, line=21.5, observed_at=LATER)
        self.store.import_bundle({"schema_version": 1, "markets": [moved]})
        self.assertEqual(len(opportunities(self.store, NOW)[0]["quote_updates"]), 0)
        entries = opportunities(self.store, FINAL)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["pick"]["decimal_odds"], 2.5)
        self.assertEqual(len(entries[0]["quote_updates"]), 1)
        self.final()
        result = report(self.store, FINAL)
        summary = result["opportunity_results"]
        self.assertEqual(summary["outcomes"], {"won": 1})
        self.assertEqual(summary["roi"], 1.5)
        self.assertEqual(summary["raw_covered"], 0)  # Latest close changed the line.
        self.assertEqual(result["paper"][0]["legs"][0]["close"]["movement"], 1)

    def test_exposure_groups_exact_pending_contracts_across_books(self):
        record(self.store, self.ticket, NOW)
        record(self.store, dict(self.ticket, id=str(uuid4()), book="bet365", stake=2), NOW)
        record(self.store, dict(self.ticket, id=str(uuid4()), stake=4,
                                legs=[dict(self.leg, line=21.5)]), NOW)
        out = report(self.store, NOW)["open_exposure"]
        self.assertEqual([(row["line"], row["tickets"], row["cash_stake"]) for row in out],
                         [(20.5, 2, 3), (21.5, 1, 4)])
        self.final()
        self.assertEqual(report(self.store, FINAL)["open_exposure"], [])

    def test_balance_snapshot_is_per_book_as_reported_and_independent_of_results(self):
        with closing(self.store.connect()) as db, db:
            db.executemany("INSERT INTO book_balance_snapshots VALUES (?,?,?,?,?,?)", [
                ("alpha", utc(CLOSE).isoformat(), 1200, 2300, 700, 300),
                ("bravo", utc(CLOSE).isoformat(), 800, 1900, 0, 0),
                ("alpha", utc(FINAL).isoformat(), 1200, 2700, 0, 0),
            ])
        self.assertEqual(report(self.store, NOW)["balance_snapshots"], [])
        before = report(self.store, LATER)
        a, b = before["balance_snapshots"]
        self.assertEqual((a["available_cents"], a["pending_cash_cents"], a["pending_bonus_cents"]), (2300, 700, 300))
        after = report(self.store, FINAL)
        self.assertEqual(after["balance_snapshots"][0]["available_cents"], 2700)
        self.assertEqual(after["balance_snapshots"][1], b)
        self.assertEqual(after["summary"]["net"], 0)
        self.assertEqual(after["summary"]["open_stake"], 0)

    def final(self):
        row = log(1, game_id="game-A", played_at=START, available_at=FINAL)
        self.store.save_nba_game(dict(game(), status=3), [asdict(row)], [], FINAL)

    def test_same_contract_and_units_graded_independently(self):
        record(self.store, self.ticket, NOW)
        record(self.store, self.ticket, NOW)
        with self.assertRaises(ValueError):
            record(self.store, dict(self.ticket, stake=2), NOW)
        self.capture()
        self.assertIsNone(report(self.store, LATER)["tickets"][0]["clv"])
        self.final()
        out = report(self.store, FINAL)
        t = out["tickets"][0]
        fair = (1 / 2) / (1 / 2 + 1 / 1.8)
        self.assertAlmostEqual(t["clv"], 2.1 * fair - 1)
        self.assertAlmostEqual(t["raw_clv"], 0.05)
        self.assertEqual(t["legs"][0]["actual"], 22)
        self.assertEqual((t["status"], t["returned"]), ("won", 2.1))
        self.assertAlmostEqual(out["summary"]["roi"], 1.1)
        self.assertEqual(out["summary"]["covered"], 1)
        self.assertFalse(out["paper"])

    def test_ticket_freezes_exact_combo_and_pair_reads_without_notes(self):
        history = [log(i) for i in (1, 2, 3)]
        history.append(log(4, available_at=FINAL, minutes=1, assists=40))
        self.store.import_bundle({"schema_version": 1, "logs": [asdict(row) for row in history]})
        legs = [dict(self.leg, stat="points_rebounds", line=30.5, tag="matchup"),
                dict(self.leg, stat="threes", line=1.5, side="under")]
        ticket = dict(self.ticket, legs=legs)
        record(self.store, ticket, NOW)
        t = report(self.store, NOW)["tickets"][0]
        first, second = t["decision"]["legs"]
        self.assertEqual((first["source"], first["games"], first["minutes"]), ("model", 3, 30))
        self.assertGreater(first["mean"], second["mean"])
        self.assertEqual(t["legs"][0]["tag"], "matchup")
        self.assertNotIn("tag", t["legs"][1])
        self.assertAlmostEqual(t["decision"]["pair"]["independent"], first["win"] * second["win"])
        self.assertAlmostEqual(t["decision"]["pair"]["break_even"], 1 / 2.1)
        record(self.store, ticket, FINAL)
        self.assertEqual(t["decision"], report(self.store, FINAL)["tickets"][0]["decision"])
        with self.assertRaises(ValueError):
            record(self.store, dict(ticket, legs=[dict(legs[0], tag="price"), legs[1]]), FINAL)

    def test_late_log_uses_only_matching_forecast_known_at_placement(self):
        market_at_bet = asdict(market(book="fanduel"))
        paper = dict(as_of=NOW, model_version="fixture", slices=[], singles=[dict(
            market=market_at_bet, side="over", decimal_odds=2, win_probability=.55, push_probability=0,
        )])
        self.store.record_forecast("paper:before", NOW, paper)
        self.store.record_forecast("paper:later", CLOSE, dict(paper, as_of=CLOSE))
        self.final()
        for book, side, line, expected in [
            ("fanduel","over",20.5,"saved_paper"), ("bet365","over",20.5,"unavailable"),
            ("fanduel","under",20.5,"unavailable"), ("fanduel","over",21.5,"unavailable"),
        ]:
            ticket = dict(self.ticket, id=str(uuid4()), book=book, legs=[dict(self.leg, side=side, line=line)])
            record(self.store, ticket, FINAL)
            t = next(t for t in report(self.store, FINAL)["tickets"] if t["id"] == ticket["id"])
            read = t["decision"]["legs"][0]
            self.assertEqual(read["source"], expected)
            if expected == "saved_paper":
                self.assertEqual(read["as_of"], NOW)
                self.assertAlmostEqual(read["expected_net_per_unit"], .55 * 2.1 - 1)

    def test_optional_evidence_gap_keeps_ticket_and_personal_tag(self):
        ticket = dict(self.ticket, legs=[dict(self.leg, tag="personal")])
        with patch("courtside.tracker.ticket_read", side_effect=ValueError("incomplete archived data")):
            with self.assertLogs("courtside.tracker", level="WARNING"):
                record(self.store, ticket, NOW)
        t = report(self.store, NOW)["tickets"][0]
        self.assertEqual(t["decision"]["legs"][0]["source"], "unavailable")
        self.assertEqual(t["legs"][0]["tag"], "personal")

    def test_moved_line_signs_wrong_side_and_last_withdrawal(self):
        a = dict(self.ticket, legs=[dict(self.leg, line=19.5)])
        record(self.store, a, NOW)
        record(
            self.store,
            dict(a, id=str(uuid4()), legs=[dict(self.leg, side="under", line=21.5)]),
            NOW,
        )
        self.capture()
        for t in report(self.store, FINAL)["tickets"]:
            self.assertEqual(t["legs"][0]["close"]["movement"], 1)
            self.assertIsNone(t["clv"])
        self.capture(LATER, [])
        self.capture(START)
        self.assertTrue(
            all(not t["legs"][0]["close"] for t in report(self.store, FINAL)["tickets"])
        )

    def test_stale_other_book_and_pretip_manual_close_rejected(self):
        record(self.store, self.ticket, NOW)
        late = asdict(self.prop)
        late["observed_at"] = NOW
        self.capture(rows=[late])
        self.store.save_board(
            "game-A", "bet365", LATER, [dict(asdict(self.prop), book="bet365")]
        )
        t = report(self.store, FINAL)["tickets"][0]
        self.assertIsNone(t["clv"])
        change = dict(
            id=t["id"], version=0, kind="close", line=20.5, over=-110, under=-110
        )
        with self.assertRaises(ValueError):
            update(self.store, change, LATER)
        update(self.store, change, FINAL)
        update(self.store, change, FINAL)
        self.assertAlmostEqual(report(self.store, FINAL)["tickets"][0]["clv"], 0.05)
        with self.assertRaises(ValueError):
            update(self.store, dict(change, under=-115), FINAL)

    def test_parlay_requires_matching_combined_quote_and_reduced_return(self):
        second = market(
            stat="rebounds", line=5, book="fanduel", source=SOURCE, observed_at=CLOSE
        )
        pair = dict(
            self.ticket,
            stake=0.25,
            american=250,
            legs=[self.leg, dict(self.leg, stat="rebounds", line=5)],
        )
        record(self.store, pair, NOW)
        self.capture(rows=[asdict(self.prop), asdict(second)])
        self.final()
        t = report(self.store, FINAL)["tickets"][0]
        self.assertEqual(t["status"], "review")
        self.assertIsNone(t["raw_clv"])
        self.assertIsNone(t["clv"])
        q = quote(
            Leg(self.prop, "over"),
            Leg(second, "over"),
            odds=3,
            book="fanduel",
            observed_at=CLOSE,
            expires_at=START,
        )
        self.store.import_bundle({"schema_version": 1, "quotes": [asdict(q)]})
        self.assertAlmostEqual(
            report(self.store, FINAL)["tickets"][0]["raw_clv"], 3.5 / 3 - 1
        )
        update(
            self.store,
            dict(id=t["id"], version=0, kind="settlement", status="won", returned=0.48),
            FINAL,
        )
        summary = report(self.store, FINAL)["summary"]
        self.assertAlmostEqual(summary["net"], 0.23)
        self.assertAlmostEqual(summary["roi"], 0.23 / 0.25)

    def test_exit_void_and_entry_correction(self):
        record(self.store, self.ticket, NOW)
        self.store.save_nba_game(dict(game(), status=3, inactive=["A"]), [], [], FINAL)
        t = report(self.store, FINAL)["tickets"][0]
        self.assertEqual((t["status"], t["returned"]), ("void", 1))
        for version, status in enumerate(("excluded", "auto")):
            update(
                self.store,
                dict(id=t["id"], version=version, kind="settlement", status=status),
                FINAL,
            )
            self.assertEqual(
                report(self.store, FINAL)["summary"]["count"], int(status == "auto")
            )

    def test_only_tracked_fanduel_games_trigger_automatic_capture(self):
        fetch = Mock(return_value={"markets": 1})
        watcher = TicketWatch(self.store, fetch)
        with patch("courtside.ticket_watch.fanline_key", return_value="fixture"):
            watcher.close_pass(utc(CLOSE))
            record(self.store, self.ticket, NOW)
            watcher.close_pass(utc(NOW))
            watcher.close_pass(utc(CLOSE))
            watcher.close_pass(utc(START))
        fetch.assert_called_once()
        self.assertTrue(watcher.last_capture)

    def test_board_monitor_captures_an_untracked_upcoming_same_day_slate(self):
        fetch = Mock(return_value={"markets": 1})
        watcher = TicketWatch(self.store, fetch)
        with patch("courtside.ticket_watch.fanline_key", return_value=None):
            watcher.board_pass(utc(NOW))
        fetch.assert_not_called()
        with patch("courtside.ticket_watch.fanline_key", return_value="fixture"):
            watcher.board_pass(utc(NOW))
            watcher.board_pass(utc(START))
        fetch.assert_called_once()
        self.assertEqual(watcher.last_capture, utc(NOW).isoformat())

    def test_monitor_reconciles_only_verified_final_boxes(self):
        record(self.store, self.ticket, NOW)
        watcher = TicketWatch(self.store, Mock())
        row = log(1, game_id="game-A", played_at=START, available_at=FINAL)
        finished = dict(game(), status=3)
        with (
            patch(
                "courtside.ticket_watch.schedule",
                return_value=[dict(finished, id="other-game"), finished],
            ),
            patch(
                "courtside.ticket_watch.ingest_game",
                return_value=(finished, [asdict(row)], [], FINAL),
            ) as ingest,
        ):
            watcher.final_pass(utc(NOW))
            watcher.final_pass(utc(FINAL))
            watcher.final_pass(utc(FINAL))
            ingest.assert_called_once_with(finished, tracking=True)
        self.assertEqual(report(self.store, FINAL)["tickets"][0]["status"], "won")

    def test_manual_combined_quote_has_no_manufactured_fair_probability(self):
        legs = [self.leg, dict(self.leg, stat="assists", line=3.5)]
        ticket = dict(self.ticket, book="Other region", legs=legs, american=300)
        record(self.store, ticket, NOW)
        update(
            self.store,
            dict(id=ticket["id"], kind="close", version=0, american=250),
            FINAL,
        )
        t = report(self.store, FINAL)["tickets"][0]
        self.assertAlmostEqual(t["raw_clv"], 4 / 3.5 - 1)
        self.assertIsNone(t["clv"])
        update(
            self.store,
            dict(id=ticket["id"], kind="close", version=1, clear=True),
            FINAL,
        )
        self.assertIsNone(report(self.store, FINAL)["tickets"][0]["raw_clv"])

    def test_saved_paper_single_is_graded_separately(self):
        paper = {
            "as_of": NOW,
            "singles": [
                {"market": asdict(self.prop), "decimal_odds": 2.1, "side": "over"}
            ],
            "slices": [],
        }
        self.store.record_forecast("paper:test", NOW, paper)
        self.capture()
        self.final()
        r = report(self.store, FINAL)
        self.assertEqual(r["summary"]["count"], 0)
        self.assertEqual(len(r["paper"]), 1)
        self.assertIsNotNone(r["paper"][0]["clv"])

    def test_grouped_receipt_keeps_cashout_and_unknown_time_and_price(self):
        legs = [dict(self.leg, stat=k) for k in ("points", "rebounds", "assists")]
        record(self.store, dict(self.ticket, legs=legs), NOW)
        receipt = {
            "game_date": "2026-11-21",
            "combined_price": None,
            "groups": [{"legs": [i], "american": 100} for i in range(3)],
            "doubles": [[0, 1], [0, 2], [1, 2]],
            "settlement": {"status": "cashout", "returned": 1.5},
        }
        with self.store.connect() as db:
            db.execute(
                "INSERT INTO ticket_updates VALUES (?,?,?,?,?)",
                (self.ticket["id"], 1, "receipt", NOW, json.dumps(receipt)),
            )
        self.final()
        for version, status in enumerate(("excluded", "auto"), 1):
            update(
                self.store,
                dict(
                    id=self.ticket["id"],
                    version=version,
                    kind="settlement",
                    status=status,
                ),
                FINAL,
            )
        r = report(self.store, FINAL)
        (t,) = r["tickets"]
        self.assertEqual(
            (t["status"], t["returned"], r["summary"]["net"]), ("cashout", 1.5, 0.5)
        )
        self.assertEqual(t["receipt"], receipt)
        self.assertEqual((t["price"], t["placed"], t["raw_clv"]), (None, None, None))
        with self.assertRaises(ValueError):
            update(
                self.store,
                dict(id=t["id"], version=3, kind="close", american=500),
                FINAL,
            )

    def test_doubles_grade_purchased_combinations(self):
        receipt = {
            "groups": [{"legs": [0, 1]}, {"legs": [2]}, {"legs": [3]}],
            "doubles": [[0, 1], [0, 2], [1, 2]],
            "full_return": 3.275,
        }
        for results, expected in [
            (["won", "won", "won", "won"], ("won", 3.275)),
            (["lost", "won", "won", "open"], ("open", None)),
            (["lost", "won", "won", "won"], ("review", None)),
            (["lost", "won", "lost", "won"], ("lost", 0)),
        ]:
            with self.subTest(results=results):
                self.assertEqual(
                    receipt_result(receipt, [{"result": r} for r in results]), expected
                )

    def test_bonus_bet_uses_cash_payout_and_zero_cash_cost(self):
        record(self.store, self.ticket, NOW)
        receipt = {
            "combined_price": 2.1,
            "groups": [{"legs": [0]}],
            "bonus_stake": 1,
            "full_return": 1.1,
        }
        with self.store.connect() as db:
            db.execute(
                "INSERT INTO ticket_updates VALUES (?,?,?,?,?)",
                (self.ticket["id"], 1, "receipt", NOW, json.dumps(receipt)),
            )
        s = report(self.store, NOW)["summary"]
        self.assertEqual((s["open_bonus"], s["open_stake"]), (1, 0))
        self.final()
        s = report(self.store, FINAL)["summary"]
        self.assertEqual(
            (s["net"], s["risked"], s["won"], s["open_bonus"]), (1.1, 0, 1, 0)
        )
