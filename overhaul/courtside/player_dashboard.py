"""Observed NBA season shooting and Synergy tables for the player research screen."""

from collections import Counter, defaultdict
from datetime import UTC, date, datetime
from functools import partial
from urllib.parse import urlencode

from .passing import read_passing
from .shooting_feed import query

PLAYS = {
    "Transition": "Transition",
    "Spotup": "Spot up",
    "Cut": "Cut",
    "PRBallHandler": "PnR ball handler",
    "PRRollman": "PnR roll man",
    "Postup": "Post up",
    "Isolation": "Isolation",
    "OffScreen": "Off screen",
    "Handoff": "Handoff",
    "OffRebound": "Putback",
    "Misc": "Miscellaneous",
}
STYLES = {"Catch and Shoot": "C&S", "Less Than 10 ft": "< 10 ft", "Pullups": "Pull up"}
BASE = "https://stats.nba.com/stats/"
read_season_table = partial(read_passing, limit=12_000_000)


def table(endpoint, params, scope, name, read):
    data = read(BASE + endpoint + "?" + urlencode(params))
    if any(str(data["parameters"].get(k) or "") != str(params[k]) for k in scope):
        raise ValueError("NBA dashboard returned a different season or market scope")
    (result,) = [t for t in data["resultSets"] if t["name"] == name]
    return (dict(zip(result["headers"], row, strict=True)) for row in result["rowSet"])


def rates(rows, kind, defense):
    result = {}
    for row in rows:
        team = str(row.get("TEAM_ID") or row["PLAYER_LAST_TEAM_ID"])
        key = team if defense else team + "/" + str(row["PLAYER_ID"])
        pts = row["PTS"] if kind == "play" else 2 * row["FGM"] + row["FG3M"]
        if key in result or pts < 0 or row["GP"] <= 0:
            raise ValueError("Invalid or duplicate NBA dashboard row")
        result[key] = [pts, row["GP"]]
    return result


def capture(season, phase="Regular Season", read=read_season_table):
    snapshot = {"plays": {}, "styles": {}}
    # NBA's official player-game fantasy scores and double/triple doubles need STL and BLK.
    params = {
        "LeagueID": "00",
        "Season": season,
        "SeasonType": phase,
        "PlayerOrTeam": "P",
        "Direction": "DESC",
        "Sorter": "DATE",
        "Counter": "1000",
        "DateFrom": "",
        "DateTo": "",
    }
    extra = {}
    player_pts, player_ft, player_gp = Counter(), Counter(), Counter()
    free_throws_by_game = defaultdict(Counter)
    dates = set()
    for r in table(
        "leaguegamelog",
        params,
        ("Season", "SeasonType", "PlayerOrTeam"),
        "LeagueGameLog",
        read,
    ):
        dates.add(date.fromisoformat(r["GAME_DATE"][:10]))
        key = "/".join(str(r[k]) for k in ("GAME_ID", "TEAM_ID", "PLAYER_ID"))
        if key in extra:
            raise ValueError("Duplicate player appearance in the NBA season log")
        player_key = key.split("/", 1)[1]
        player_pts[player_key] += r["PTS"]
        player_ft[player_key] += r["FTM"]
        player_gp[player_key] += 1
        free_throws_by_game[str(r["GAME_ID"])][str(r["TEAM_ID"])] += r["FTM"]
        doubles = sum(r[k] >= 10 for k in ("PTS", "REB", "AST", "STL", "BLK"))
        extra[key] = [
            r["PTS"],
            r["REB"],
            r["AST"],
            int(doubles >= 2),
            int(doubles >= 3),
            r["FANTASY_PTS"],
        ]
    team_ft, team_gp = Counter(), Counter()
    for sides in free_throws_by_game.values():
        if len(sides) != 2:
            continue
        (first, a), (second, b) = sides.items()
        team_ft.update({first: b, second: a})
        team_gp.update(sides.keys())
    snapshot["extra"] = extra
    snapshot["player_points"] = dict(player_pts)
    snapshot["plays"]["Free throws"] = {
        "player": {key: [count, player_gp[key]] for key, count in player_ft.items()},
        "defense": {key: [count, team_gp[key]] for key, count in team_ft.items()},
    }
    if not dates:
        raise ValueError("No NBA games in this season and competition")
    teams_by_player = defaultdict(set)
    for key in player_gp:
        tid, pid = key.split("/")
        teams_by_player[pid].add(tid)
    for defense, side in ((False, "player"), (True, "defense")):
        for code, label in PLAYS.items():
            params = {
                "LeagueID": "00",
                "PerMode": "Totals",
                "SeasonYear": season,
                "SeasonType": phase,
                "PlayerOrTeam": "T" if defense else "P",
                "PlayType": code,
                "TypeGrouping": "defensive" if defense else "offensive",
            }
            rows = table(
                "synergyplaytypes", params, params.keys(), "SynergyPlayType", read
            )
            snapshot["plays"].setdefault(label, {})[side] = rates(rows, "play", defense)
        for code, label in STYLES.items():
            _, params = query(date.today(), season, phase, "catch")
            params.update(DateFrom="", DateTo="", GeneralRange=code)
            endpoint = "leaguedashoppptshot" if defense else "leaguedashplayerptshot"
            scope = ("SeasonType", "GeneralRange", "PerMode", "DateFrom", "DateTo")
            if defense:
                # Opponent tracking echoes a blank SeasonYear. Bind the dates to the official season log.
                params.update(
                    DateFrom=min(dates).strftime("%m/%d/%Y"),
                    DateTo=max(dates).strftime("%m/%d/%Y"),
                )
            else:
                scope += ("Season",)
            rows = table(endpoint, params, scope, "LeagueDashPTShots", read)
            group = rates(rows, "shot", defense)
            if not defense:
                # This endpoint assigns season totals to the player's last team after a trade.
                group = {
                    k: v
                    for k, v in group.items()
                    if len(teams_by_player[k.split("/")[1]]) == 1 and k in player_gp
                }
            snapshot["styles"].setdefault(label, {})[side] = group
    if not extra or not all(
        v["player"] and v["defense"] for v in snapshot["styles"].values()
    ):
        raise ValueError("NBA season dashboard is incomplete")
    return snapshot


def sync_dashboard(store, season, phase="Regular Season"):
    started = datetime.now(UTC)
    snapshot = capture(season, phase)
    received = datetime.now(UTC)
    store.save_dashboard(season, phase, snapshot, received, started)
    return {
        "season": season,
        "phase": phase,
        "games_with_player_totals": len(snapshot["extra"]),
        "play_types": len(snapshot["plays"]),
        "shot_types": len(snapshot["styles"]),
    }


def breakdown(series, player_key, opponent_id, *, total_points=None):
    rows = []
    for label, groups in series.items():
        player = groups["player"].get(player_key)
        if player is None:
            continue
        defense = groups["defense"].get(opponent_id)
        rank = None
        if defense:
            pts, gp = defense
            rank = 1 + sum(p * gp < pts * g for p, g in groups["defense"].values())
        rows.append(
            {
                "label": label,
                "points": player[0],
                "per_game": player[0] / player[1],
                "rank": rank,
            }
        )
    total = (
        total_points if total_points is not None else sum(row["points"] for row in rows)
    )
    for row in rows:
        row["share"] = row["points"] / total if total else None
    return rows
