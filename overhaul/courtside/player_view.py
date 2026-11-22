"""Descriptive player game logs, court zones and comparable opponent appearances."""

from collections import Counter, defaultdict, deque
from statistics import mean

from .assists import assisted_baskets_by_team
from .domain import utc
from .passing import EASTERN, SEASON_TYPES
from .scoring import complete_roster, primary_position
from .shooting_feed import game_partition
from .spatial import ZONES
from .threes import chart_counts

THREE_ZONES = ("left_corner_three", "right_corner_three", "above_break_three", "backcourt")


def totals(row):
    return {
        "points": row.points,
        "assists": row.assists,
        "rebounds": row.rebounds,
        "threes": row.threes,
        "points_assists": row.points + row.assists,
    }


def role_profile(rows):
    if not rows:
        return None
    minutes = sum(p.minutes for p in rows)
    # Comparable minutes and per-36 production each contribute one dimension.
    return [minutes / len(rows) / 8] + [
        36 * sum(getattr(p, key) for p in rows) / minutes / scale
        for key, scale in (("points", 8), ("assists", 3), ("rebounds", 4), ("three_attempts", 3))
    ]


def apply_chart_locations(events, chart):
    for shot in events:
        tagged = chart.get(str(shot["event_id"]))
        if tagged and tagged[:3] == [shot["team"], shot["shooter"], int(shot["made"])]:
            shot["zone"] = tagged[3]


def located_events(events, chart, rows):
    for shot in events:
        yield "shots", shot["team"], shot["shooter"], shot["zone"], 1
    for (tid, pid), bins in chart_counts(chart).items():
        row = rows.get((tid, pid))
        if row and (sum(b[0] for b in bins.values()), sum(b[1] for b in bins.values())) == (
            row.three_made,
            row.three_attempts,
        ):
            for zone, (_, attempts) in bins.items():
                yield "threes", tid, pid, zone, attempts
    for team, passers in assisted_baskets_by_team(events).items():
        for passer, destinations in passers.items():
            row = rows.get((team, passer))
            if row and sum(destinations.values()) <= row.assists:
                for (shooter, zone), n in destinations.items():
                    if (team, shooter) in rows:
                        yield "assists", team, passer, zone, n


def points_by_zone(games, boxes, made_by_game, scenario, chosen_games, opponent):
    """Pool a player's field-goal points and rank team defenses by points allowed per game."""
    selected = scenario.team_id, scenario.player_id
    player_points = Counter()
    player_games = 0
    allowed = defaultdict(Counter)
    measured = Counter()
    eligible = Counter()
    for gid, game in games.items():
        makes = made_by_game.get(gid, {})
        for side, other in (("home", "away"), ("away", "home")):
            team = game[side]
            tid, defense = team["id"], game[other]["id"]
            eligible[defense] += 1
            rows = [r for r in boxes.get(gid, ()) if r.team_id == tid]
            score_matches = sum(r.points for r in rows) == team.get("score")
            complete = complete_roster(game, team, rows) and score_matches
            team_points = Counter()
            for row in rows:
                zones = makes.get((tid, row.player_id), Counter())
                threes = sum(zones[z] for z in THREE_ZONES)
                if (zones.total() - threes, threes) != (row.two_made, row.three_made):
                    complete = False
                    continue
                points = {z: n * (3 if z in THREE_ZONES else 2) for z, n in zones.items()}
                team_points.update(points)
                if gid in chosen_games and (tid, row.player_id) == selected:
                    player_points.update(points)
                    player_games += 1
            if complete:
                allowed[defense].update(team_points)
                measured[defense] += 1

    defense_points = allowed.get(opponent, Counter())
    n = measured[opponent]
    total = player_points.total()
    zones = {}
    for z in ZONES:
        value = defense_points[z]
        zones[z] = {
            "player": player_points[z] / total if total else None,
            "player_points": player_points[z] if player_games else None,
            "defense": value / defense_points.total() if defense_points.total() else None,
            "defense_points": value if n else None,
            "per_game": value / n if n else None,
            # Compare unrounded rates. Ties receive the same competition rank.
            "rank": 1 + sum(allowed[t][z] * n < value * count for t, count in measured.items())
            if n
            else None,
        }
    return {
        "zones": zones,
        "teams": len(measured),
        "player_count": total,
        "player_games": player_games,
        "eligible_player_games": len(chosen_games),
        "defense_count": defense_points.total(),
        "defense_games": n,
        "eligible_defense_games": eligible[opponent],
    }


def court_zones(store, games, boxes, scenario, chosen_games, opponent, season, as_of):
    own = defaultdict(Counter)
    defenses = defaultdict(lambda: defaultdict(Counter))
    made_by_game = {}
    shooting = store.shooting(season, as_of)
    for gid, _, events in store.nba_snapshots(as_of, "shots"):
        if gid not in games:
            continue
        game = games[gid]
        defenders = {game[s]["id"]: game[o]["id"] for s, o in (("home", "away"), ("away", "home"))}
        chart = shooting.get(game_partition(game), {}).get("chart", {}).get(gid, {})
        rows = {(r.team_id, r.player_id): r for r in boxes.get(gid, ())}
        apply_chart_locations(events, chart)
        for kind, team, pid, zone, count in located_events(events, chart, rows):
            if zone not in ZONES or team not in defenders or (team, pid) not in rows:
                continue
            defenses[kind][defenders[team]][zone] += count
            if (team, pid) == (scenario.team_id, scenario.player_id) and gid in chosen_games:
                own[kind][zone] += count

        makes = defaultdict(Counter)
        for shot in events:
            if shot["made"] and shot["zone"] in ZONES:
                makes[shot["team"], shot["shooter"]][shot["zone"]] += 1
        made_by_game[gid] = makes

    result = {"points": points_by_zone(games, boxes, made_by_game, scenario, chosen_games, opponent)}
    for kind in ("shots", "assists", "threes"):
        cohorts = {team: counts for team, counts in defenses[kind].items() if counts.total()}
        allowed = cohorts.get(opponent, Counter())
        zones = {}
        for zone in THREE_ZONES if kind == "threes" else ZONES:
            defensive_share = allowed[zone] / allowed.total() if allowed.total() else None
            zones[zone] = {
                "player": own[kind][zone] / own[kind].total() if own[kind].total() else None,
                "defense": defensive_share,
                "rank": 1
                + sum(c[zone] * allowed.total() > allowed[zone] * c.total() for c in cohorts.values())
                if defensive_share is not None
                else None,
            }
        result[kind] = {
            "zones": zones,
            "teams": len(cohorts),
            "player_count": own[kind].total(),
            "defense_count": allowed.total(),
        }
    return result


