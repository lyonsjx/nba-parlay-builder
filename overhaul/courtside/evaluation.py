"""Frozen pregame predictions and game-clustered evaluation.

This reports evidence; it never automatically promotes a model or treats a favorable
small sample as proof of betting value.
"""

from __future__ import annotations

from dataclasses import dataclass
from random import Random
from statistics import mean

from .domain import finite, utc


@dataclass(frozen=True)
class GradedPrediction:
    selection_id: str
    game_id: str
    model_version: str
    forecast_at: str
    training_cutoff: str
    starts_at: str
    p_win: float
    p_push: float
    result: int  # 1 win, 0 push, -1 loss
    net_return: float | None = None  # Only from an actual archived quote/settlement.
    selected: bool = False

    def __post_init__(self):
        if not self.selection_id or not self.game_id or not self.model_version:
            raise ValueError("Prediction identity is required")
        if not utc(self.training_cutoff) <= utc(self.forecast_at) < utc(self.starts_at):
            raise ValueError("Training and prediction must precede the game")
        if finite(self.p_win, "win probability") + finite(self.p_push, "push probability") > 1:
            raise ValueError("Probabilities must sum to at most one")
        if self.result not in (-1, 0, 1):
            raise ValueError("Invalid settled outcome")
        if self.net_return is not None:
            finite(self.net_return, "net return", -1)


def evaluate(records: list[GradedPrediction], *, bootstrap_samples: int = 1000, seed: int = 23) -> dict:
    if not records:
        return {"status": "no_graded_predictions", "automatic_promotion": False}
    versions = {row.model_version for row in records}
    if len(versions) != 1:
        raise ValueError("Evaluate model versions separately on matched cohorts")
    if bootstrap_samples < 100:
        raise ValueError("At least 100 bootstrap resamples are needed")
    # Multiple snapshots of the same selection are not independent trials.
    unique = {}
    for row in sorted(records, key=lambda x: utc(x.forecast_at)):
        key = (row.game_id, row.selection_id)
        previous = unique.get(key)
        if previous and previous.result != row.result:
            raise ValueError("Conflicting outcomes for one selection")
        unique.setdefault(key, row)
    rows = list(unique.values())
    groups = {}
    for row in rows:
        groups.setdefault(row.game_id, []).append(row)

    def score(row):
        probabilities = [row.p_win, row.p_push, 1 - row.p_win - row.p_push]
        index = {1: 0, 0: 1, -1: 2}[row.result]
        return sum((value - (i == index)) ** 2 for i, value in enumerate(probabilities))

    rng = Random(seed)
    group_list = list(groups.values())
    boot = []
    for _ in range(bootstrap_samples):
        sample = [row for group in rng.choices(group_list, k=len(group_list)) for row in group]
        boot.append(mean(score(row) for row in sample))
    boot.sort()
    bins = []
    decisive = [row for row in rows if row.result != 0 and row.p_push < 1]
    for lower in range(0, 100, 10):
        bucket = [
            row
            for row in decisive
            if lower / 100 <= row.p_win / (1 - row.p_push) <= (lower + 10) / 100
            and (lower == 0 or row.p_win / (1 - row.p_push) > lower / 100)
        ]
        if bucket:
            bins.append(
                {
                    "from": lower / 100,
                    "to": (lower + 10) / 100,
                    "count": len(bucket),
                    "predicted": mean(row.p_win / (1 - row.p_push) for row in bucket),
                    "observed": mean(row.result == 1 for row in bucket),
                }
            )
    priced = [row.net_return for row in rows if row.net_return is not None]
    selected = [row for row in rows if row.selected]
    return {
        "status": "evaluated_not_promoted",
        "model_version": next(iter(versions)),
        "predictions": len(rows),
        "games": len(groups),
        "duplicates_ignored": len(records) - len(rows),
        "multiclass_brier": mean(score(row) for row in rows),
        "brier_game_cluster_interval_95": [
            boot[int(0.025 * bootstrap_samples)],
            boot[min(bootstrap_samples - 1, int(0.975 * bootstrap_samples))],
        ],
        "selected_multiclass_brier": mean(score(row) for row in selected) if selected else None,
        "conditional_calibration_bins": bins,
        "actual_quote_roi": mean(priced) if priced else None,
        "priced_observations": len(priced),
        "automatic_promotion": False,
        "limitations": [
            "Brier score uses three outcomes (win, push, loss); it is not directly comparable to a binary score.",
            "Cluster resampling addresses repeated selections within a game, not all dependence across dates or players.",
            "Missing historical quotes prevent profitability conclusions; ungraded outcomes must be excluded upstream.",
        ],
    }
