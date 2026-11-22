"""Retrospective test of three-point attempt volume, conditional on appearing."""

from collections import Counter, defaultdict, deque
from random import Random
from statistics import mean

from .shooting_feed import game_partition
from .threes import chart_counts


class AttemptHistory:
    def __init__(self):
        self.recent = defaultdict(lambda: deque(maxlen=10))
        self.mix = defaultdict(Counter)
        self.allowed = defaultdict(Counter)
        self.league = Counter()
        self.possessions = Counter()
        self.total_possessions = 0

    def estimate(self, key, opponent):
        recent = self.recent.get(key)
        if not recent:
            return None
        base = mean(recent)
        mix = self.mix[key]
        exposure = self.possessions[opponent]
        peer_possessions = self.total_possessions - exposure
        if not (mix.total() and exposure and peer_possessions):
            return base, None
        # Weight each zone by the player's prior 3PA share. Backcourt heaves and
        # zones without peer exposure retain their baseline rate.
        adjustment = 0.0
        for zone, shots in mix.items():
            allowed = self.allowed[opponent][zone]
            peer_rate = (self.league[zone] - allowed) / peer_possessions
            if zone != "backcourt" and peer_rate:
                rate = (allowed + 300 * peer_rate) / (exposure + 300)
                adjustment += shots / mix.total() * (rate / peer_rate - 1)
        return base, base * adjustment

    def add(self, game, rows, feeds):
        gid = game["id"]
        chart = feeds.get("chart", {}).get(gid)
        locations = chart_counts(chart or {})
        possessions = feeds.get("possessions", {}).get(gid, {})
        for side, other in (("home", "away"), ("away", "home")):
            team = game[side]
            tid, opponent = team["id"], game[other]["id"]
            players = [r for r in rows if r["team_id"] == tid]
            zone_counts = Counter()
            known_players = {r["player_id"] for r in players}
            complete = (
                bool(players)
                and chart is not None
                and all(
                    pid in known_players for team_id, pid in locations if team_id == tid
                )
            )
            for row in players:
                pid = row["player_id"]
                key = (tid, pid)
                eligible = pid not in row.get("early_exit_ids", ())
                if eligible:
                    self.recent[key].append(row["three_attempts"])
                bins = locations.get(key, {})
                if (
                    "unknown" in bins
                    or sum(v[0] for v in bins.values()) != row["three_made"]
                    or sum(v[1] for v in bins.values()) != row["three_attempts"]
                ):
                    complete = False
                    continue
                counts = {z: v[1] for z, v in bins.items()}
                if eligible:
                    self.mix[key].update(counts)
                zone_counts.update(counts)
            # Older game snapshots have a final score but no team 3PA total.
            score = sum(
                2 * r["two_made"] + 3 * r["three_made"] + r["ft_made"] for r in players
            )
            if (
                complete
                and possessions.get(tid, 0) > 0
                and score == team.get("score")
                and zone_counts.total()
                == team.get("three_attempts", zone_counts.total())
            ):
                self.possessions[opponent] += possessions[tid]
                self.total_possessions += possessions[tid]
                self.allowed[opponent].update(zone_counts)
                self.league.update(zone_counts)


def attempt_trial(by_day, start, feeds):
    histories = defaultdict(AttemptHistory)
    training, later = [], []
    skipped = 0
    for day, batch in sorted(by_day.items()):
        for game, rows, _ in batch:
            h = histories[game["season"]]
            for row in rows:
                pid, tid = row["player_id"], row["team_id"]
                opponent = game["away" if tid == game["home"]["id"] else "home"]["id"]
                estimate = h.estimate((tid, pid), opponent)
                if estimate is None or pid in row.get("early_exit_ids", ()):
                    skipped += day >= start
                    continue
                base, delta = estimate
                residual = row["three_attempts"] - base
                if day < start:
                    if delta:
                        training.append((residual / delta, abs(delta)))
                else:
                    later.append((game["id"], residual, delta))
        for game, rows, _ in batch:
            histories[game["season"]].add(
                game, rows, feeds.get(game_partition(game), {})
            )

    # A weighted median minimizes training absolute error for base + beta*delta.
    # If the objective is flat, select the smallest nonnegative minimizer.
    beta = 0.0
    half_weight = sum(weight for _, weight in training) / 2
    cumulative = 0.0
    for slope, weight in sorted(training):
        cumulative += weight
        if cumulative >= half_weight:
            beta = max(0.0, min(1.0, slope))
            break
    errors = defaultdict(list)
    for gid, residual, delta in later:
        errors[gid].append(abs(residual - beta * (delta or 0)) - abs(residual))
    result = {
        "coefficient": beta,
        "training_with_signal": len(training),
        "graded": len(later),
        "games": len(errors),
        "excluded_appearances": skipped,
        "fallback_appearances": sum(delta is None for _, _, delta in later),
    }
    if later:
        base_mae = mean(abs(residual) for _, residual, _ in later)
        result["baseline_mae"] = base_mae
        result["matchup_mae"] = mean(
            abs(residual - beta * (delta or 0)) for _, residual, delta in later
        )
        result["full_adjustment_mae"] = mean(
            abs(residual - (delta or 0)) for _, residual, delta in later
        )
        groups = [(sum(values), len(values)) for values in errors.values()]
        if len(groups) > 1:
            rng = Random(23)
            changes = []
            for _ in range(1000):
                sample = rng.choices(groups, k=len(groups))
                changes.append(
                    sum(total for total, _ in sample) / sum(n for _, n in sample)
                )
            changes.sort()
            result["mae_change_interval95"] = [changes[25], changes[974]]
    return result
