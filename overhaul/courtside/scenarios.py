from __future__ import annotations

from dataclasses import asdict
from statistics import mean

from .domain import STATS, GameLog, Scenario, utc

TRACKING = ("touches", "potential_assists", "rebound_chances")
METRICS = ("minutes", *STATS, "two_attempts", "three_attempts", "ft_attempts", *TRACKING)


def eligible_history(logs: list[GameLog], scenario: Scenario, as_of: str) -> list[GameLog]:
    cutoff = utc(as_of)
    # Keep the latest version that was actually available at prediction time.
    versions: dict[str, GameLog] = {}
    for row in logs:
        if row.player_id != scenario.player_id or row.team_id != scenario.team_id:
            continue
        if utc(row.available_at) > cutoff or utc(row.played_at) >= cutoff:
            continue
        previous = versions.get(row.game_id)
        if previous is None or utc(row.available_at) > utc(previous.available_at):
            versions[row.game_id] = row
    return sorted(
        (r for r in versions.values() if r.player_id not in r.early_exit_ids),
        key=lambda r: utc(r.played_at),
    )


def split_history(logs: list[GameLog], scenario: Scenario, as_of: str) -> dict[str, list[GameLog]]:
    history = eligible_history(logs, scenario, as_of)
    groups: dict[str, list[GameLog]] = {
        "all": history,
        "without": [],
        "with": [],
        "other_or_unknown": [],
    }
    if not scenario.absent_teammates:
        return groups
    for row in history:
        statuses = [row.teammate_status.get(player, "unknown") for player in scenario.absent_teammates]
        if any(player in row.early_exit_ids for player in scenario.absent_teammates):
            groups["other_or_unknown"].append(row)
        elif all(status == "out" for status in statuses):
            groups["without"].append(row)
        elif all(status == "played" for status in statuses):
            groups["with"].append(row)
        else:
            groups["other_or_unknown"].append(row)
    return groups


def summarize(rows: list[GameLog]) -> dict:
    metrics = {}
    for metric in METRICS:
        known = [(getattr(row, metric), row.minutes) for row in rows if getattr(row, metric) is not None]
        metrics[metric] = {
            "per_game": mean(value for value, minutes in known) if known else None,
            "per_36": 36
            * sum(value for value, minutes in known)
            / sum(minutes for value, minutes in known)
            if known and metric != "minutes"
            else None,
            "games": len(known),
        }
    return {
        "games": len(rows), "minutes": sum(row.minutes for row in rows), "metrics": metrics,
        "three_point_shooting": {
            "made": sum(r.three_made for r in rows), "attempts": sum(r.three_attempts for r in rows)
        },
    }


def compare_scenario(logs: list[GameLog], scenario: Scenario, as_of: str) -> dict:
    return summarize_scenario(split_history(logs, scenario, as_of), scenario, as_of)


def summarize_scenario(groups: dict[str, list[GameLog]], scenario: Scenario, as_of: str) -> dict:
    return {
        "scenario": asdict(scenario),
        "as_of": as_of,
        "definition": "Entire games with ALL selected teammates out versus ALL selected teammates playing",
        "on_off_court": False,
        "groups": {name: summarize(rows) for name, rows in groups.items()},
        "limitations": [
            "Observed associations are not causal injury effects.",
            "Opponent, replacement lineup, coaching and role changes may differ between groups.",
            "Missing availability is unknown, never inferred as an absence.",
        ],
    }
