"""One-shot intake from the published NBA schedule, roster and game pages."""

from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from .domain import utc
from .importers import nba_game_log
from .passing import read_passing, sync_passing
from .shooting_feed import sync_threes

# Reuse the archive's pure normalization modules. Never import its server or collectors.
ARCHIVE = Path(__file__).resolve().parents[2]
if str(ARCHIVE) not in sys.path:
    sys.path.append(str(ARCHIVE))
from matchups import normalize_roster, normalize_scoreboard
from points import canonical_name

BASE = "https://www.nba.com"
FIELDS = {
    "FGM": "fieldGoalsMade",
    "FGA": "fieldGoalsAttempted",
    "FG3M": "threePointersMade",
    "FG3A": "threePointersAttempted",
    "FTM": "freeThrowsMade",
    "FTA": "freeThrowsAttempted",
    "REB": "reboundsTotal",
    "AST": "assists",
    "PTS": "points",
    "MIN": "minutes",
}


def page(path):
    request = Request(BASE + path, headers={"User-Agent": "Mozilla/5.0", "Referer": BASE + "/"})
    with urlopen(request, timeout=12) as response:
        body = response.read(10_000_001)
    if len(body) > 10_000_000:
        raise ValueError("NBA page exceeds size limit")
    script = re.search(rb'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', body, re.S)
    if not script:
        raise ValueError("NBA page does not expose game data")
    return json.loads(script[1])["props"]["pageProps"]


def schedule(day, read=page):
    payload = read("/games?date=" + day.isoformat())
    if payload["selectedDate"] != day.isoformat():
        raise ValueError("NBA returned a different slate date")
    cards = [
        card["cardData"]
        for module in payload["gameCardFeed"]["modules"]
        for card in module.get("cards", [])
        if card.get("cardData", {}).get("leagueId") == "00"
    ]
    cards = [
        dict(c, gameTimeUTC=c["gameTimeUtc"])
        for c in cards
        if c.get("seasonType") in ("Regular Season", "Playoffs", "Play-In")
    ]
    games = normalize_scoreboard(
        {"scoreboard": {"games": cards, "gameDate": day.isoformat()}}, day.isoformat()
    )
    for game in games:
        row = next(c for c in cards if c["gameId"] == game["id"])
        for side in ("home", "away"):
            game[side]["slug"] = row[side + "Team"]["teamSlug"]
        game["season"] = row["seasonYear"]
    return games


def members(team):
    names, statuses = {}, {}
    for list_name in ("players", "inactives"):
        for member in team.get(list_name, []):
            pid = str(member["personId"])
            name = f"{member['firstName']} {member['familyName']}".strip()
            mins = member.get("statistics", {}).get("minutes") or ""
            played = bool(mins and any(c in "123456789" for c in str(mins)))
            status = "out" if list_name == "inactives" else "played" if played else "dnp"
            if pid in statuses and statuses[pid] != status:
                if "played" in (status, statuses[pid]):
                    raise ValueError("Contradictory player participation")
                status = "out" if "out" in (status, statuses[pid]) else "dnp"
            names[pid], statuses[pid] = name, status
    return names, statuses


def shot_zone(action):
    x, y = action.get("xLegacy"), action.get("yLegacy")
    if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
        return None
    if x == y == 0 and action.get("shotDistance", 0) > 1:
        return None
    if action["shotValue"] == 3:
        if y <= 89 and abs(x) >= 215:
            return "left_corner_three" if x < 0 else "right_corner_three"
        return "above_break_three" if x * x + y * y >= 215**2 else None
    if x * x + y * y <= 40**2:
        return "restricted_area"
    return "paint" if abs(x) <= 80 and -53 <= y <= 138 else "mid_range"


def game_shots(pbp, game, aliases):
    if not pbp or pbp.get("gameId") != game["id"]:
        return []
    records = {}
    for a in pbp.get("actions", []):
        if (
            a.get("isFieldGoal") != 1
            or a.get("shotValue") not in (2, 3)
            or a.get("shotResult") not in ("Made", "Missed")
        ):
            continue
        team, shooter = str(a["teamId"]), str(a["personId"])
        if team not in aliases or shooter not in game["rosters"][team]:
            continue
        made = a["shotResult"] == "Made"
        match = re.search(r"\(([^()]+?) \d+ AST\)", a.get("description", "")) if made else None
        candidates = aliases[team].get(canonical_name(match[1]), set()) if match else set()
        passer = next(iter(candidates)) if len(candidates) == 1 and shooter not in candidates else None
        event = str(a["actionNumber"])
        record = dict(
            event_id=event,
            team=team,
            shooter=shooter,
            passer=passer,
            made=made,
            zone=shot_zone(a),
            subtype=a.get("subType") or None,
        )
        if event in records and record != records[event]:
            raise ValueError("Conflicting NBA play identifiers")
        records[event] = record
    return list(records.values())


def load_tracking(game, path, read):
    measurements = {}
    tracked = read(path + "?type=tracking")["game"]
    if tracked["gameId"] != game["id"] or tracked["gameStatus"] != 3:
        raise ValueError("Tracking snapshot does not match final game")
    for side in ("away", "home"):
        tid = game[side]["id"]
        group = tracked[side + "Team"]
        if str(group["teamId"]) != tid:
            raise ValueError("Tracking snapshot team mismatch")
        for player in group["players"]:
            stat = player.get("statistics") or {}
            if stat.get("minutes") and (
                stat.get("touches") is not None or stat.get("reboundChancesTotal") is not None
            ):
                measurements[(tid, str(player["personId"]))] = {
                    "touches": stat.get("touches"),
                    "rebound_chances": stat.get("reboundChancesTotal"),
                }
    return measurements


