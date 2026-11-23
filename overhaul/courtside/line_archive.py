"""Import two-sided US FanDuel lines from timestamped public NBA archives."""

import json
import math
import re
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date

from .domain import utc
from .odds import TORONTO, match_players

STATS = {"pts": "points", "ast": "assists", "reb": "rebounds", "fg3m": "threes"}
REPOSITORY = "https://github.com/joshwilliams332/nba-research"


def valid_offer(offer):
    if not isinstance(offer, list) or len(offer) != 3:
        return False
    line, over, under = offer
    return (type(line) in (int, float) and math.isfinite(line) and line >= 0 and line * 2 % 1 == 0
            and all(type(price) is int and abs(price) >= 100 for price in (over, under)))


def import_archive(store, folder, revision, received):
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Provide the source archive's full Git revision")
    received = utc(received).isoformat()
    games = defaultdict(list)
    for _, _, g in store.nba_snapshots(received):
        if g["status"] == 3:
            games[utc(g["startsAt"]), g["away"]["abbreviation"], g["home"]["abbreviation"]].append(g)
    counts = Counter()
    staged = {}
    paths = sorted((folder / "odds/props").glob("*.json"))
    if not paths:
        raise ValueError("No archived odds/props snapshots found")
    for path in paths:
        snapshot = json.loads(path.read_bytes())
        day = date.fromisoformat(snapshot["date"])
        if path.name not in (f"{day}.json", f"{day}-close.json"):
            raise ValueError(f"Snapshot date disagrees with {path.name}")
        schedule = json.loads((folder / "days" / f"{day:%Y%m%d}.json").read_bytes())
        events = {g["id"]: g for g in schedule if g["d"] == day.isoformat()}
        source = f"{REPOSITORY}/blob/{revision}/odds/props/{path.name}"
        for event_id, props in snapshot["games"].items():
            event = events.get(event_id)
            if not event:
                counts["unmatched_event"] += len(props)
                continue
            tip = utc(event["t"])
            matched = games[tip, event["a"], event["h"]]
            if len(matched) != 1 or tip.astimezone(TORONTO).date() != day:
                counts["unmatched_event"] += len(props)
                continue
            game, = matched
            fetched = snapshot["fetched"]
            stamp = utc(fetched[event_id] if isinstance(fetched, dict) else fetched)
            if stamp >= tip or tip > utc(received):
                counts["outside_pregame"] += len(props)
                continue
            offers = [(p["n"], STATS.get(p["s"]), p["books"].get("fanduel")) for p in props]
            stage_game(staged, counts, game, stamp, offers, source)
    return publish(store, staged, counts, received)


def stage_game(staged, counts, game, stamp, offers, source):
    tip = utc(game["startsAt"])
    clubs = [{"team": team, "players": [{"id": pid, "name": name} for pid, name in
              game["rosters"].get(team["id"], {}).items()]} for team in (game["away"], game["home"])]
    players = match_players([{"name": name} for name, _, _ in offers], clubs)
    for (_, stat, offer), player in zip(offers, players, strict=True):
        if stat is None or not valid_offer(offer):
            counts["no_two_sided_fanduel_market"] += 1
            continue
        if player["identityStatus"] != "verified":
            counts["unmatched_player"] += 1
            continue
        key = (game["id"], player["teamId"], player["playerId"], stat, stamp.isoformat())
        values = (tip.isoformat(), *offer)
        if key in staged and staged[key][:4] != values:
            raise ValueError(f"Conflicting archive observations in {source}")
        staged[key] = (*values, source)


def publish(store, staged, counts, received):
    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        for key, values in staged.items():
            existing = db.execute("""
                SELECT starts_at,line,over_american,under_american FROM archived_fanduel_lines
                WHERE game_id=? AND team_id=? AND player_id=? AND stat=? AND captured=?
            """, key).fetchone()
            if existing:
                if existing != values[:4]:
                    raise ValueError(f"Existing historical observation conflicts with {key}")
                counts["already_saved"] += 1
                continue
            db.execute("INSERT INTO archived_fanduel_lines VALUES (?,?,?,?,?,?,?,?,?,?,?)", (*key, *values, received))
            counts["inserted"] += 1
    return dict(counts)


def import_published_boards(store, folder, received):
    """Use the public commit time as a conservative upper bound on the original observation."""
    received = utc(received).isoformat()
    games = defaultdict(list)
    for _, _, game in store.nba_snapshots(received):
        tip = utc(game["startsAt"])
        if game["status"] == 3 and tip < utc(received):
            games[tip.astimezone(TORONTO).date(), game["away"]["abbreviation"], game["home"]["abbreviation"]].append(game)
    counts, staged = Counter(), {}
    supported = {s: s for s in STATS.values()}
    supported["pts_rebs_asts"] = "points_rebounds_assists"
    for record in json.loads((folder / "manifest.json").read_bytes()):
        day = date.fromisoformat(record["day"])
        revision, stamp = record["revision"], utc(record["published"])
        if not re.fullmatch(r"[0-9a-f]{40}", revision) or stamp.astimezone(TORONTO).date() > day:
            raise ValueError("Invalid historical board revision or date")
        source = f"https://github.com/sspam1189-stack/Model/blob/{revision}/data/props_cache/nba/nba_props_{day:%Y%m%d}.json"
        props = json.loads((folder / f"{day:%Y%m%d}-{revision}.json").read_bytes())
        events = defaultdict(list)
        for prop in props:
            if prop.get("source") == "fanduel":
                events[prop.get("event_away"), prop.get("event_home")].append((
                    prop["player"], supported.get(prop["market"]),
                    [prop.get("line"), prop.get("over_price"), prop.get("under_price")],
                ))
        for (away, home), offers in events.items():
            matches = games[day, away, home]
            if len(matches) != 1:
                counts["unmatched_event"] += len(offers)
                continue
            game, = matches
            if stamp >= utc(game["startsAt"]):
                counts["outside_pregame"] += len(offers)
                continue
            stage_game(staged, counts, game, stamp, offers, source)
    return publish(store, staged, counts, received)
