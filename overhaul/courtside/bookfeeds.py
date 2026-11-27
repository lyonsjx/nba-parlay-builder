"""Full-game FanDuel markets from the dedicated FanLine Wire NBA board."""

import json
import os
import re
from collections import defaultdict
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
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
            "Cache-Control": "no-cache",
            "Accept-Encoding": "gzip",
            "User-Agent": "Courtside/1.0 (NBA odds research)",
        },
    )
    try:
        with urlopen(req, timeout=25) as response:
            date = response.headers.get("Date")
            if (int(response.headers.get("Age", 0)) > 60 or
                    (date and abs((datetime.now(UTC) - parsedate_to_datetime(date)).total_seconds()) > 120)):
                raise ValueError("FanLine Wire returned a cached board")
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
        if exc.code in (401, 403, 429):
            retry = exc.headers.get("Retry-After", "")
            now = datetime.now(UTC)
            try:
                delay = int(retry) if retry.isdecimal() else (parsedate_to_datetime(retry) - now).total_seconds()
            except (TypeError, ValueError, OverflowError):
                delay = 3600
            raise FeedPaused(f"FanLine Wire returned HTTP {exc.code}", now + timedelta(seconds=max(60, delay))) from None
        raise ValueError(f"FanLine Wire returned HTTP {exc.code}") from None
    except (OSError, EOFError, HTTPException, UnicodeError, json.JSONDecodeError):
        raise ValueError("FanLine Wire did not return a complete board") from None


MILESTONE_TYPES = {
    "points": "TO_SCORE_{}+_POINTS",
    "rebounds": "TO_RECORD_{}+_REBOUNDS",
    "assists": "TO_RECORD_{}+_ASSISTS",
    "threes": "{}+_MADE_THREES",
}


def milestone_rows(market, game, clubs, received):
    label = re.fullmatch(r"([1-9][0-9]{0,2})\+ (Points|Rebounds|Assists|Threes)", market.get("market_name") or "")
    if not label or not market.get("market_id"):
        return
    threshold, stat = int(label[1]), label[2].lower()
    if market.get("market_type") != MILESTONE_TYPES[stat].format(threshold):
        return
    stamp = market.get("updated_at")
    try:
        if not isinstance(stamp, str) or utc(stamp) > utc(received):
            return
    except (TypeError, ValueError):
        return
    runners = [s for s in market.get("selections") or []
               if s.get("status") == "ACTIVE" and s.get("name") and s.get("selection_id")]
    for person in match_players(runners, clubs):
        if person["identityStatus"] != "verified":
            continue
        try:
            price = decimal_odds(person["american"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        pid = person["playerId"]
        yield {
            "id": f"wire:{game['id']}:{pid}:{stat}:{threshold}+",
            "game_id": game["id"], "team_id": str(person["teamId"]), "player_id": pid,
            "player_name": person["name"], "stat": stat, "threshold": threshold, "line": threshold - 0.5,
            "book": "fanduel", "over_odds": price, "observed_at": stamp, "starts_at": game["startsAt"],
            "source": SOURCE, "market_id": str(market["market_id"]), "selection_id": str(person["selection_id"]),
        }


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
        if not kind:
            for row in milestone_rows(m, game, clubs, received):
                offers[row["id"]].append(row)
            continue
        contract = CONTRACTS.get(kind[1])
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


class FeedPaused(ValueError):
    def __init__(self, message, until):
        super().__init__(message)
        self.until = until


def reserve_request(store, now, purpose):
    # Count attempts before HTTP, including failures and requests made by the CLI.
    limits = {"slate": 70, "close": 90, "manual": 95}
    limit = limits[purpose]
    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT value FROM metadata WHERE key='wire_usage'").fetchone()
        usage = json.loads(row[0]) if row else {}
        day = now.date().isoformat()
        count = usage.get("count", 0) if usage.get("day") == day else 0
        if not row:
            # Include successful captures made today by versions before the meter.
            count, = db.execute("SELECT count(DISTINCT received) FROM boards "
                                "WHERE book='fanduel' AND received>=? AND received<=?",
                                (day, now.isoformat())).fetchone()
        if count >= limit:
            raise ValueError("FanLine Wire daily request budget reached for " + purpose)
        if usage.get("retry_at") and now < utc(usage["retry_at"]):
            raise ValueError("FanLine Wire is waiting before retrying")
        gap = timedelta(minutes=10 if purpose == "slate" else 1)
        if usage.get("attempt") and now - utc(usage["attempt"]) < gap:
            if purpose != "manual":
                return False
            raise ValueError("FanDuel was just checked. Try again in a minute.")
        usage = {"day": day, "count": count + 1, "attempt": now.isoformat()}
        db.execute("INSERT OR REPLACE INTO metadata VALUES ('wire_usage',?)", (json.dumps(usage),))
    return True


def sync_fanline(store, day=None, *, purpose="manual"):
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

    boards, milestones = {}, {}
    games = upcoming(started)
    received = started
    if games:
        if not reserve_request(store, started, purpose):
            return None
        try:
            data = read_board()
        except FeedPaused as error:
            with closing(store.connect()) as db, db:
                db.execute("UPDATE metadata SET value=json_set(value,'$.retry_at',?) WHERE key='wire_usage'",
                           (error.until.isoformat(),))
            raise
        received = datetime.now(UTC)
        games = upcoming(received)
        for gid, rows in matched_wire_boards(data, games, received):
            boards[gid] = [r for r in rows if "threshold" not in r]
            milestones[gid] = [r for r in rows if "threshold" in r]
        upcoming_ids = {g["id"] for g in games}
        previous = {
            m.id: (m.game_id, m.observed_at)
            for m in store.board_markets(received)
            if m.source == SOURCE and m.game_id in upcoming_ids
        }
        previous.update({r["id"]: (r["game_id"], r["observed_at"])
                         for r in store.fanduel_milestones(games, received)})
        for rows in (*boards.values(), *milestones.values()):
            for row in rows:
                prior = previous.get(row["id"])
                if prior and utc(row["observed_at"]) < utc(prior[1]):
                    raise ValueError(
                        "FanLine Wire returned an older update for an existing market"
                    )
        withdrawals = {
            gid: [] for gid, _ in previous.values() if gid not in boards
        }
        clocks = (utc(m["updated_at"]) for m in data["markets"] if m.get("league") == "nba" and m.get("updated_at"))
        newest = max((stamp for stamp in clocks if stamp <= received), default=None)
        store.save_boards(
            "fanduel", received, {**withdrawals, **boards}, started=started, milestones=milestones,
            wire_version=(data["sequence"], newest)
        )
    return {
        "received": received.isoformat(),
        "games": len(boards),
        "upcoming": len(games),
        "markets": sum(map(len, boards.values())),
        "milestones": sum(map(len, milestones.values())),
    }
