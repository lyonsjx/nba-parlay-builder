import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

from courtside.domain import GameLog, Leg, Market, PairQuote, Projection, Scenario
from courtside.evaluation import GradedPrediction, evaluate
from courtside.importers import nba_game_log, two_sided_market
from courtside.model import project
from courtside.pricing import (
    american_to_decimal,
    market_reference,
    pair_summary,
    single_summary,
    structurally_redundant,
)
from courtside.scenarios import compare_scenario, eligible_history, split_history
from courtside.spatial import ShotBin, matchup_fit
from courtside.store import Store
from courtside.strategy import SelectionPolicy, daily_card

NOW = "2026-11-21T18:00:00+00:00"
START = "2026-11-22T00:00:00+00:00"


def market(player="A", stat="points", line=20.5, **changes):
    return replace(
        Market(
            f"{player}-{stat}",
            f"game-{player}",
            player,
            f"Player {player}",
            f"team-{player}",
            "test-book",
            stat,
            line,
            2.0,
            1.8,
            NOW,
            START,
            "synthetic test",
        ),
        **changes,
    )


def projection(player="A", **changes):
    draws = [
        {
            "points": 24 if i < 60 else 16,
            "rebounds": 8 if i < 55 else 4,
            "assists": 8 if i < 50 else 4,
            "threes": 4 if i < 40 else 1,
        }
        for i in range(100)
    ]
    return replace(
        Projection(
            player,
            f"game-{player}",
            NOW,
            "test-model",
            draws,
            {"effective_games": 100},
            "test-evaluation",
        ),
        **changes,
    )


def quote(first, second, odds=3.0, **changes):
    return replace(
        PairQuote(
            f"q-{second.market.id}",
            "test-book",
            (first.key, second.key),
            odds,
            NOW,
            "2026-11-21T18:10:00+00:00",
            "synthetic test",
        ),
        **changes,
    )


def log(index, status=None, **changes):
    return replace(
        GameLog(
            str(index),
            "A",
            "team-A",
            f"2026-10-{index:02d}T23:00:00+00:00",
            "2026-11-01T04:00:00+00:00",
            30,
            6,
            12,
            2,
            5,
            4,
            5,
            5,
            6,
            status or {},
            source="synthetic test",
        ),
        **changes,
    )


POLICY = SelectionPolicy(approved_models=(("test-model", "test-evaluation"),))


class PricingTests(unittest.TestCase):
    def test_decimal_and_market_margin(self):
        self.assertAlmostEqual(american_to_decimal(-110), 1 + 100 / 110)
        self.assertEqual(american_to_decimal(150), 2.5)
        reference = market_reference(market(over_odds=1.9, under_odds=1.9))
        self.assertAlmostEqual(reference["over"], 0.5)
        self.assertAlmostEqual(reference["overround"], 2 / 1.9 - 1)

    def test_whole_number_push_is_not_a_loss(self):
        leg = Leg(market(line=20), "over")
        result = single_summary([{"points": 19}, {"points": 20}, {"points": 21}], leg)
        self.assertAlmostEqual(result["push_probability"], 1 / 3)
        self.assertAlmostEqual(result["expected_return_per_unit"], 0)
        self.assertAlmostEqual(result["probability_given_no_push"], 0.5)

    def test_pair_requires_actual_quote_and_handles_push_reduction(self):
        a, b = Leg(market(line=20), "over"), Leg(market(stat="rebounds", line=5), "over")
        rows = [
            {"points": 21, "rebounds": 6},
            {"points": 21, "rebounds": 5},
            {"points": 19, "rebounds": 6},
            {"points": 20, "rebounds": 5},
        ]
        with self.assertRaisesRegex(ValueError, "payout rule"):
            pair_summary(rows, a, b, quote(a, b, odds=4))
        result = pair_summary(rows, a, b, quote(a, b, odds=4, remaining_leg_odds={a.key: 2, b.key: 2}))
        self.assertEqual(result["expected_return_per_unit"], 0.75)
        self.assertEqual(result["joint_win_probability"], 0.25)

    def test_line_move_invalidates_quote_even_when_provider_id_is_unchanged(self):
        a, b = Leg(market(), "over"), Leg(market(stat="rebounds", line=5.5), "over")
        old = quote(a, b)
        moved = Leg(replace(a.market, line=21.5), "over")
        with self.assertRaisesRegex(ValueError, "exact"):
            pair_summary(projection().draws, moved, b, old)

    def test_redundancy_is_direction_specific(self):
        points = Leg(market(line=10.5), "over")
        threes = Leg(market(stat="threes", line=3.5), "over")
        self.assertTrue(structurally_redundant(points, threes))
        self.assertFalse(structurally_redundant(Leg(replace(points.market, line=25.5), "over"), threes))

    def test_invalid_numeric_inputs_are_rejected(self):
        for value in (float("nan"), float("inf"), 0, 50):
            with self.assertRaises(ValueError):
                american_to_decimal(value)
        with self.assertRaises(ValueError):
            market(line=float("nan"))


