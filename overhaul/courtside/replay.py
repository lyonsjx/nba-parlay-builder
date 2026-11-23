"""Retrospective next-appearance accuracy from reconstructed final boxes."""

from collections import defaultdict
from dataclasses import replace
from datetime import date
from statistics import mean
from zoneinfo import ZoneInfo

from .defense import DefenseHistory
from .domain import STATS, Scenario, utc
from .model import BASELINE_VERSION, MODEL_VERSION, project

ET = ZoneInfo("America/Toronto")


def prior_matchups(batches, start, end):
    history = DefenseHistory()
    result = {}
    for day, games in batches:
        if day > end.isoformat():
            break
        if day >= start.isoformat():
            for game, rows, *_ in games:
                for row in rows:
                    key = (game["id"], row.team_id, row.player_id)
                    result[key] = history.estimate(game, row.team_id, row.player_id)
        for args in games:
            history.add(*args)
    return result


def review(logs, start: date, end: date, *, defensive_batches=None):
    if start > end:
        raise ValueError("The review end date precedes its start")
    matchups = prior_matchups(defensive_batches or [], start, end)
    latest = {}
    for row in logs:
        key = row.player_id, row.team_id, row.game_id
        if key not in latest or utc(row.available_at) > utc(latest[key].available_at):
            latest[key] = row
    histories = defaultdict(list)
    totals = {s: {"model_mae": 0.0, "last10_mae": 0.0, "interval80_coverage": 0.0} for s in STATS}
    baseline_errors = defaultdict(float)
    covered = 0
    graded, excluded, games = 0, 0, set()
    for row in sorted(latest.values(), key=lambda r: utc(r.played_at)):
        day = utc(row.played_at).astimezone(ET).date()
        if day > end:
            break
        past = histories[row.player_id, row.team_id]
        if start <= day:
            earlier = [r for r in past if utc(r.played_at).astimezone(ET).date() < day]
            if len(earlier) >= 5 and row.player_id not in row.early_exit_ids:
                # Counterfactual availability for offline replay ONLY. The DB retains
                # the actual retrieval time, and the routine receives no prices/lineups.
                observed = [replace(r, available_at=row.played_at) for r in earlier]
                scenario = Scenario(row.player_id, row.team_id)
                baseline = project(observed, scenario, row.game_id, row.played_at, samples=300)
                adjustment = matchups.get((row.game_id, row.team_id, row.player_id))
                forecast = baseline
                if adjustment and adjustment["inputs"]:
                    covered += 1
                    forecast = project(observed, scenario, row.game_id, row.played_at, samples=300, defense=adjustment)
                for stat in STATS:
                    draws = sorted(d[stat] for d in forecast.draws)
                    actual = getattr(row, stat)
                    baseline_errors[stat] += abs(actual - baseline.evidence["mean"][stat])
                    totals[stat]["model_mae"] += abs(actual - mean(draws))
                    totals[stat]["last10_mae"] += abs(
                        actual - mean(getattr(r, stat) for r in earlier[-10:])
                    )
                    totals[stat]["interval80_coverage"] += draws[30] <= actual <= draws[269]
                graded += 1
                games.add(row.game_id)
            else:
                excluded += 1
        if row.player_id not in row.early_exit_ids:
            past.append(row)
    return {
        "model_version": MODEL_VERSION if defensive_batches is not None else BASELINE_VERSION,
        "opponent_adjusted_appearances": covered,
        "unadjusted_model_mae": {s: v / graded for s, v in baseline_errors.items()} if graded else {},
        "from": str(start),
        "through": str(end),
        "graded": graded,
        "games": len(games),
        "excluded_appearances": excluded,
        "metrics": {stat: {k: v / graded for k, v in values.items()} for stat, values in totals.items()}
        if graded
        else {},
        "basis": "Reconstructed final boxes, earlier calendar days, conditional on playing. Pregame availability and quoted prices were not replayed.",
    }
