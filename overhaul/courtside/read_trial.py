"""Offline, chronological comparison of NBA prop probabilities at archived FanDuel prices."""

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path
from random import Random
from statistics import mean

from .defense import DefenseHistory, historical_batches
from .domain import STATS, Scenario, utc
from .model import MODEL_VERSION, project
from .pricing import american_to_decimal, two_sided_reference
from .replay import ET
from .scoring import primary_position
from .store import Store
from .strategy import SelectionPolicy


class Snapshot(Store):
    def __init__(self, path):
        self.path = Path(path).resolve()

    def connect(self):
        return sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)


@dataclass(frozen=True)
class Offer:
    game: str
    team: str
    player: str
    stat: str
    line: float
    over: float
    under: float


@dataclass(frozen=True)
class Read:
    day: str
    offer: Offer
    market: float
    raw: float
    recent: float
    effective_games: float
    hit: bool | None
    minutes_raw: float | None = None
    minutes_recent: float | None = None
    minutes_actual: float | None = None


def first_boards(store, first, last, snapshot):
    """First populated quarter-hour after noon per slate, ending strictly before tip."""
    boards = {}
    with closing(store.connect()) as db:
        rows = db.execute(
            """
            SELECT game_id,team_id,player_id,stat,line,over_american,under_american,captured,starts_at
            FROM archived_fanduel_lines WHERE received<=? ORDER BY captured
        """,
            (utc(snapshot).isoformat(),),
        )
        for game, team, player, stat, line, over, under, captured, starts in rows:
            if stat not in STATS or line % 1 != 0.5:
                continue
            stamp, tip = utc(captured).astimezone(ET), utc(starts).astimezone(ET)
            day = tip.date()
            if not first <= day <= last or stamp.date() != day or stamp.hour < 12:
                continue
            end = stamp.replace(
                minute=stamp.minute // 15 * 15, second=0, microsecond=0
            ) + timedelta(minutes=15)
            if end >= tip:
                continue
            first_end, contracts = boards.setdefault(day, (end, {}))
            if end != first_end:
                continue
            key = (game, team, player, stat)
            contracts[key] = Offer(
                game,
                team,
                player,
                stat,
                line,
                american_to_decimal(over),
                american_to_decimal(under),
            )
    return {
        day.isoformat(): (end, list(contracts.values()))
        for day, (end, contracts) in boards.items()
    }


def replay(store, first, last, snapshot, samples):
    boards = first_boards(store, first, last, snapshot)
    _, boxes = store.log_history(snapshot)
    contexts = [g for _, _, g in store.nba_snapshots(snapshot)]
    batches = historical_batches(store, contexts, boxes, snapshot)
    history, positions, defense = defaultdict(list), defaultdict(dict), DefenseHistory()
    reads, counts = [], Counter()
    contexts_by_id = {g["id"]: g for g in contexts}
    counts["archived_offers"] = sum(len(offers) for _, offers in boards.values())
    games_by_day = dict(batches)
    for day in sorted(games_by_day.keys() | boards.keys()):
        games = games_by_day.get(day, [])
        if day > last.isoformat():
            break
        by_player = defaultdict(list)
        if day in boards:
            cutoff, offers = boards[day]
            for offer in offers:
                by_player[offer.game, offer.team, offer.player].append(offer)
        for (gid, tid, pid), offers in by_player.items():
            past = history[tid, pid]
            if len(past) < 3 or gid not in contexts_by_id:
                counts["insufficient_history_or_context"] += len(offers)
                continue
            # Only schedule identities and the last known position enter today's matchup.
            # The target game's final rotation, inactivity and starting positions stay out.
            game = dict(contexts_by_id[gid], positions=positions, roster_positions={})
            matchup = defense.estimate(game, tid, pid)
            forecasts = [
                project(
                    past,
                    Scenario(pid, tid),
                    gid,
                    cutoff.isoformat(),
                    defense=matchup,
                    samples=samples,
                    half_life_days=days,
                )
                for days in (60, 7)
            ]
            result = next(
                (
                    row
                    for row in boxes.get(gid, [])
                    if (row.team_id, row.player_id) == (tid, pid)
                ),
                None,
            )
            for offer in offers:
                p = [
                    sum(d[offer.stat] > offer.line for d in f.draws) / samples
                    for f in forecasts
                ]
                actual = (
                    getattr(result, offer.stat)
                    if game["status"] == 3
                    and result
                    and pid not in result.early_exit_ids
                    else None
                )
                reads.append(
                    Read(
                        day,
                        offer,
                        two_sided_reference(offer.over, offer.under)["over"],
                        *p,
                        forecasts[0].evidence["effective_games"],
                        None if actual is None else actual > offer.line,
                        forecasts[0].evidence["projected_minutes"],
                        forecasts[1].evidence["projected_minutes"],
                        result.minutes if actual is not None else None,
                    )
                )
        # Add all teams only after pricing the entire day. Earlier box scores are reconstructed.
        for game, rows, *tracking in games:
            defense.add(game, rows, *tracking)
            for row in rows:
                if row.player_id not in row.early_exit_ids:
                    history[row.team_id, row.player_id].append(
                        replace(row, available_at=row.played_at)
                    )
                position = primary_position(game, row.team_id, row.player_id)
                if position:
                    positions[row.team_id][row.player_id] = position
    counts["projected"] = len(reads)
    counts["graded"] = sum(row.hit is not None for row in reads)
    return reads, dict(counts)


