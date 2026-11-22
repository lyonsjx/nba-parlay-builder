"""Chronological ablation of shot-zone opponent adjustments on identical appearances."""

from collections import defaultdict
from datetime import UTC, datetime
from statistics import mean
from zoneinfo import ZoneInfo

from .attempt_trial import attempt_trial
from .domain import utc
from .spatial import ZONES

ET = ZoneInfo("America/Toronto")
TARGETS = ("points", "threes")


def empty_bins():
    return {z: [0, 0] for z in ZONES}


def zone_deltas(player, defense, league, attempts):
    """Expected change in made threes and FG points at fixed player FGA volume."""
    n, d, l = (sum(v[0] for v in table.values()) for table in (player, defense, league))
    if not n or not d or not l:
        return None
    zones = []
    for zone, (fga, fgm) in player.items():
        league_a, league_m = league[zone]
        if not fga or not league_a:
            continue
        def_a, def_m = defense[zone]
        league_share, league_pct = league_a / l, league_m / league_a
        allowed_share = (def_a + 200 * league_share) / (d + 200)
        allowed_pct = (def_m + 60 * league_pct) / (def_a + 60)
        own_pct = (fgm + 12 * league_pct) / (fga + 12)
        raw = fga / n
        zones.append(
            (
                zone,
                raw,
                raw * allowed_share / league_share,
                own_pct,
                min(1, max(0, own_pct + allowed_pct - league_pct)),
            )
        )
    mass = sum(z[2] for z in zones)
    if not mass:
        return None
    result = dict.fromkeys(TARGETS, 0.0)
    for zone, share, adjusted, p, q in zones:
        difference = attempts * (adjusted / mass * q - share * p)
        three = "three" in zone
        result["points"] += (3 if three else 2) * difference
        if three:
            result["threes"] += difference
    return result


class Histories:
    def __init__(self):
        self.league = empty_bins()
        self.players = defaultdict(empty_bins)
        self.defenses = defaultdict(empty_bins)
        self.history = defaultdict(list)

    def estimate(self, tid, player, opponent):
        history = self.history[tid, player][-10:]
        if len(history) < 5:
            return None
        attempts = mean(row["two_attempts"] + row["three_attempts"] for row in history)
        delta = zone_deltas(self.players[tid, player], self.defenses[opponent], self.league, attempts)
        if delta is None:
            return None
        return {stat: mean(row[stat] for row in history) for stat in TARGETS}, delta

    def add(self, game, logs, shots):
        teams = {game[s]["id"] for s in ("home", "away")}
        for shot in shots:
            z = shot["zone"]
            if z not in self.league or shot["team"] not in teams:
                continue
            defense = (teams - {shot["team"]}).pop()
            for table in (
                self.league,
                self.players[shot["team"], shot["shooter"]],
                self.defenses[defense],
            ):
                table[z][0] += 1
                table[z][1] += int(shot["made"])
        for row in logs:
            self.history[row["team_id"], row["player_id"]].append(row)


def trial(store, start, end):
    cutoff = datetime.now(UTC)
    contexts = {gid: g for gid, _, g in store.nba_snapshots(cutoff) if g["status"] == 3}
    shots = {gid: s for gid, _, s in store.nba_snapshots(cutoff, "shots")}
    by_day = defaultdict(list)
    for gid, _, rows in store.nba_snapshots(cutoff, "logs"):
        game = contexts.get(gid)
        if not game or not rows:
            continue
        day = utc(game["startsAt"]).astimezone(ET).date()
        if day > end:
            continue
        for r in rows:
            r["points"] = 2 * r["two_made"] + 3 * r["three_made"] + r["ft_made"]
            r["threes"] = r["three_made"]
        by_day[day].append((game, rows, shots.get(gid, [])))
    # Each season starts with empty histories. All games on a day use only earlier dates.
    by_season = defaultdict(Histories)
    training, holdout = [], []
    for day, batch in sorted(by_day.items()):
        for g, logs, _ in batch:
            h = by_season[g["season"]]
            teams = {g[s]["id"] for s in ("home", "away")}
            for row in logs:
                opponent = (teams - {row["team_id"]}).pop()
                estimate = h.estimate(row["team_id"], row["player_id"], opponent)
                if estimate:
                    (training if day < start else holdout).append(
                        (g["id"], *estimate, {k: row[k] for k in TARGETS})
                    )
        for g, logs, events in batch:
            by_season[g["season"]].add(g, logs, events)
    result = {
        "trained_appearances": len(training),
        "graded": len(holdout),
        "games": len({r[0] for r in holdout}),
        "metrics": {},
        "attempt_volume": attempt_trial(
            by_day, start, {
                part: data for season in by_season
                for part, data in store.shooting(season, cutoff).items()
            },
        ),
    }
    if not training or not holdout:
        return result
    for stat in TARGETS:
        beta = sum(delta[stat] * (actual[stat] - base[stat]) for _, base, delta, actual in training)
        beta = max(0, min(1, beta / (1 + sum(delta[stat] ** 2 for _, base, delta, _ in training))))
        result["metrics"][stat] = {
            "coefficient": beta,
            "baseline_mae": mean(abs(actual[stat] - base[stat]) for _, base, _, actual in holdout),
            "matchup_mae": mean(
                abs(actual[stat] - base[stat] - beta * delta[stat]) for _, base, delta, actual in holdout
            ),
        }
    return result