class ScenarioTests(unittest.TestCase):
    def test_multiple_absences_mean_all_and_unknown_does_not_mean_out(self):
        rows = [
            log(1, {"B": "out", "C": "out"}),
            log(2, {"B": "out", "C": "played"}),
            log(3, {"B": "played", "C": "played"}),
            log(4, {"B": "out"}),
        ]
        scenario = Scenario("A", "team-A", ("B", "C"))
        groups = split_history(rows, scenario, NOW)
        self.assertEqual([r.game_id for r in groups["without"]], ["1"])
        self.assertEqual([r.game_id for r in groups["with"]], ["3"])
        self.assertEqual(len(groups["other_or_unknown"]), 2)

    def test_early_departure_is_not_whole_game_absence(self):
        groups = split_history(
            [log(1, {"B": "out"}, early_exit_ids=("B",))], Scenario("A", "team-A", ("B",)), NOW
        )
        self.assertEqual(len(groups["without"]), 0)

    def test_future_stats_and_other_teams_do_not_leak(self):
        rows = [log(1), log(2, available_at="2026-11-22T01:00:00+00:00"), log(3, team_id="old-team")]
        self.assertEqual(len(eligible_history(rows, Scenario("A", "team-A"), NOW)), 1)

    def test_available_snapshot_is_used_before_later_correction(self):
        original = log(1)
        later = replace(original, assists=10, available_at="2026-11-22T01:00:00+00:00")
        self.assertEqual(eligible_history([original, later], Scenario("A", "team-A"), NOW)[0].assists, 6)

    def test_missing_tracking_stays_missing(self):
        result = compare_scenario([log(1)], Scenario("A", "team-A"), NOW)
        tracking = result["groups"]["all"]["metrics"]["potential_assists"]
        self.assertIsNone(tracking["per_game"])
        self.assertEqual(tracking["games"], 0)

    def test_per_minute_and_raw_volume_are_separate(self):
        rows = [
            log(1, {"B": "played"}, minutes=20, assists=4),
            log(2, {"B": "out"}, minutes=40, assists=8),
        ]
        groups = compare_scenario(rows, Scenario("A", "team-A", ("B",)), NOW)["groups"]
        self.assertEqual(groups["without"]["metrics"]["assists"]["per_game"], 8)
        self.assertEqual(
            groups["without"]["metrics"]["assists"]["per_36"],
            groups["with"]["metrics"]["assists"]["per_36"],
        )


class ModelTests(unittest.TestCase):
    def test_joint_simulation_preserves_scoring_identity_and_is_reproducible(self):
        rows = [log(i) for i in range(1, 12)]
        a = project(rows, Scenario("A", "team-A"), "game-A", NOW, samples=1000)
        b = project(rows, Scenario("A", "team-A"), "game-A", NOW, samples=1000)
        self.assertEqual(a.draws, b.draws)
        self.assertTrue(all(row["points"] >= 3 * row["threes"] for row in a.draws))
        self.assertIsNone(a.validation_id)

    def test_minutes_scenario_changes_opportunities(self):
        rows = [log(i) for i in range(1, 12)]
        low = project(
            rows,
            Scenario("A", "team-A", projected_minutes=15, minutes_sd=0),
            "game-A",
            NOW,
            samples=1000,
        )
        high = project(
            rows,
            Scenario("A", "team-A", projected_minutes=30, minutes_sd=0),
            "game-A",
            NOW,
            samples=1000,
        )
        self.assertAlmostEqual(
            high.evidence["mean"]["points"], 2 * low.evidence["mean"]["points"], delta=0.5
        )

    def test_tiny_absence_samples_are_shrunk_not_added(self):
        rows = [
            log(i, {"B": "out" if i == 1 else "played", "C": "out" if i == 1 else "played"})
            for i in range(1, 12)
        ]
        result = project(rows, Scenario("A", "team-A", ("B", "C")), "game-A", NOW, samples=100)
        self.assertEqual(result.evidence["matching_absence_games"], 1)
        self.assertAlmostEqual(result.evidence["scenario_weight"], 1 / 21)


