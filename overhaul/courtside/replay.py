"""Retrospective next-appearance accuracy from reconstructed final boxes."""

from collections import defaultdict
from dataclasses import replace
from datetime import date
from statistics import mean
from zoneinfo import ZoneInfo

from .domain import Scenario, STATS, utc
from .model import MODEL_VERSION, project

ET = ZoneInfo("America/Toronto")


def review(logs, start: date, end: date):
    if start > end:
        raise ValueError("The review end date precedes its start")
    latest = {}
    for row in logs:
        key = row.player_id, row.team_id, row.game_id
        if key not in latest or utc(row.available_at) > utc(latest[key].available_at):
            latest[key] = row
    histories = defaultdict(list)
    totals = {s: {"model_mae": 0.0, "last10_mae": 0.0, "interval80_coverage": 0.0} for s in STATS}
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
                forecast = project(
                    observed,
                    Scenario(row.player_id, row.team_id),
                    row.game_id,
                    row.played_at,
                    samples=300,
                )
                for stat in STATS:
                    draws = sorted(d[stat] for d in forecast.draws)
                    actual = getattr(row, stat)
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
        "model_version": MODEL_VERSION,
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
