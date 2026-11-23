"""Capture a single bookmaker’s standard full-game player markets."""

import json
import os
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from .domain import Market, utc
from .nba import canonical_name
# Import the archive adapters after .nba has located the archive root.
from matchups import TORONTO
from player_identity import match_players

MARKETS = {
    "player_points": "points",
    "player_assists": "assists",
    "player_rebounds": "rebounds",
    "player_threes": "threes",
}


def matches(event, game):
    if (
        event.get("sport_key") != "basketball_nba"
        or abs((utc(event["commence_time"]) - utc(game["startsAt"])).total_seconds()) > 1800
    ):
        return False
    for side in ("home", "away"):
        team = game[side]
        possible = {
            canonical_name(team["name"]),
            canonical_name(team["abbreviation"] + " " + team["nickname"]),
        }
        if team["abbreviation"] == "LAC":
            possible.update(("laclippers", "losangelesclippers"))
        if canonical_name(event[side + "_team"]) not in possible:
            return False
    return True


def parse_board(event, game, book_key, received):
    if not event.get("id") or not matches(event, game):
        raise ValueError("Sportsbook event does not match NBA game")
    clubs = [
        {
            "team": game[s],
            "players": [
                {"id": pid, "name": name} for pid, name in game["rosters"][game[s]["id"]].items()
            ],
        }
        for s in ("home", "away")
    ]
    books = [b for b in event["bookmakers"] if b["key"] == book_key]
    if len(books) > 1:
        raise ValueError("Duplicate sportsbook snapshot")
    rows, skipped = [], 0
    for group in books[0]["markets"] if books else []:
        stat = MARKETS.get(group["key"])
        if not stat:
            continue
        stamp = group["last_update"]
        if utc(stamp) > utc(received):
            raise ValueError("Sportsbook update is in the future")
        pairs = defaultdict(dict)
        for outcome in group["outcomes"]:
            side = outcome.get("name", "").lower()
            if side not in ("over", "under") or not outcome.get("description"):
                skipped += 1
                continue
            key = (outcome["description"], float(outcome["point"]))
            if side in pairs[key]:
                raise ValueError("Duplicate outcome within an O/U market")
            pairs[key][side] = float(outcome["price"])
        for (name, line), sides in pairs.items():
            person = match_players([{"name": name}], clubs)[0]
            if set(sides) != {"under", "over"} or person["identityStatus"] != "verified":
                skipped += 1
                continue
            pid = person["playerId"]
            mid = f"oddsapi:{book_key}:{game['id']}:{pid}:{stat}"
            rows.append(
                asdict(
                    Market(
                        mid,
                        game["id"],
                        pid,
                        person["name"],
                        str(person["teamId"]),
                        book_key,
                        stat,
                        line,
                        sides["over"],
                        sides["under"],
                        stamp,
                        game["startsAt"],
                        "The Odds API",
                    )
                )
            )
    if len(rows) != len({r["id"] for r in rows}):
        raise ValueError("Provider returned multiple standard lines for one player and stat")
    return rows, skipped


def provider_key():
    key = os.environ.get("THE_ODDS_API_KEY")
    if key:
        return key
    path = os.environ.get("NBA_ODDS_ENV_PATH")
    if path:
        try:
            for line in Path(path).read_text().splitlines():
                name, _, value = line.partition("=")
                if name.strip() == "THE_ODDS_API_KEY" and value.strip():
                    return value.strip().strip("\"'")
        except OSError:
            raise ValueError("Could not read the configured NBA_ODDS_ENV_PATH") from None
    raise ValueError("Configure THE_ODDS_API_KEY or NBA_ODDS_ENV_PATH for sportsbook capture")


def fetch(path, params):
    key = provider_key()
    url = (
        "https://api.the-odds-api.com/v4/sports/basketball_nba/"
        + path
        + "?"
        + urlencode(dict(params, apiKey=key))
    )
    try:
        with urlopen(url, timeout=12) as response:
            return json.load(response)
    except HTTPError as error:
        raise ValueError(f"Odds provider returned HTTP {error.code}") from None
    except (URLError, TimeoutError):
        raise ValueError("Odds provider is unreachable") from None


def sync_odds(store, day, book, request=fetch):
    book = book.strip().lower()
    if not book or "," in book:
        raise ValueError("Choose one sportsbook per capture")
    if book == "fanduel":
        from .bookfeeds import sync_fanline

        return sync_fanline(store, day)
    now = datetime.now(UTC)
    games = [
        g
        for _, _, g in store.nba_snapshots(now)
        if g["status"] == 1
        and utc(g["startsAt"]) > now
        and utc(g["startsAt"]).astimezone(TORONTO).date() == day
    ]
    if not games:
        raise ValueError("No upcoming games on this NBA slate. Sync the schedule first.")
    events = request("events", {})
    report = {"markets": 0, "skipped": 0, "games": 0, "unmatched_games": [], "started_games": []}
    for game in games:
        found = [e for e in events if matches(e, game)]
        if len(found) != 1:
            report["unmatched_games"].append(game["id"])
            continue
        if datetime.now(UTC) >= min(utc(game["startsAt"]), utc(found[0]["commence_time"])):
            report["started_games"].append(game["id"])
            continue
        event = request(
            f"events/{found[0]['id']}/odds",
            {"markets": ",".join(MARKETS), "bookmakers": book, "oddsFormat": "decimal"},
        )
        if event.get("id") != found[0]["id"]:
            raise ValueError("Provider returned a different event")
        received = datetime.now(UTC).isoformat()
        if utc(received) >= min(utc(game["startsAt"]), utc(event["commence_time"])):
            report["started_games"].append(game["id"])
            continue
        rows, skipped = parse_board(event, game, book, received)
        store.save_board(game["id"], book, received, rows)
        report["games"] += 1
        report["markets"] += len(rows)
        report["skipped"] += skipped
    return report