def season_roster(team, season, read):
    tid = team["id"]
    page_team = read(f"/team/{tid}/{team['slug']}")["team"]
    if str(page_team["id"]) != tid:
        raise ValueError("Roster team mismatch")
    return normalize_roster(
        [
            row
            for row in page_team["roster"]
            if str(row["TeamID"]) == tid and str(row["SEASON"]) == season[:4]
        ]
    )


def game_page(game, read, query=""):
    slug = "-vs-".join(game[s]["abbreviation"].lower() for s in ("away", "home"))
    path = f"/game/{slug}-{game['id']}/box-score"
    payload = read(path + query)
    raw = payload["game"]
    if raw["gameId"] != game["id"] or any(
        str(raw[s + "Team"]["teamId"]) != game[s]["id"] for s in ("away", "home")
    ):
        raise ValueError("NBA game identity mismatch")
    if utc(raw["gameTimeUTC"]) != utc(game["startsAt"]):
        raise ValueError("NBA schedule changed during import")
    return path, payload


def ingest_game(schedule_game, read=page, tracking=False, roster_cache=None):
    game = dict(schedule_game)
    path, payload = game_page(game, read)
    raw = payload["game"]
    game["status"] = raw["gameStatus"]
    game["source"], game["rosters"], game["inactive"] = BASE + path, {}, []
    game["positions"], game["roster_positions"] = {}, {}
    roster_cache = {} if roster_cache is None else roster_cache
    logs, aliases = [], {}
    for side in ("away", "home"):
        tid, team = game[side]["id"], raw[side + "Team"]
        game[side] = {**game[side], "name": f"{team['teamCity']} {team['teamName']}".strip()}
        for field, source_field in (
            ("player_rebounds", "reboundsTotal"), ("player_assists", "assists"),
            ("three_made", "threePointersMade"), ("three_attempts", "threePointersAttempted"),
        ):
            game[side].pop(field, None)
            total = (team.get("statistics") or {}).get(source_field)
            if game["status"] == 3 and total is not None:
                game[side][field] = total
        names, statuses = members(team)
        game["positions"][tid] = {
            str(p["personId"]): p["position"] for p in team.get("players", []) if p.get("position")
        }
        roster_key = (tid, game["season"])
        try:
            if roster_key not in roster_cache:
                roster_cache[roster_key] = season_roster(game[side], game["season"], read)
            roster = roster_cache[roster_key]
        except (OSError, KeyError, TypeError, ValueError):
            if game["status"] == 1:
                raise
            roster = []
        if game["status"] == 1:
            names.update({p["id"]: p["name"] for p in roster})
        game["roster_positions"][tid] = {
            p["id"]: p["position"] for p in roster if p["position"] and p["id"] in names
        }
        game["rosters"][tid] = names
        game["inactive"].extend(pid for pid, status in statuses.items() if status == "out")
        aliases[tid] = {}
        for player in team.get("players", []):
            pid = str(player["personId"])
            for label in (player["familyName"], player.get("nameI"), names[pid]):
                if label:
                    aliases[tid].setdefault(canonical_name(label), set()).add(pid)
            if game["status"] == 3 and statuses[pid] == "played":
                stats = {key: player["statistics"][field] for key, field in FIELDS.items()}
                stats.update(GAME_ID=game["id"], STARTS_AT=game["startsAt"])
                logs.append((stats, tid, pid, {k: v for k, v in statuses.items() if k != pid}))
        if game["status"] == 3 and not any(row[1] == tid for row in logs):
            raise ValueError("Final NBA box score is incomplete")
    measurements = {}
    if tracking and game["status"] == 3 and raw.get("ptAvailable") in (True, 1, "1"):
        try:
            measurements = load_tracking(game, path, read)
        except (OSError, KeyError, TypeError, ValueError) as error:
            game["tracking_warning"] = str(error)
    seen = datetime.now(timezone.utc).isoformat()
    rows = [
        asdict(
            nba_game_log(
                row,
                available_at=seen,
                team_id=tid,
                player_id=pid,
                teammate_status=statuses,
                source=game["source"],
            )
        )
        for row, tid, pid, statuses in logs
    ]
    for row in rows:
        row.update(measurements.get((row["team_id"], row["player_id"]), {}))
    shots = game_shots(payload.get("playByPlay"), game, aliases) if game["status"] == 3 else []
    return game, rows, shots, seen


def sync(store, day, history_days, read=page, tracking=True, passing_read=read_passing):
    if not 0 <= history_days <= 31:
        raise ValueError("Choose 0 to 31 history days per run")
    report = {"days": 0, "games_seen": 0, "saved": 0, "unchanged": 0, "failures": []}
    roster_cache = {}
    for offset in range(history_days, -1, -1):
        target = day - timedelta(days=offset)
        try:
            games = schedule(target, read)
        except Exception as error:
            report["failures"].append({"day": str(target), "reason": str(error)})
            continue
        report["days"] += 1
        for game in games:
            report["games_seen"] += 1
            try:
                snapshot = ingest_game(game, read, tracking=tracking, roster_cache=roster_cache)
                if warning := snapshot[0].get("tracking_warning"):
                    report.setdefault("tracking_warnings", []).append(
                        {"game": game["id"], "reason": warning}
                    )
                changed = store.save_nba_game(*snapshot)
                report["saved" if changed else "unchanged"] += 1
            except Exception as error:
                report["failures"].append({"game": game["id"], "reason": str(error)})
    if tracking:
        report["passing"] = sync_passing(store, day - timedelta(days=history_days), day, passing_read)
        report["shooting"] = sync_threes(store, day - timedelta(days=history_days), day, passing_read)
    return report