class StrategyTests(unittest.TestCase):
    def card(self, markets, projections=None, quotes=None, policy=POLICY):
        return daily_card(
            markets,
            projections or [projection()],
            quotes or [],
            as_of=NOW,
            slate_date="2026-11-21",
            policy=policy,
        )

    def test_up_to_three_distinct_players_across_games(self):
        result = self.card([market(p) for p in "ABCD"], [projection(p) for p in "ABCD"])
        self.assertEqual(len(result["singles"]), 3)
        self.assertEqual(len({s["market"]["player_id"] for s in result["singles"]}), 3)
        self.assertEqual(result["slice_exposure_units"], 0)
        self.assertIsNone(result["singles_stake_units"])

    def test_default_rejects_unvalidated_predictions(self):
        result = self.card([market()], policy=SelectionPolicy())
        self.assertEqual(result["status"], "no_qualifying_selection")
        self.assertEqual(result["exclusions"][0]["reason"], "model_not_validated")

    def test_anchor_is_preserved_and_best_positive_correlated_qualified_pair_chosen(self):
        points = market()
        rebounds = market(stat="rebounds", line=5.5, over_odds=1.8)
        assists = market(stat="assists", line=5.5, over_odds=1.8)
        a, b, c = Leg(points, "over"), Leg(rebounds, "over"), Leg(assists, "over")
        result = self.card([points, rebounds, assists], quotes=[quote(a, b), quote(a, c)])
        self.assertEqual(result["singles"][0]["key"], a.key)
        self.assertEqual(result["slices"][0]["anchor"]["key"], a.key)
        self.assertEqual(result["slices"][0]["secondary"]["key"], b.key)
        self.assertEqual(result["slice_exposure_units"], 0.25)

    def test_bad_pair_price_prevents_slice_despite_strong_correlation(self):
        a, b = Leg(market(), "over"), Leg(market(stat="rebounds", line=5.5, over_odds=1.8), "over")
        result = self.card([a.market, b.market], quotes=[quote(a, b, odds=1.1)])
        self.assertEqual(len(result["singles"]), 1)
        self.assertEqual(result["slices"], [])

    def test_three_slices_cost_exactly_three_quarter_units(self):
        markets, quotes = [], []
        for p in "ABC":
            a, b = (
                Leg(market(p), "over"),
                Leg(market(p, stat="rebounds", line=5.5, over_odds=1.8), "over"),
            )
            markets.extend([a.market, b.market])
            quotes.append(quote(a, b))
        result = self.card(markets, [projection(p) for p in "ABC"], quotes)
        self.assertEqual(len(result["slices"]), 3)
        self.assertEqual(result["slice_exposure_units"], 0.75)

    def test_stale_and_started_markets_are_excluded(self):
        result = self.card([market(observed_at="2026-11-21T17:00:00+00:00")])
        self.assertEqual(result["exclusions"][0]["reason"], "stale_price")
        result = self.card([market(starts_at="2026-11-21T17:00:00+00:00")])
        self.assertEqual(result["exclusions"][0]["reason"], "game_started")

    def test_future_prediction_is_not_used(self):
        result = self.card([market()], [projection(as_of="2026-11-21T18:01:00+00:00")])
        self.assertEqual(result["exclusions"][0]["reason"], "missing_projection")

    def test_new_quote_supersedes_old_better_quote(self):
        a, b = Leg(market(), "over"), Leg(market(stat="rebounds", line=5.5, over_odds=1.8), "over")
        old = quote(a, b, 5, id="old", observed_at="2026-11-21T17:59:00+00:00")
        new = quote(a, b, 1.1)
        self.assertEqual(self.card([a.market, b.market], quotes=[old, new])["slices"], [])

    def test_expired_new_quote_does_not_resurrect_superseded_old_quote(self):
        a, b = Leg(market(), "over"), Leg(market(stat="rebounds", line=5.5, over_odds=1.8), "over")
        old = quote(a, b, 5, id="old", observed_at="2026-11-21T17:57:00+00:00")
        new = quote(
            a,
            b,
            1.1,
            id="new",
            observed_at="2026-11-21T17:58:00+00:00",
            expires_at="2026-11-21T17:59:00+00:00",
        )
        self.assertEqual(self.card([a.market, b.market], quotes=[old, new])["slices"], [])


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "test.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def bundle(self):
        return {
            "schema_version": 1,
            "synthetic": True,
            "logs": [asdict(log(1))],
            "markets": [asdict(market())],
        }

    def test_import_is_idempotent(self):
        self.store.import_bundle(self.bundle())
        self.assertEqual(self.store.import_bundle(self.bundle()), {"logs": 0, "markets": 0, "quotes": 0})
        self.assertEqual(self.store.load("logs")[0].points, 22)

    def test_conflicting_snapshot_rolls_back_entire_batch(self):
        self.store.import_bundle(self.bundle())
        bundle = self.bundle()
        bundle["logs"].insert(0, asdict(log(2)))
        bundle["logs"][1]["assists"] = 99
        with self.assertRaises(ValueError):
            self.store.import_bundle(bundle)
        self.assertEqual(self.store.status()["counts"]["logs"], 1)

    def test_synthetic_and_observed_data_cannot_mix(self):
        self.store.import_bundle(self.bundle())
        bundle = self.bundle()
        bundle["synthetic"] = False
        with self.assertRaises(ValueError):
            self.store.import_bundle(bundle)

    def test_frozen_forecast_cannot_be_rewritten(self):
        self.store.record_forecast("a", NOW, {"probability": 0.5})
        with self.assertRaises(ValueError):
            self.store.record_forecast("a", NOW, {"probability": 0.9})


