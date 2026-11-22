"""Spatial profile from final, same-season NBA play-by-play snapshots."""

from collections import Counter

from .domain import utc
from .spatial import ZONES


def profile(store, contexts, game, scenario, as_of, shot_type="all"):
    if shot_type not in ("all", "catch_and_shoot", "pull_up"):
        raise ValueError("Unknown shot type")
    classes = store.shot_classes(as_of)
    tracked, total = Counter(), Counter()
    teams = {game[side]["id"] for side in ("away", "home")}
    opponent = (teams - {scenario.team_id}).pop()
    attempts, makes, allowed, receivers = Counter(), Counter(), Counter(), Counter()
    allowed_makes = Counter()
    player_games, defense_games = set(), set()
    eligible = {
        g["id"]: g
        for g in contexts
        if g["status"] == 3
        and g["season"] == game["season"]
        and utc(g["startsAt"]) < utc(game["startsAt"])
    }
    named = {}
    for gid, _, shots in store.nba_snapshots(as_of, "shots"):
        if not shots or gid not in eligible:
            continue
        rosters = eligible[gid]["rosters"]
        if scenario.team_id in rosters:
            named.update(rosters[scenario.team_id])
        for shot in shots:
            zone = shot["zone"]
            classification = classes.get((gid, shot["event_id"], shot["team"], shot["shooter"]))
            sides = []
            if opponent in rosters and shot["team"] != opponent:
                sides.append("defense")
            if shot["team"] == scenario.team_id and shot["shooter"] == scenario.player_id:
                sides.append("offense")
            for side in sides:
                total[side] += 1
                if classification and classification != "unknown":
                    tracked[side] += 1
            if shot["team"] == scenario.team_id and shot["passer"] == scenario.player_id:
                receivers[shot["shooter"], zone] += 1
            if shot_type != "all" and classification != shot_type:
                continue
            if opponent in rosters and shot["team"] != opponent:
                defense_games.add(gid)
                allowed[zone] += 1
                allowed_makes[zone] += int(shot["made"])
            if shot["team"] != scenario.team_id:
                continue
            if shot["shooter"] == scenario.player_id:
                player_games.add(gid)
                attempts[zone] += 1
                makes[zone] += int(shot["made"])
    return {
        "shot_type": shot_type,
        "classified": dict(tracked),
        "all_attempts": dict(total),
        "opponent": next(game[s]["abbreviation"] for s in ("home", "away") if game[s]["id"] == opponent),
        "player_games": len(player_games),
        "opponent_games": len(defense_games),
        "attempts": sum(attempts.values()),
        "allowed": sum(allowed.values()),
        "unlocated": attempts[None],
        "unlocated_allowed": allowed[None],
        "zones": [
            {
                "zone": z,
                "attempts": attempts[z],
                "made": makes[z],
                "allowed": allowed[z],
                "allowed_made": allowed_makes[z],
            }
            for z in ZONES
        ],
        "destinations": [
            {"recipient": named.get(pid, pid), "zone": z, "assists": n}
            for (pid, z), n in receivers.most_common()
        ],
    }
