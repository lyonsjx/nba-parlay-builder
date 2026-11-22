"""Measured offensive/defensive fit. Descriptive only until effects are fitted."""

from __future__ import annotations

from dataclasses import dataclass

from .domain import finite, utc

ZONES = (
    "restricted_area",
    "paint",
    "mid_range",
    "left_corner_three",
    "right_corner_three",
    "above_break_three",
    "backcourt",
)


@dataclass(frozen=True)
class ShotBin:
    zone: str
    shot_type: str  # all, catch_and_shoot, pull_up; never infer intersections.
    attempts: int
    made: int
    available_at: str
    source: str

    def __post_init__(self):
        if self.zone not in ZONES or self.shot_type not in ("all", "catch_and_shoot", "pull_up"):
            raise ValueError("Unknown shot-bin definition")
        for value in (self.attempts, self.made):
            if finite(value, "shot count") != int(value):
                raise ValueError("Shot counts must be integral")
        if self.made > self.attempts or not self.source:
            raise ValueError("Invalid shot-bin evidence")
        utc(self.available_at)


def matchup_fit(
    offense: list[ShotBin],
    defense: list[ShotBin],
    league: list[ShotBin],
    *,
    as_of: str,
    shot_type: str = "all",
    prior_attempts: float = 100,
) -> dict:
    if prior_attempts <= 0:
        raise ValueError("Shrinkage strength must be positive")
    cutoff = utc(as_of)

    def index(rows):
        result = {}
        for row in rows:
            if row.shot_type != shot_type or utc(row.available_at) > cutoff:
                continue
            if row.zone in result:
                raise ValueError(
                    "Provide one aggregate per zone and shot type; do not sum overlapping snapshots"
                )
            result[row.zone] = row
        return result

    a, d, baseline = index(offense), index(defense), index(league)
    common = sorted(a.keys() & d.keys() & baseline.keys())
    all_total = sum(row.attempts for row in a.values())
    defense_total = sum(row.attempts for row in d.values())
    league_total = sum(row.attempts for row in baseline.values())
    results = []
    for zone in common:
        base = baseline[zone]
        if not base.attempts or not league_total or not defense_total:
            continue
        reference_share = base.attempts / league_total
        reference_pct = base.made / base.attempts
        allowed_share = (d[zone].attempts + prior_attempts * reference_share) / (
            defense_total + prior_attempts
        )
        results.append(
            {
                "zone": zone,
                "player_attempt_share": a[zone].attempts / all_total if all_total else 0,
                "opponent_attempt_share": d[zone].attempts / defense_total,
                "shrunk_opponent_share": allowed_share,
                "league_attempt_share": reference_share,
                "frequency_ratio": allowed_share / reference_share,
                "player_fg_pct": a[zone].made / a[zone].attempts if a[zone].attempts else None,
                "shrunk_opponent_fg_pct": (d[zone].made + prior_attempts * reference_pct)
                / (d[zone].attempts + prior_attempts),
                "player_attempts": a[zone].attempts,
                "opponent_attempts": d[zone].attempts,
            }
        )
    return {
        "shot_type": shot_type,
        "zones": results,
        "player_attempt_coverage": sum(a[z].attempts for z in common) / all_total if all_total else 0,
        "projection_adjustment_applied": False,
        "limitations": [
            "Descriptive fit, not an estimated causal defensive effect.",
            "Opponent strength, lineup and pace adjustment must be learned and validated before changing projections.",
            "Separate zone and catch-and-shoot totals cannot establish their intersection.",
        ],
    }
