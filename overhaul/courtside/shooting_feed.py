"""Versioned NBA shooting data. A tracking row describes one player on one NBA date."""

from datetime import UTC, date, datetime
from http.client import HTTPException
from urllib.parse import urlencode

from .domain import utc
from .passing import EASTERN, SEASON_TYPES, read_passing

STYLE = {"catch": "Catch and Shoot", "pull": "Pullups"}
DISTANCE = {
    "very_tight": "0-2 Feet - Very Tight",
    "tight": "2-4 Feet - Tight",
    "open": "4-6 Feet - Open",
    "wide_open": "6+ Feet - Wide Open",
}
ZONES = {
    "Left Corner 3": "left_corner_three",
    "Right Corner 3": "right_corner_three",
    "Above the Break 3": "above_break_three",
    "Backcourt": "backcourt",
}


def query(day, season, phase, kind):
    date = day.strftime("%m/%d/%Y")
    params = {
        "Season": season,
        "SeasonType": phase,
        "LeagueID": "00",
        "TeamID": "0",
        "OpponentTeamID": "0",
        "DateFrom": date,
        "DateTo": date,
        "LastNGames": "0",
        "Month": "0",
        "Period": "0",
    }
    if kind == "possessions":
        params.update(
            MeasureType="Advanced",
            PerMode="Totals",
            PORound="0",
            Rank="N",
            PaceAdjust="N",
            PlusMinus="N",
        )
        empty = (
            "Conference",
            "Division",
            "GameSegment",
            "Location",
            "Outcome",
            "SeasonSegment",
            "VsConference",
            "VsDivision",
            "ShotClockRange",
        )
        endpoint = "teamgamelogs"
    elif kind == "chart":
        params.update(PlayerID="0", ContextMeasure="FG3A")
        empty = (
            "GameID",
            "StartPeriod",
            "EndPeriod",
            "StartRange",
            "EndRange",
            "RangeType",
            "RookieYear",
            "ContextFilter",
            "GameSegment",
            "ClutchTime",
            "AheadBehind",
            "PointDiff",
            "SeasonSegment",
            "Location",
            "Outcome",
            "Position",
            "VsConference",
            "VsDivision",
        )
        endpoint = "shotchartdetail"
    else:
        params.update(
            PerMode="Totals",
            CloseDefDistRange=DISTANCE.get(kind, ""),
            GeneralRange=STYLE.get(kind, ""),
            PORound="0",
        )
        empty = (
            "College",
            "Conference",
            "Country",
            "Division",
            "DraftPick",
            "DraftYear",
            "DribbleRange",
            "GameSegment",
            "Height",
            "Location",
            "Outcome",
            "PlayerExperience",
            "PlayerPosition",
            "SeasonSegment",
            "ShotClockRange",
            "ShotDistRange",
            "StarterBench",
            "VsConference",
            "VsDivision",
            "Weight",
        )
        endpoint = "leaguedashplayerptshot"
    return "https://stats.nba.com/stats/" + endpoint, {**params, **dict.fromkeys(empty, "")}