def player_view(store, contexts, game, scenario, groups, boxes, phase, as_of):
    if phase not in ("All games", *SEASON_TYPES.values()):
        raise ValueError("Unknown competition filter")
    finals = sorted(
        (g for g in contexts if g["status"] == 3 and utc(g["startsAt"]) < utc(as_of)),
        key=lambda g: (g["startsAt"], g["id"]),
    )
    season = (
        game["season"]
        if game
        else next(
            (
                g["season"]
                for g in reversed(finals)
                if scenario.player_id in g["rosters"].get(scenario.team_id, {})
            ),
            None,
        )
    )
    games = {
        g["id"]: g
        for g in finals
        if g["season"] == season and (phase == "All games" or SEASON_TYPES.get(g["id"][:3]) == phase)
    }
    opponent = (
        next((game[s] for s in ("home", "away") if game[s]["id"] != scenario.team_id), None)
        if game
        else None
    )
    opponent_id = opponent["id"] if opponent else None
    history = [p for p in groups["all"] if p.game_id in games or (not season and phase == "All games")]
    matched = (
        {p.game_id for p in groups["without"]}
        if scenario.absent_teammates
        else {p.game_id for p in history}
    )
    selected = [p for p in history if p.game_id in matched]
    position = primary_position(game, scenario.team_id, scenario.player_id) if game else None
    player_position = position or next(
        (
            pos
            for g in reversed(list(games.values()))
            if (pos := primary_position(g, scenario.team_id, scenario.player_id))
        ),
        None,
    )
    target_profile = role_profile(selected[-10:])
    meetings = [g for g in games.values() if opponent_id in (g["home"]["id"], g["away"]["id"])]
    archives = store.historical_lines(meetings)
    by_player = defaultdict(lambda: defaultdict(list))
    for (gid, tid, pid, stat, book), m in sorted(archives.items()):
        by_player[gid, tid, pid][stat].append({"book": book, "line": m["line"], "at": m["observed_at"]})
    recent = defaultdict(lambda: deque(maxlen=10))
    peer_rows = []
    for gid, g in games.items():
        for row in boxes.get(gid, ()):
            if row.player_id in row.early_exit_ids:
                continue
            key = (row.team_id, row.player_id)
            side = "away" if row.team_id == g["away"]["id"] else "home"
            against = g["home" if side == "away" else "away"]
            if against["id"] == opponent_id and row.player_id != scenario.player_id:
                prior = role_profile(recent[key])
                distance = (
                    sum(abs(a - b) for a, b in zip(target_profile, prior))
                    if target_profile and prior
                    else None
                )
                peer_rows.append(
                    {
                        "player": g["rosters"].get(row.team_id, {}).get(row.player_id, row.player_id),
                        "date": utc(g["startsAt"]).astimezone(EASTERN).date().isoformat(),
                        "team": g[side]["abbreviation"],
                        "values": totals(row),
                        "distance": distance,
                        "position": primary_position(g, *key),
                        "lines": by_player.get((gid, *key), {}),
                    }
                )
            recent[key].append(row)

    appearances = []
    for p in history:
        g = games.get(p.game_id)
        other = next((g[s] for s in ("home", "away") if g[s]["id"] != p.team_id), {}) if g else {}
        appearances.append(
            {
                "date": utc(p.played_at).astimezone(EASTERN).date().isoformat(),
                "opponent": other.get("abbreviation"),
                "opponent_id": other.get("id"),
                "values": totals(p),
                "matched": p.game_id in matched,
                "minutes": p.minutes,
                "chances": p.rebound_chances,
            }
        )
    defense_rows = [
        r
        for g in meetings
        for r in boxes.get(g["id"], ())
        if r.team_id != opponent_id
        and (not player_position or primary_position(g, r.team_id, r.player_id) == player_position)
    ]

    def rebounding(rows):
        tracked = [r for r in rows if r.rebound_chances is not None]
        return {
            "rebounds": mean(r.rebounds for r in rows) if rows else None,
            "chances": mean(r.rebound_chances for r in tracked) if tracked else None,
            "games": len(rows),
            "tracked": len(tracked),
        }

    return {
        "season": season,
        "phase": phase,
        "position": player_position,
        "games": appearances,
        "opponent": opponent and {"id": opponent_id, "abbr": opponent["abbreviation"]},
        "court": court_zones(store, games, boxes, scenario, matched, opponent_id, season, as_of),
        "rebounds": {"player": rebounding(selected), "defense": rebounding(defense_rows)},
        "peers": peer_rows,
    }
