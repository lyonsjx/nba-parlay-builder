"""Batch the recent form and opponent context shared by every prop on today's slate."""

from collections import defaultdict

from .domain import STATS, utc
from .player_view import league_defensive_ranks
from .scoring import complete_roster, primary_position
from .shooting_feed import game_partition


def team_rates(games, boxes, shooting):
    samples = defaultdict(list)
    for gid, game in games.items():
        possessions = shooting.get(game_partition(game), {}).get("possessions", {}).get(gid, {})
        home, away = game["home"], game["away"]
        if not all(possessions.get(t["id"], 0) > 0 for t in (home, away)):
            continue
        teams = {t["id"]: [r for r in boxes[gid] if r.team_id == t["id"]] for t in (home, away)}
        if not all(complete_roster(game, t, teams[t["id"]]) and
                   sum(p.points for p in teams[t["id"]]) == t.get("score") for t in (home, away)):
            continue
        minutes = sum(p.minutes for group in teams.values() for p in group) / 10
        if minutes <= 0:
            continue
        mean_poss = (possessions[home["id"]] + possessions[away["id"]]) / 2
        for team, opp in ((home, away), (away, home)):
            samples[team["id"]].append((opp["score"], possessions[opp["id"]], mean_poss, minutes))
    rates = {}
    for tid, rows in samples.items():
        pts, poss, mean_poss, minutes = map(sum, zip(*rows))
        rates[tid] = {"def_rating": 100 * pts / poss, "pace": 48 * mean_poss / minutes, "games": len(rows)}
    for row in rates.values():
        row["def_rank"] = 1 + sum(r["def_rating"] < row["def_rating"] for r in rates.values())
        row["pace_rank"] = 1 + sum(r["pace"] > row["pace"] for r in rates.values())
    return rates


def slate_history(app):
    state = app.state()
    _, boxes = app.store.log_history(app.as_of)
    contexts, _ = app.game_contexts()
    games = {g["id"]: g for g in contexts}
    slate = {g["id"] for g in state["games"] if g["status"] == 1 and utc(g["starts_at"]) > utc(app.as_of)}
    histories, ranks, rates = {}, {}, {}
    for season, phase in {game_partition(games[gid])[1:] for gid in slate}:
        finals = {g["id"]: g for g in contexts if g["status"] == 3 and g["id"] in boxes
                  and utc(g["startsAt"]) < utc(app.as_of) and game_partition(g)[1:] == (season, phase)}
        appearances = defaultdict(list)
        for g in sorted(finals.values(), key=lambda g: g["startsAt"]):
            for row in boxes[g["id"]]:
                if row.minutes <= 0 or row.player_id in row.early_exit_ids:
                    continue
                opp = g["home"] if row.team_id == g["away"]["id"] else g["away"]
                appearances[row.team_id, row.player_id].append({
                    "opp": opp["id"], **{stat: getattr(row, stat) for stat in STATS},
                })
        pos_ranks = {}
        team_stats = team_rates(finals, boxes, app.store.shooting(season, app.as_of))
        for p in state["players"]:
            if p["game_id"] not in slate:
                continue
            g = games[p["game_id"]]
            if game_partition(g)[1:] != (season, phase):
                continue
            tid, pid = p["team_id"], p["id"]
            opp = g["home"] if g["away"]["id"] == tid else g["away"]
            pos = primary_position(g, tid, pid)
            if pos not in pos_ranks:
                pos_ranks[pos] = league_defensive_ranks(finals, boxes, pos)
            key = f"{g['id']}/{pid}"
            histories[key] = appearances[tid, pid]
            ranks[key] = pos_ranks[pos].get(opp["id"], {}).get("position", {})
            rates[key] = team_stats.get(opp["id"])
    return {"slate_date": state["slate_date"], "history": histories, "position": ranks, "teams": rates}
