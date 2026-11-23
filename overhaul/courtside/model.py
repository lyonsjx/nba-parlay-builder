from __future__ import annotations

from math import exp, floor, sqrt
from random import Random

from .domain import STATS, GameLog, Projection, Scenario, utc
from .scenarios import split_history

BASELINE_VERSION = "joint-role-opportunity-v1"
MODEL_VERSION = "joint-role-opponent-v2"


def stochastic_count(value: float, rng: Random) -> int:
    value = max(0, value)
    low = floor(value)
    return low + (rng.random() < value - low)


def project(
    logs: list[GameLog],
    scenario: Scenario,
    game_id: str,
    as_of: str,
    *,
    defense: dict | None = None,
    samples: int = 12000,
    seed: int = 7,
    half_life_days: float = 60,
    prior_games: float = 20,
) -> Projection:
    """Experimental joint forecast, deliberately ineligible for betting until validated.

    A shared sampled historical game preserves within-player dependencies. Conditional
    absence evidence is shrunk toward a broader recency-weighted distribution, rather
    than adding individual absence boosts. Points are derived from made baskets.
    """
    if samples < 100 or samples > 200000:
        raise ValueError("Simulation count must be between 100 and 200000")
    if half_life_days <= 0 or prior_games <= 0:
        raise ValueError("Recency half-life and shrinkage strength must be positive")
    groups = split_history(logs, scenario, as_of)
    rows = groups["all"]
    if len(rows) < 3:
        raise ValueError("At least three completed, eligible games are needed for research")
    cutoff = utc(as_of)
    weights = [
        exp(-0.69314718056 * (cutoff - utc(row.played_at)).total_seconds() / 86400 / half_life_days)
        for row in rows
    ]
    total = sum(weights)
    weights = [w / total for w in weights]
    matched = {row.game_id for row in groups["without"]}
    match_count = len(matched)
    scenario_weight = match_count / (match_count + prior_games) if scenario.absent_teammates else 0
    match_total = sum(w for row, w in zip(rows, weights) if row.game_id in matched)
    weights = [
        (1 - scenario_weight) * w
        + (scenario_weight * w / match_total if row.game_id in matched and match_total else 0)
        for row, w in zip(rows, weights)
    ]
    effective_games = 1 / sum(w * w for w in weights)
    expected_minutes = scenario.projected_minutes
    if expected_minutes is None:
        expected_minutes = sum(row.minutes * w for row, w in zip(rows, weights))
    # Sample minutes and production from the same historical game. Stabilize opportunity
    # rates using exposure, so a basket during a short cameo cannot imply 80 points.
    weighted_minutes = sum(w * r.minutes for w, r in zip(weights, rows))
    scales = ("two_attempts", "three_attempts", "ft_attempts", "rebounds", "assists")
    rates = {
        field: sum(w * getattr(r, field) for w, r in zip(weights, rows)) / weighted_minutes
        for field in scales
    }
    attempts = ("two_attempts", "three_attempts", "ft_attempts")
    made = ("two_made", "three_made", "ft_made")
    accuracy = {
        att: sum(w * getattr(r, hit) for w, r in zip(weights, rows))
        / max(1e-12, sum(w * getattr(r, att) for w, r in zip(weights, rows)))
        for att, hit in zip(attempts, made)
    }
    history_sd = sqrt(sum(w * (r.minutes - weighted_minutes) ** 2 for w, r in zip(weights, rows)))
    rng = Random(seed)
    sampled = rng.choices(rows, weights=weights, k=samples)
    volume = (defense or {}).get("volume", {})
    conversion = (defense or {}).get("fg_pct_delta", {})
    draws = []
    for row in sampled:
        if scenario.projected_minutes is None:
            minutes = row.minutes
        else:
            residual = (row.minutes - weighted_minutes) / history_sd if history_sd else rng.gauss(0, 1)
            minutes = max(0, min(48, expected_minutes + scenario.minutes_sd * residual))
        counts = {
            field: stochastic_count(
                minutes * (getattr(row, field) + 8 * rates[field]) / (row.minutes + 8)
                * volume.get(field, 1.0), rng
            )
            for field in scales
        }
        hits = []
        for att, hit in zip(attempts, made):
            probability = (getattr(row, hit) + 6 * accuracy[att]) / (getattr(row, att) + 6)
            probability = min(1.0, max(0.0, probability + conversion.get(att, 0.0)))
            hits.append(sum(rng.random() < probability for _ in range(counts[att])))
        two, three, free = hits
        draws.append(
            {
                "points": 2 * two + 3 * three + free,
                "threes": three,
                "rebounds": counts["rebounds"],
                "assists": counts["assists"],
                "minutes": minutes,
            }
        )
    return Projection(
        player_id=scenario.player_id,
        game_id=game_id,
        as_of=as_of,
        model_version=MODEL_VERSION,
        draws=draws,
        evidence={
            "status": "research_only",
            "opponent_defense": defense,
            "games": len(rows),
            "effective_games": effective_games,
            "matching_absence_games": match_count,
            "scenario_weight": scenario_weight,
            "projected_minutes": expected_minutes,
            "minutes_source": "user_scenario"
            if scenario.projected_minutes is not None
            else "sampled_game_minutes",
            "absent_teammates": list(scenario.absent_teammates),
            "seed": seed,
            "simulation_count": samples,
            "mean": {stat: sum(draw[stat] for draw in draws) / samples for stat in STATS},
            "limitations": [
                "This candidate has not passed prospective calibration or betting-value validation.",
                "Scenario effects are associations, not causal estimates or additive injury bonuses.",
                "Matchup effects use shrunk historical allowances. Missing measurements retain the player baseline.",
                "Attempt rate and shooting efficiency shrinkage are candidate parameters awaiting held-out validation.",
            ],
        },
    )
