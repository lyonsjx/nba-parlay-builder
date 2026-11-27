from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from math import isfinite
from typing import Literal

Side = Literal["over", "under"]
STATS = ("points", "rebounds", "assists", "threes")


COMBOS = {
    "points_assists": ("points", "assists"),
    "points_rebounds": ("points", "rebounds"),
    "rebounds_assists": ("rebounds", "assists"),
    "points_rebounds_assists": ("points", "rebounds", "assists"),
}


def utc(value: str | datetime) -> datetime:
    value = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    if value.tzinfo is None:
        raise ValueError("Timestamps must include a timezone")
    return value.astimezone(timezone.utc)


def finite(value: float, name: str, minimum: float = 0) -> float:
    value = float(value)
    if not isfinite(value) or value < minimum:
        raise ValueError(f"Invalid {name}")
    return value


@dataclass(frozen=True)
class Market:
    id: str
    game_id: str
    player_id: str
    player_name: str
    team_id: str
    book: str
    stat: str
    line: float
    over_odds: float
    under_odds: float
    observed_at: str
    starts_at: str
    source: str
    confirmed_at: str | None = None

    @property
    def price_time(self):
        return utc(self.confirmed_at or self.observed_at)

    def __post_init__(self):
        if self.stat not in STATS and self.stat not in COMBOS:
            raise ValueError(f"Unsupported stat: {self.stat}")
        for key in ("id", "game_id", "player_id", "player_name", "team_id", "book", "source"):
            if not getattr(self, key):
                raise ValueError(f"Missing {key}")
        finite(self.line, "line")
        if self.line * 2 != int(self.line * 2):
            raise ValueError("Only whole and half-unit lines are supported")
        for value in (self.over_odds, self.under_odds):
            if finite(value, "decimal odds", 1) <= 1:
                raise ValueError("Decimal odds must exceed one")
        if self.price_time < utc(self.observed_at) or (self.confirmed_at and self.price_time >= utc(self.starts_at)):
            raise ValueError("Invalid pregame price confirmation")
        utc(self.starts_at)

    def odds(self, side: Side) -> float:
        if side not in ("over", "under"):
            raise ValueError("Invalid side")
        return self.over_odds if side == "over" else self.under_odds


@dataclass(frozen=True)
class Leg:
    market: Market
    side: Side

    def __post_init__(self):
        self.market.odds(self.side)

    @property
    def key(self) -> str:
        # Provider market IDs can survive a line move. Quotes must bind the full selection.
        return json.dumps(
            [
                self.market.id,
                self.market.game_id,
                self.market.player_id,
                self.market.book,
                self.market.stat,
                float(self.market.line),
                self.side,
            ],
            separators=(",", ":"),
        )


@dataclass(frozen=True)
class PairQuote:
    id: str
    book: str
    leg_keys: tuple[str, str]
    decimal_odds: float
    observed_at: str
    expires_at: str
    source: str
    # Explicit settlement contract: if one leg pushes, remaining leg uses this quote's price.
    remaining_leg_odds: dict[str, float] = field(default_factory=dict)

    def __post_init__(self):
        if len(self.leg_keys) != 2 or len(set(self.leg_keys)) != 2:
            raise ValueError("A slice quote must contain two distinct exact selections")
        if not self.id or not self.book or not self.source:
            raise ValueError("Quotes need identity, sportsbook and provenance")
        if finite(self.decimal_odds, "pair odds", 1) <= 1:
            raise ValueError("Pair odds must exceed one")
        if utc(self.expires_at) <= utc(self.observed_at):
            raise ValueError("Quote expiration must follow observation")
        if not set(self.remaining_leg_odds).issubset(self.leg_keys):
            raise ValueError("Unknown remaining-leg selection")
        for value in self.remaining_leg_odds.values():
            if finite(value, "remaining leg odds", 1) <= 1:
                raise ValueError("Remaining leg odds must exceed one")


@dataclass(frozen=True)
class GameLog:
    game_id: str
    player_id: str
    team_id: str
    played_at: str
    available_at: str
    minutes: float
    two_made: int
    two_attempts: int
    three_made: int
    three_attempts: int
    ft_made: int
    ft_attempts: int
    rebounds: int
    assists: int
    teammate_status: dict[str, str] = field(default_factory=dict)
    early_exit_ids: tuple[str, ...] = ()
    touches: float | None = None
    potential_assists: float | None = None
    rebound_chances: float | None = None
    source: str = ""

    def __post_init__(self):
        if not self.source or not self.game_id or not self.player_id or not self.team_id:
            raise ValueError("Game logs require identifiers and provenance")
        if finite(self.minutes, "minutes") <= 0 or self.minutes > 80:
            raise ValueError("DNPs are availability observations, not zero-minute game logs")
        for name in (
            "two_made",
            "two_attempts",
            "three_made",
            "three_attempts",
            "ft_made",
            "ft_attempts",
            "rebounds",
            "assists",
        ):
            value = finite(getattr(self, name), name)
            if value != int(value):
                raise ValueError("Box-score counts must be integers")
        for made, attempts in (
            (self.two_made, self.two_attempts),
            (self.three_made, self.three_attempts),
            (self.ft_made, self.ft_attempts),
        ):
            if made > attempts:
                raise ValueError("Makes cannot exceed attempts")
        for value in (self.touches, self.potential_assists, self.rebound_chances):
            if value is not None:
                finite(value, "tracking observation")
        if any(
            status not in ("played", "out", "dnp", "unknown") for status in self.teammate_status.values()
        ):
            raise ValueError("Unknown teammate status")
        if utc(self.available_at) < utc(self.played_at):
            raise ValueError("Final statistics cannot be available before the game")

    @property
    def points(self) -> int:
        return 2 * self.two_made + 3 * self.three_made + self.ft_made

    @property
    def threes(self) -> int:
        return self.three_made


@dataclass(frozen=True)
class Scenario:
    player_id: str
    team_id: str
    absent_teammates: tuple[str, ...] = ()
    projected_minutes: float | None = None
    minutes_sd: float = 3.0

    def __post_init__(self):
        if self.player_id in self.absent_teammates:
            raise ValueError("The examined player cannot also be an absent teammate")
        if len(set(self.absent_teammates)) != len(self.absent_teammates):
            raise ValueError("Duplicate absent teammate")
        if (
            self.projected_minutes is not None
            and not 0 < finite(self.projected_minutes, "minutes") <= 48
        ):
            raise ValueError("Projected regulation minutes must be in (0, 48]")
        finite(self.minutes_sd, "minutes standard deviation")


@dataclass
class Projection:
    player_id: str
    game_id: str
    as_of: str
    model_version: str
    draws: list[dict[str, float]]
    evidence: dict
    # No built-in candidate is approved for wager recommendations.
    validation_id: str | None = None

    def __post_init__(self):
        utc(self.as_of)
        if not self.player_id or not self.game_id or not self.model_version or not self.draws:
            raise ValueError("Projection identity and joint simulation outcomes are required")
        for row in self.draws:
            for stat in STATS:
                value = finite(row[stat], f"projected {stat}")
                if value != int(value):
                    raise ValueError("Player-stat draws must be integer counts")
            if row["points"] < 3 * row["threes"]:
                raise ValueError("Projected points cannot be below points from made threes")
        finite(self.evidence.get("effective_games", 0), "effective historical games")


def serialize(value):
    return asdict(value)