class BoundaryTests(unittest.TestCase):
    def test_american_sides_must_share_line_and_timestamp(self):
        base = asdict(market())
        base.pop("over_odds")
        base.pop("under_odds")
        over, under = {**base, "side": "over", "odds": -110}, {**base, "side": "under", "odds": -110}
        self.assertAlmostEqual(
            two_sided_market(over, under, odds_format="american").over_odds, 1 + 100 / 110
        )
        with self.assertRaises(ValueError):
            two_sided_market(over, {**under, "line": 21.5}, odds_format="american")

    def test_nba_adapter_requires_consistent_scoring_components(self):
        row = {
            "MIN": "30:30",
            "GAME_ID": "001",
            "STARTS_AT": "2026-10-01T23:00:00Z",
            "FGM": 8,
            "FGA": 17,
            "FG3M": 2,
            "FG3A": 5,
            "FTM": 4,
            "FTA": 5,
            "PTS": 22,
            "REB": 5,
            "AST": 6,
        }
        result = nba_game_log(row, available_at=NOW, team_id="t", player_id="p")
        self.assertEqual(result.minutes, 30.5)
        self.assertEqual(result.teammate_status, {})
        for duration, expected in (("PT27M27.00S", 27.45), ("PT08M", 8), ("PT30S", 0.5)):
            result = nba_game_log({**row, "MIN": duration}, available_at=NOW, team_id="t", player_id="p")
            self.assertAlmostEqual(result.minutes, expected)
        with self.assertRaises(ValueError):
            nba_game_log({**row, "MIN": "PT"}, available_at=NOW, team_id="t", player_id="p")
        with self.assertRaises(ValueError):
            nba_game_log({**row, "PTS": 23}, available_at=NOW, team_id="t", player_id="p")

    def test_spatial_filters_do_not_invent_catch_and_shoot_intersection(self):
        bins = [ShotBin("left_corner_three", "all", 100, 40, NOW, "test")]
        result = matchup_fit(bins, bins, bins, as_of=NOW, shot_type="catch_and_shoot")
        self.assertEqual(result["zones"], [])
        self.assertFalse(result["projection_adjustment_applied"])

    def test_evaluation_rejects_leakage_and_clusters_snapshots(self):
        row = GradedPrediction("a", "game", "v1", NOW, NOW, START, 0.6, 0, 1, 1.0, True)
        report = evaluate([row, row], bootstrap_samples=100)
        self.assertEqual(report["predictions"], 1)
        self.assertEqual(report["duplicates_ignored"], 1)
        self.assertEqual(report["games"], 1)
        self.assertFalse(report["automatic_promotion"])
        with self.assertRaises(ValueError):
            replace(row, forecast_at=START)


if __name__ == "__main__":
    unittest.main()
