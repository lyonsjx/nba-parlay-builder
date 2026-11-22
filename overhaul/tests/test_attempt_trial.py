import unittest
from datetime import date, timedelta

from courtside.attempt_trial import AttemptHistory, attempt_trial
from courtside.shooting_feed import game_partition


def appearance(day, attempts, valid_chart=True):
    gid = f"002{day.day:07}"
    game = {
        "id": gid,
        "season": "2026-27",
        "startsAt": f"{day}T23:00:00Z",
        "home": {"id": "A", "score": 0},
        "away": {"id": "B", "score": 0},
    }
    rows = [
        {
            "player_id": "shooter",
            "team_id": "A",
            "three_attempts": attempts,
            "three_made": 0,
            "two_made": 0,
            "ft_made": 0,
        }
    ]
    events = {
        str(i): ["A", "shooter", 0, "left_corner_three"]
        for i in range(attempts if valid_chart else attempts - 1)
    }
    data = {"chart": {gid: events}, "possessions": {gid: {"A": 100}}}
    return game, rows, data


class AttemptTrialTests(unittest.TestCase):
    def test_missing_chart_keeps_zeroes_and_last_ten_but_no_defensive_exposure(self):
        day = date(2026, 11, 1)
        h = AttemptHistory()
        game, rows, data = appearance(day, 2, valid_chart=False)
        h.add(game, rows, data)
        self.assertEqual(h.estimate(("A", "shooter"), "B"), (2, None))
        self.assertEqual(h.total_possessions, 0)
        for _ in range(10):
            game, rows, data = appearance(day, 0)
            h.add(game, rows, data)
        self.assertEqual(h.estimate(("A", "shooter"), "B"), (0, None))
        self.assertEqual(h.possessions["B"], 1000)

    def test_zone_signal_uses_opponent_possessions_and_excludes_opponent_from_peers(
        self,
    ):
        h = AttemptHistory()
        for opponent, attempts in (("B", 8), ("C", 4)):
            game, rows, data = appearance(date(2026, 11, 1), attempts)
            game["away"]["id"] = opponent
            h.add(game, rows, data)
        base, delta = h.estimate(("A", "shooter"), "B")
        self.assertEqual(base, 6)
        # Opponent 8/100, peers 4/100, prior 300 possessions. Shrunk ratio is 1.25.
        self.assertAlmostEqual(delta, 1.5)

    def test_forecasts_precede_all_games_on_date_and_fallback_is_graded(self):
        first = date(2026, 11, 1)
        second = first + timedelta(days=1)
        by_day, feeds = {}, {}
        for day, shots in ((first, 2), (second, 10)):
            g, rows, data = appearance(day, shots)
            by_day[day] = [(g, rows, [])]
            feeds[game_partition(g)] = data
        result = attempt_trial(by_day, second, feeds)
        self.assertEqual((result["graded"], result["fallback_appearances"]), (1, 1))
        self.assertEqual(result["baseline_mae"], 8)
        self.assertEqual(result["matchup_mae"], 8)
        g2, rows2, _ = appearance(second, 2)
        by_day[second].append((dict(g2, id="002another"), rows2, []))
        result = attempt_trial(by_day, second, feeds)
        self.assertEqual(result["baseline_mae"], 4)
        self.assertEqual(result["games"], 2)
