"""Boundary adapters. Canonical IDs and explicit absence evidence are mandatory."""

from __future__ import annotations

import re

from .domain import GameLog, Market, utc
from .pricing import american_to_decimal


def nba_game_log(
    row: dict,
    *,
    available_at: str,
    team_id: str,
    player_id: str,
    teammate_status: dict | None = None,
    source: str = "NBA game log",
) -> GameLog:
    """Normalize an NBA traditional player-game row. Missing rows never mean 'out'."""
    minutes = row["MIN"]
    if isinstance(minutes, str) and minutes.startswith("PT"):
        duration = re.fullmatch(r"PT(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", minutes)
        if not duration or not any(duration.groups()):
            raise ValueError("Invalid NBA minutes duration")
        minutes = float(duration[1] or 0) + float(duration[2] or 0) / 60
    elif isinstance(minutes, str) and ":" in minutes:
        minutes, seconds = minutes.split(":", 1)
        minutes = float(minutes) + float(seconds) / 60
    else:
        minutes = float(minutes)
    # Require a timezone-aware game start from the schedule; GAME_DATE alone is insufficient.
    played_at = row["STARTS_AT"]
    utc(played_at)
    result = GameLog(
        game_id=str(row["GAME_ID"]),
        player_id=player_id,
        team_id=team_id,
        played_at=played_at,
        available_at=available_at,
        minutes=minutes,
        two_made=int(row["FGM"]) - int(row["FG3M"]),
        two_attempts=int(row["FGA"]) - int(row["FG3A"]),
        three_made=int(row["FG3M"]),
        three_attempts=int(row["FG3A"]),
        ft_made=int(row["FTM"]),
        ft_attempts=int(row["FTA"]),
        rebounds=int(row["REB"]),
        assists=int(row["AST"]),
        teammate_status=teammate_status or {},
        source=source,
    )
    if result.points != int(row["PTS"]):
        raise ValueError("NBA scoring components do not match points; quarantine the row")
    return result


def two_sided_market(over: dict, under: dict, *, odds_format: str = "decimal") -> Market:
    """Join only opposing sides of one identical, contemporaneous sportsbook market."""
    common = (
        "id",
        "game_id",
        "player_id",
        "player_name",
        "team_id",
        "book",
        "stat",
        "line",
        "observed_at",
        "starts_at",
        "source",
    )
    if over.get("side") != "over" or under.get("side") != "under":
        raise ValueError("Expected complementary over and under offers")
    if any(over.get(key) != under.get(key) for key in common):
        raise ValueError("Opposite sides must match identity, line, book and snapshot")
    if odds_format not in ("decimal", "american"):
        raise ValueError("Unsupported odds format")
    convert = american_to_decimal if odds_format == "american" else float
    return Market(
        **{key: over[key] for key in common},
        over_odds=convert(over["odds"]),
        under_odds=convert(under["odds"]),
    )