def parse(data, params, kind):
    scope = ("LeagueID", "Season", "SeasonType", "DateFrom", "DateTo", "TeamID")
    for k in (*scope, "MeasureType", "PerMode", "CloseDefDistRange", "GeneralRange", "ContextMeasure"):
        echo = "SeasonYear" if kind == "possessions" and k == "Season" else k
        actual = data["parameters"].get(echo)
        if k in params and str("" if actual is None else actual) != params[k]:
            raise ValueError(f"NBA shooting response has a different {k}")
    table_name = {"chart": "Shot_Chart_Detail", "possessions": "TeamGameLogs"}.get(
        kind, "LeagueDashPTShots"
    )
    (table,) = [s for s in data["resultSets"] if s["name"] == table_name]
    headers = table["headers"]
    if kind == "possessions":
        required = {"GAME_ID", "TEAM_ID", "GAME_DATE", "POSS"}
    elif kind == "chart":
        required = {
            "GAME_ID",
            "GAME_EVENT_ID",
            "PLAYER_ID",
            "TEAM_ID",
            "SHOT_MADE_FLAG",
            "SHOT_ATTEMPTED_FLAG",
            "SHOT_ZONE_BASIC",
            "SHOT_TYPE",
            "GAME_DATE",
        }
    else:
        required = {"PLAYER_ID", "PLAYER_LAST_TEAM_ID", "GP", "FG3M", "FG3A"}
    if len(headers) != len(set(headers)) or not required.issubset(headers):
        raise ValueError("Missing or ambiguous NBA shooting columns")
    result = {}
    game_date = datetime.strptime(params["DateFrom"], "%m/%d/%Y").strftime("%Y%m%d")
    for values in table["rowSet"]:
        row = dict(zip(headers, values, strict=True))
        if kind == "possessions":
            teams = result.setdefault(str(row["GAME_ID"]), {})
            tid, poss = str(row["TEAM_ID"]), row["POSS"]
            if (
                tid in teams
                or type(poss) is not int
                or poss <= 0
                or str(row["GAME_DATE"])[:10].replace("-", "") != game_date
            ):
                raise ValueError("Invalid team possessions for shooting date")
            teams[tid] = poss
        elif kind == "chart":
            if (
                row["GAME_DATE"] != game_date
                or row["SHOT_TYPE"] != "3PT Field Goal"
                or row["SHOT_ATTEMPTED_FLAG"] != 1
                or row["SHOT_MADE_FLAG"] not in (0, 1)
            ):
                raise ValueError("Unexpected event in NBA three-point shot chart")
            game = result.setdefault(str(row["GAME_ID"]), {})
            event = str(row["GAME_EVENT_ID"])
            value = [
                str(row["TEAM_ID"]),
                str(row["PLAYER_ID"]),
                row["SHOT_MADE_FLAG"],
                ZONES.get(row["SHOT_ZONE_BASIC"], "unknown"),
            ]
            if event in game and game[event] != value:
                raise ValueError("Conflicting shot chart event")
            game[event] = value
        else:
            pid = str(row["PLAYER_ID"])
            if pid in result or row["GP"] != 1:
                raise ValueError("Ambiguous player in daily NBA shooting data")
            m, a = row["FG3M"], row["FG3A"]
            if type(m) is not int or type(a) is not int or not 0 <= m <= a:
                raise ValueError("Invalid NBA three-point counts")
            result[pid] = [str(row["PLAYER_LAST_TEAM_ID"]), m, a]
    return result


def game_partition(game):
    return (
        utc(game["startsAt"]).astimezone(EASTERN).date().isoformat(),
        game["season"],
        SEASON_TYPES.get(game["id"][:3]),
    )


def sync_threes(store, first=None, last=None, read=read_passing):
    groups = set()
    report = {"dates": 0, "updated": 0, "unchanged": 0, "warnings": []}
    for _, _, game in store.nba_snapshots(None):
        if game["status"] == 3:
            day, season, phase = game_partition(game)
            if (not first or day >= first.isoformat()) and (not last or day <= last.isoformat()):
                if phase:
                    groups.add((day, season, phase))
                else:
                    report["warnings"].append({"game": game["id"], "reason": "Unknown NBA season type"})
    for day, season, phase in sorted(groups):
        report["dates"] += 1
        # Publish dependent columns together so a partial refresh cannot mix different slates.
        for series in (("chart",), ("possessions",), ("overall", *STYLE, *DISTANCE)):
            started = datetime.now(UTC)
            batch = {}
            try:
                for kind in series:
                    endpoint, params = query(date.fromisoformat(day), season, phase, kind)
                    source = endpoint + "?" + urlencode(params)
                    rows = parse(read(source), params, kind)
                    batch[kind] = (source, rows)
                changed = store.save_shooting(day, season, phase, batch, datetime.now(UTC), started)
                report["updated"] += changed
                report["unchanged"] += len(batch) - changed
            except (OSError, HTTPException, KeyError, TypeError, ValueError) as error:
                report["warnings"].append({"day": day, "series": kind, "reason": str(error)})
    return report