def fit(rows):
    """Least-squares blend on training outcomes only, separately for each market."""
    fitted = {}
    for stat in STATS:
        subset = [r for r in rows if r.offer.stat == stat and r.hit is not None]
        if not subset:
            fitted[stat] = ("raw", 0.0)
            continue
        options = []
        for signal in ("raw", "recent"):
            deviations = [getattr(r, signal) - r.market for r in subset]
            denom = sum(d * d for d in deviations)
            slope = (
                sum(d * (r.hit - r.market) for r, d in zip(subset, deviations)) / denom
                if denom
                else 0
            )
            weight = max(0.0, min(1.0, slope))
            loss = sum(
                (r.market + weight * d - r.hit) ** 2 for r, d in zip(subset, deviations)
            )
            options.append((loss, signal, weight))
        _, signal, weight = min(options, key=lambda opt: opt[0])
        fitted[stat] = signal, weight
    return fitted


def probability(r, method, fitted):
    if method != "challenger":
        return getattr(r, method)
    signal, weight = fitted[r.offer.stat]
    return r.market + weight * (getattr(r, signal) - r.market)


def top_card(rows, method, fitted):
    policy = SelectionPolicy()
    candidates = defaultdict(list)
    for r in rows:
        p = probability(r, method, fitted)
        for side, win, price in (
            ("over", p, r.offer.over),
            ("under", 1 - p, r.offer.under),
        ):
            ev = win * price - 1
            if ev >= policy.minimum_single_ev:
                candidates[r.day].append((ev, r, side, price, win))
    picks = []
    for ranked in candidates.values():
        picked = set()
        for _, r, side, price, win in sorted(
            ranked,
            key=lambda x: (
                -x[0],
                -x[1].effective_games,
                x[1].offer.game,
                x[1].offer.player,
                x[1].offer.stat,
                x[2],
            ),
        ):
            if r.offer.player in picked:
                continue
            picked.add(r.offer.player)
            success = None if r.hit is None else r.hit == (side == "over")
            picks.append((win, success, price))
            if len(picked) == policy.max_players:
                break
    graded = [(p, h, odds) for p, h, odds in picks if h is not None]
    net = sum(odds * h - 1 for _, h, odds in graded)
    return {
        "selected": len(picks),
        "graded": len(graded),
        "wins": sum(h for _, h, _ in graded),
        "expected_wins_on_graded": sum(p for p, _, _ in graded),
        "net_flat_units": net,
        "roi": net / len(graded) if graded else None,
    }


def difference_interval(rows, fitted, baseline):
    # Paired slate bootstrap retains within-game and within-slate dependence.
    sums = defaultdict(float)
    counts = Counter()
    for r in rows:
        sums[r.day] += (probability(r, "challenger", fitted) - r.hit) ** 2 - (
            getattr(r, baseline) - r.hit
        ) ** 2
        counts[r.day] += 1
    days, rng = sorted(sums), Random(7)
    if len(days) < 2:
        return None
    deltas = []
    for _ in range(2000):
        sample = rng.choices(days, k=len(days))
        deltas.append(sum(sums[d] for d in sample) / sum(counts[d] for d in sample))
    deltas.sort()
    return [deltas[49], deltas[1949]]


def evaluate(reads, holdout):
    train = [r for r in reads if r.day < holdout.isoformat()]
    test = [r for r in reads if r.day >= holdout.isoformat()]
    graded = [r for r in test if r.hit is not None]
    if not any(r.hit is not None for r in train) or not graded:
        raise ValueError("Both periods need archived prices and graded appearances")
    fitted = fit(train)

    def score(rows, method):
        return mean((probability(r, method, fitted) - r.hit) ** 2 for r in rows)

    methods = {}
    for method in ("market", "raw", "recent", "challenger"):
        methods[method] = {
            "brier": score(graded, method),
            "by_stat": {
                s: score(group, method)
                for s in STATS
                if (group := [r for r in graded if r.offer.stat == s])
            },
            "top_singles": top_card(test, method, fitted),
        }
    # A player with four posted props supplies just one minutes outcome.
    appearances = {
        (r.offer.game, r.offer.team, r.offer.player): r
        for r in graded
        if r.minutes_actual is not None
    }
    minute_errors = {
        name: mean(
            abs(getattr(r, name) - r.minutes_actual) for r in appearances.values()
        )
        for name in ("minutes_raw", "minutes_recent")
        if appearances
    }
    return {
        "minutes": {"appearances": len(appearances), "mae": minute_errors},
        "training_graded": sum(r.hit is not None for r in train),
        "holdout_graded": len(graded),
        "holdout_games": len({r.offer.game for r in graded}),
        "holdout_slates": len({r.day for r in graded}),
        "fitted_signal_and_weight": fitted,
        "methods": methods,
        "paired_brier_delta_95pct": {
            b: difference_interval(graded, fitted, b) for b in ("raw", "market")
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db",
        type=Path,
        required=True,
        help="Read-only copy of the observed preview database",
    )
    for flag in ("--start", "--holdout", "--end"):
        parser.add_argument(flag, type=date.fromisoformat, required=True)
    parser.add_argument(
        "--snapshot",
        required=True,
        help="Latest local observation available for the reconstruction (ISO timestamp)",
    )
    parser.add_argument("--samples", type=int, default=12000)
    a = parser.parse_args()
    if not a.start < a.holdout <= a.end < utc(a.snapshot).astimezone(ET).date():
        parser.error("Require start < holdout <= end before the snapshot day")
    reads, coverage = replay(Snapshot(a.db), a.start, a.end, a.snapshot, a.samples)
    print(
        json.dumps(
            {
                "model": MODEL_VERSION,
                "samples": a.samples,
                "seed": 7,
                "snapshot": a.snapshot,
                "start": str(a.start),
                "holdout": str(a.holdout),
                "end": str(a.end),
                "coverage": coverage,
                **evaluate(reads, a.holdout),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
