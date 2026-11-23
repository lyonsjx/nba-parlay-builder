"""Standard full-game FanDuel markets from the dedicated FanLine Wire NBA board."""

import json
import os
import re
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
from gzip import GzipFile
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .domain import Market, utc
from .odds import TORONTO, match_players, matches

# isort: split
# .odds locates the archive before importing its pure price converter.
from points import decimal_odds

SOURCE = "FanLine Wire (FanDuel NJ)"
FEED = "https://api.fanlinewire.com/v1/nj/markets?league=nba"
CONTRACTS = {
    "TOTAL_POINTS_+_ASSISTS": ("Pts + Ast", "points_assists"),
    "TOTAL_POINTS_+_REBOUNDS": ("Pts + Reb", "points_rebounds"),
    "TOTAL_REBOUNDS_+_ASSISTS": ("Reb + Ast", "rebounds_assists"),
    "TOTAL_POINTS_+_REB_+_AST": ("Pts + Reb + Ast", "points_rebounds_assists"),
    "TOTAL_POINTS": ("Points", "points"),
    "TOTAL_REBOUNDS": ("Rebounds", "rebounds"),
    "TOTAL_ASSISTS": ("Assists", "assists"),
    "TOTAL_MADE_3_POINT_FIELD_GOALS": ("Made Threes", "threes"),
}


def fanline_key():
    name = "FANLINEWIRE_API_KEY"
    if os.environ.get(name):
        return os.environ[name]
    path = Path.home() / ".config/courtside-preview/bookfeeds.env"
    try:
        for line in path.read_text().splitlines():
            variable, sep, value = line.partition("=")
            if sep and variable == name:
                return value.strip()
    except OSError:
        pass
    return None


def read_board():
    key = fanline_key()
    if not key:
        raise ValueError("FanLine Wire is not configured")
    req = Request(
        FEED,
        headers={
            "X-API-Key": key,
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "User-Agent": "Courtside/1.0 (NBA odds research)",
        },
    )
    try:
        with urlopen(req, timeout=25) as response:
            stream = (
                GzipFile(fileobj=response)
                if response.headers.get("Content-Encoding") == "gzip"
                else response
            )
            raw = stream.read(64_000_001)
        if len(raw) > 64_000_000:
            raise ValueError("FanLine Wire board exceeded the size limit")
        return json.loads(raw)
    except HTTPError as exc:
        raise ValueError(f"FanLine Wire returned HTTP {exc.code}") from None
    except (OSError, EOFError, HTTPException, UnicodeError, json.JSONDecodeError):
        raise ValueError("FanLine Wire did not return a complete board") from None


def wire_rows(markets, game, received):
    clubs = [
        {
            "team": game[side],
            "players": [
                {"id": pid, "name": name}
                for pid, name in game["rosters"][game[side]["id"]].items()
            ],
        }
        for side in ("home", "away")
    ]
    offers = defaultdict(list)
    for m in markets:
        if (m.get("category"), m.get("period"), m.get("status")) != (
            "player_prop",
            "game",
            "OPEN",
        ):
            continue
        if m.get("inplay") is not False:
            continue
        kind = re.fullmatch(r"PLAYER_[A-Z]+_(.+)", m.get("market_type") or "")
        contract = CONTRACTS.get(kind[1]) if kind else None
        name, sep, label = (m.get("market_name") or "").rpartition(" - ")
        if not contract or not sep or label != contract[0]:
            continue
        person = match_players([{"name": name}], clubs)[0]
        if person["identityStatus"] != "verified":
            continue
        runners = m.get("selections") or []
        if len(runners) != 2 or any(s.get("status") != "ACTIVE" for s in runners):
            continue
        sides = {s.get("name"): s for s in runners}
        try:
            over, under = sides[name + " Over"], sides[name + " Under"]
            line = float(over["handicap"])
            if (
                any(isinstance(s["handicap"], bool) for s in (over, under))
                or line != float(under["handicap"])
                or not over.get("selection_id")
                or not under.get("selection_id")
                or str(over["selection_id"]) == str(under["selection_id"])
                or not m.get("market_id")
                or not m.get("updated_at")
                or utc(m["updated_at"]) > utc(received)
            ):
                continue
            pid, stat = person["playerId"], contract[1]
            market = Market(
                f"wire:{game['id']}:{pid}:{stat}",
                game["id"],
                pid,
                person["name"],
                str(person["teamId"]),
                "fanduel",
                stat,
                line,
                decimal_odds(over["american"]),
                decimal_odds(under["american"]),
                m["updated_at"],
                game["startsAt"],
                SOURCE,
            )
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
        offers[market.id].append(asdict(market))
    return [rows[0] for rows in offers.values() if len(rows) == 1]


def matched_wire_boards(data, games, received):
    if (
        not isinstance(data, dict)
        or data.get("ok") is not True
        or data.get("state") != "nj"
        or type(data.get("sequence")) is not int
        or data["sequence"] < 0
        or not isinstance(data.get("markets"), list)
    ):
        raise ValueError("FanLine Wire returned an incomplete board")
    fixtures = defaultdict(list)
    for m in data["markets"]:
        if m.get("league") == "nba" and m.get("event_id"):
            fixtures[str(m["event_id"])].append(m)
    for game in games:
        if game["status"] != 1 or utc(game["startsAt"]) <= utc(received):
            continue
        matched = []
        for rows in fixtures.values():
            events = {
                (m.get("home_team"), m.get("away_team"), m.get("start_time"))
                for m in rows
            }
            if len(events) != 1:
                continue
            home, away, start = events.pop()
            if not home or not away or not start or utc(start) <= utc(received):
                continue
            if matches(
                {
                    "sport_key": "basketball_nba",
                    "home_team": home,
                    "away_team": away,
                    "commence_time": start,
                },
                game,
            ):
                matched.append(rows)
        if len(matched) == 1 and all(m.get("inplay") is False for m in matched[0]):
            yield game["id"], wire_rows(matched[0], game, received)


def sync_fanline(store, day=None):
    if store.status()["data_kind"] != "observed":
        raise ValueError("Load an observed NBA slate before refreshing FanDuel")
    started = datetime.now(UTC)
    day = day or started.astimezone(TORONTO).date()

    def upcoming(now):
        return [
            g
            for _, _, g in store.nba_snapshots(now)
            if g["status"] == 1
            and utc(g["startsAt"]) > now
            and utc(g["startsAt"]).astimezone(TORONTO).date() == day
        ]

    boards = {}
    games = upcoming(started)
    received = started
    if games:
        data = read_board()
        received = datetime.now(UTC)
        games = upcoming(received)
        boards = dict(matched_wire_boards(data, games, received))
        upcoming_ids = {g["id"] for g in games}
        previous = {
            m.id: m
            for m in store.board_markets(received)
            if m.source == SOURCE and m.game_id in upcoming_ids
        }
        for rows in boards.values():
            for row in rows:
                prior = previous.get(row["id"])
                if prior and utc(row["observed_at"]) < utc(prior.observed_at):
                    raise ValueError(
                        "FanLine Wire returned an older update for an existing market"
                    )
        withdrawals = {
            m.game_id: [] for m in previous.values() if m.game_id not in boards
        }
        store.save_boards(
            "fanduel", received, {**withdrawals, **boards}, started=started
        )
    return {
        "received": received.isoformat(),
        "games": len(boards),
        "upcoming": len(games),
        "markets": sum(map(len, boards.values())),
    }
