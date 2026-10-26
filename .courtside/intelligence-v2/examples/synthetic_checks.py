#!/usr/bin/env python3
"""Deterministic teaching fixtures; no network, files, real NBA data, or model training."""
from __future__ import annotations

import itertools
import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    provider: str
    event_id: str
    athlete: str
    slate: str
    revision: int
    published: int
    ingested: int
    status: str

    @property
    def available(self) -> int:
        return max(self.published, self.ingested)


def ingest(store: dict, event: Event) -> None:
    key = (event.provider, event.event_id)
    if key in store and store[key] != event:
        raise ValueError("Conflicting payload for immutable event identity")
    store[key] = event


def as_of(store: dict, provider: str, athlete: str, slate: str, cutoff: int) -> Event | None:
    candidates = [e for e in store.values()
                  if (e.provider, e.athlete, e.slate) == (provider, athlete, slate)
                  and e.available <= cutoff]
    # This fixture assumes source revision precedence. Real providers need an inspected contract.
    if not candidates:
        return None
    return max(candidates, key=lambda e: (e.revision, e.published, e.event_id))


def assert_available(prediction_cutoff: int, feature_availability: dict[str, int]) -> None:
    late = [name for name, available in feature_availability.items() if available > prediction_cutoff]
    if late:
        raise ValueError(f"Unavailable features at prediction time: {sorted(late)}")


def assert_disjoint_outcomes(train: list[str], evaluation: list[str]) -> None:
    if set(train) & set(evaluation):
        raise ValueError("Same outcome appears in training and evaluation")


@dataclass(frozen=True)
class Athlete:
    identity: str
    position: str
    cost: int
    projection: int
    eligible: bool = True


ROSTER = [Athlete("A", "G", 8, 15), Athlete("B", "G", 6, 11),
          Athlete("C", "F", 7, 14), Athlete("D", "F", 5, 9), Athlete("E", "C", 4, 8)]


def feasible(roster: tuple[Athlete, ...], budget: int, excluded: frozenset[str] = frozenset()) -> bool:
    return (len(roster) == 3 and len({p.identity for p in roster}) == 3
            and all(p.eligible and p.identity not in excluded for p in roster)
            and sum(p.cost for p in roster) <= budget
            and {"G", "F"}.issubset({p.position for p in roster}))


def solve(budget: int, excluded: frozenset[str] = frozenset()) -> dict:
    candidates = [r for r in itertools.combinations(ROSTER, 3) if feasible(r, budget, excluded)]
    if not candidates:
        return {"status": "INFEASIBLE", "method": "exhaustive enumeration", "roster": None}
    best = max(candidates, key=lambda r: sum(p.projection for p in r))
    return {"status": "OPTIMAL", "method": "exhaustive enumeration",
            "roster": "".join(p.identity for p in best),
            "cost": sum(p.cost for p in best), "objective": sum(p.projection for p in best)}


class Selection:
    def __init__(self) -> None:
        self.generation = 0
        self.player = None
        self.result = None

    def select(self, player: str) -> int:
        self.generation += 1
        self.player = player
        self.result = None
        return self.generation

    def commit(self, generation: int, player: str, value: float) -> bool:
        if generation != self.generation or player != self.player:
            return False
        self.result = value
        return True


def authorized_read(actor: str, lineup: dict) -> dict:
    if actor != lineup["owner"]:
        raise PermissionError("Access denied")
    return {"id": lineup["id"], "players": lineup["players"]}


def run_checks() -> dict:
    store = {}
    events = [Event("p", "e1", "x", "s", 1, 1700, 1701, "QUESTIONABLE"),
              Event("p", "e2", "x", "s", 2, 1800, 1802, "OUT"),
              Event("p", "e3", "x", "s", 1, 1730, 1805, "QUESTIONABLE"),
              Event("p", "e4", "x", "s", 3, 1804, 1806, "AVAILABLE")]
    for event in events:
        ingest(store, event)
    ingest(store, events[1])
    assert len(store) == 4
    assert as_of(store, "p", "x", "s", 1801).status == "QUESTIONABLE"
    assert as_of(store, "p", "x", "s", 1803).status == "OUT"
    assert as_of(store, "p", "x", "s", 1805).status == "OUT"
    assert as_of(store, "p", "x", "s", 1807).status == "AVAILABLE"
    assert as_of(store, "other", "x", "s", 1807) is None
    assert_available(1500, {"recent_mean": 1400, "injury_snapshot": 1450})
    try:
        assert_available(1500, {"actual_minutes_revision": 2342})
    except ValueError:
        pass
    else:
        raise AssertionError("Leakage guard accepted a future feature")
    try:
        assert_disjoint_outcomes(["game1", "game2"], ["game2", "game3"])
    except ValueError:
        pass
    else:
        raise AssertionError("Split guard accepted outcome overlap")
    assert solve(18)["roster"] == "BCD"
    assert solve(18)["objective"] == 34
    assert solve(18, frozenset({"B"}))["roster"] == "ADE"
    assert solve(14)["status"] == "INFEASIBLE"
    selection = Selection()
    old = selection.select("A")
    new = selection.select("B")
    assert selection.commit(new, "B", 0.0)  # Zero is a valid result.
    assert not selection.commit(old, "A", 27.0)
    assert selection.player == "B" and selection.result == 0.0
    assert authorized_read("A", {"id": "l1", "owner": "A", "players": ["X"]})["id"] == "l1"
    try:
        authorized_read("A", {"id": "l2", "owner": "B", "players": ["Y"]})
    except PermissionError:
        pass
    else:
        raise AssertionError("Cross-account read was accepted")
    return {"status": "PASS", "fixture_only": True,
            "checks": ["idempotent ingestion", "historical availability", "late revision ordering",
                       "provider identity", "future-feature rejection", "shared-outcome rejection",
                       "enumerated optimum", "injury exclusion", "infeasibility",
                       "late-response rejection", "zero preservation", "account isolation"],
            "toy_optimum": solve(18)}


if __name__ == "__main__":
    print(json.dumps(run_checks(), indent=2))
