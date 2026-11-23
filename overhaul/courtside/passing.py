"""NBA player passing totals, requested for one Eastern game date at a time."""

import json
from collections import Counter, defaultdict
from datetime import UTC, datetime
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from .domain import utc

EASTERN = ZoneInfo("America/New_York")
SEASON_TYPES = {"002": "Regular Season", "004": "Playoffs", "005": "PlayIn"}
ENDPOINT = "https://stats.nba.com/stats/leaguedashptstats"


def passing_query(day, season, season_type):
    params = {
        "LeagueID": "00",
        "Season": season,
        "SeasonType": season_type,
        "PlayerOrTeam": "Player",
        "PtMeasureType": "Passing",
        "PerMode": "Totals",
        "LastNGames": "0",
        "Month": "0",
        "OpponentTeamID": "0",
        "TeamID": "0",
        "PORound": "0",
    }
    for field in (
        "SeasonSegment",
        "StarterBench",
        "Conference",
        "Division",
        "GameScope",
        "Location",
        "Outcome",
        "VsConference",
        "VsDivision",
        "PlayerExperience",
        "PlayerPosition",
        "Height",
        "Weight",
        "Country",
        "College",
        "DraftYear",
        "DraftPick",
    ):
        params[field] = ""
    params["DateFrom"] = params["DateTo"] = day.strftime("%m/%d/%Y")
    return params


def read_passing(url, *, limit=2_000_000):
    request = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://www.nba.com/",
            "Accept": "application/json, text/html, */*",
        },
    )
    with urlopen(request, timeout=15) as response:
        body = response.read(limit + 1)
    if len(body) > limit:
        raise ValueError("NBA passing response exceeds size limit")
    return json.loads(body)


def passing_rows(payload, params):
    scope = (
        "DateFrom",
        "DateTo",
        "Season",
        "SeasonType",
        "PtMeasureType",
        "PerMode",
        "PlayerOrTeam",
        "LeagueID",
        "TeamID",
    )
    if any(str(payload["parameters"].get(k)) != params[k] for k in scope):
        raise ValueError("NBA returned a different passing query")
    (table,) = [t for t in payload["resultSets"] if t["name"] == "LeagueDashPtStats"]
    headers = table["headers"]
    fields = ("TEAM_ID", "PLAYER_ID", "GP", "AST", "POTENTIAL_AST", "MIN")
    if any(headers.count(k) != 1 for k in fields):
        raise ValueError("NBA passing columns missing or ambiguous")
    result = {}
    for values in table["rowSet"]:
        row = dict(zip(headers, values, strict=True))
        key = str(row["PLAYER_ID"])
        if key in result:
            raise ValueError("Duplicate player in daily NBA passing data")
        assists, potential = row["AST"], row["POTENTIAL_AST"]
        if row["GP"] != 1 or any(type(v) is not int or v < 0 for v in (assists, potential)):
            result[key] = None
        else:
            result[key] = row
    return result


def fetch_totals(params, read):
    source = ENDPOINT + "?" + urlencode(params)
    return source, passing_rows(read(source), params)


def match_game(game, logs, passing, params, read, warnings):
    missing = defaultdict(list)
    matched = 0
    for log in logs:
        row = passing.get(log["player_id"])
        if row and str(row["TEAM_ID"]) == log["team_id"] and row["AST"] == log["assists"]:
            log["potential_assists"] = row["POTENTIAL_AST"]
            matched += 1
        else:
            missing[log["team_id"]].append(log)

    # The NBA can display a traded player's current team even in a historical team's results.
    for tid, pending in missing.items():
        try:
            source, team_rows = fetch_totals({**params, "TeamID": tid}, read)
        except (OSError, ValueError, KeyError, TypeError) as error:
            warnings.append({"game": game["id"], "team": tid, "reason": str(error)})
            continue
        for log in pending:
            row = team_rows.get(log["player_id"])
            if (
                row
                and row["AST"] == log["assists"]
                and isinstance(row["MIN"], (int, float))
                and abs(row["MIN"] - log["minutes"]) <= 0.51
            ):
                log["potential_assists"] = row["POTENTIAL_AST"]
                game.setdefault("passing_team_sources", {})[tid] = source
                matched += 1
    return matched


def retain_passing(game, logs, previous, previous_logs):
    """A box-score refresh can arrive independently of the passing feed."""
    source = previous.get("passing_source")
    if not source or any(game.get(k) != previous.get(k) for k in ("startsAt", "season", "status")):
        return
    prior = {
        (r["team_id"], r["player_id"], r["assists"]): r["potential_assists"]
        for r in previous_logs
        if r.get("potential_assists") is not None
    }
    for row in logs:
        key = (row["team_id"], row["player_id"], row["assists"])
        if key in prior and row.get("potential_assists") is None:
            row["potential_assists"] = prior[key]
            game["passing_source"] = source
            team_source = previous.get("passing_team_sources", {}).get(row["team_id"])
            if team_source:
                game.setdefault("passing_team_sources", {})[row["team_id"]] = team_source


def sync_passing(store, first=None, last=None, read=read_passing):
    groups = defaultdict(list)
    report = {
        "dates_loaded": 0,
        "games_updated": 0,
        "appearances": 0,
        "matched": 0,
        "unmatched_games": {},
        "warnings": [],
    }
    for gid, stamp, game in store.nba_snapshots(None):
        if game["status"] != 3:
            continue
        day = utc(game["startsAt"]).astimezone(EASTERN).date()
        if (first and day < first) or (last and day > last):
            continue
        season_type = SEASON_TYPES.get(gid[:3])
        if season_type is None:
            report["warnings"].append({"game": gid, "reason": "Unknown NBA season type"})
            continue
        groups[(day, game["season"], season_type)].append((game, stamp))

    for (day, season, season_type), games in sorted(groups.items()):
        params = passing_query(day, season, season_type)
        try:
            source, passing = fetch_totals(params, read)
        except (OSError, ValueError, KeyError, TypeError) as error:
            report["warnings"].append({"day": str(day), "reason": str(error)})
            continue
        report["dates_loaded"] += 1
        teams = Counter(g[s]["id"] for g, _ in games for s in ("away", "home"))
        for scheduled, stamp in games:
            gid = scheduled["id"]
            try:
                game, logs, shots, previous = store.latest_nba_game(gid)
                if previous != stamp or any(teams[game[s]["id"]] != 1 for s in ("away", "home")):
                    raise ValueError("Ambiguous or changed game identity for NBA passing date")
                matched = match_game(game, logs, passing, params, read, report["warnings"])
                if matched:
                    game["passing_source"] = source
                    now = datetime.now(UTC).isoformat()
                    changed = store.save_nba_game(game, logs, shots, now, expected_previous=previous)
                    report["games_updated"] += int(changed)
                report["appearances"] += len(logs)
                report["matched"] += matched
                if matched < len(logs):
                    report["unmatched_games"][gid] = len(logs) - matched
            except (KeyError, ValueError) as error:
                report["warnings"].append({"game": gid, "reason": str(error)})
    return report
