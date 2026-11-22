"""Observed shot mix and finishing in same-season, point-in-time NBA samples."""

import re
from collections import Counter, defaultdict

from .domain import utc
from .scoring import box_matchups, primary_position
from .shooting_feed import game_partition
from .spatial import ZONES
from .threes import three_matchup

PULL_UP = re.compile(r"\bpull[ -]?up\b", re.IGNORECASE)


class ShotSample:
    def __init__(self):
        self.attempts = Counter()
        self.makes = Counter()
        self.located_by_game = Counter()
        self.zone_games = defaultdict(Counter)
        self.all_attempts = 0
        self.measured = 0

    def add(self, gid, shot, observed, matches):
        self.all_attempts += 1
        if not observed:
            return
        self.measured += 1
        zone = shot["zone"]
        if zone in ZONES:
            self.located_by_game[gid] += 1
        if matches:
            self.attempts[zone] += 1
            self.makes[zone] += int(shot["made"])
            if zone in ZONES:
                self.zone_games[zone][gid] += 1

    def coverage(self):
        return {
            "attempts": self.all_attempts,
            "measured": self.measured,
            "located": self.located_by_game.total(),
            "games": len(self.located_by_game),
        }

    def zone(self, zone, reference=None):
        located = self.located_by_game.total()
        n = self.attempts[zone]
        value = {
            "attempts": n,
            "made": self.makes[zone],
            "share": n / located if located else None,
            "fg_pct": self.makes[zone] / n if n else None,
            "games_with_attempt": len(self.zone_games[zone]),
        }
        if reference is not None:
            other = reference.zone(zone)
            rate = other["share"]
            value.update(
                reference=other,
                games_above_reference=sum(
                    self.zone_games[zone][gid] / attempts > rate
                    for gid, attempts in self.located_by_game.items()
                )
                if rate is not None and located
                else None,
            )
        return value


def profile(
    store,
    contexts,
    game,
    scenario,
    as_of,
    shot_type="all",
    shooters="all",
    player_game_ids=None,
    boxes=None,
):
    if shot_type not in ("all", "pbp_pull_up", "catch_and_shoot", "pull_up"):
        raise ValueError("Unknown shot type")
    roles = {"guards": "guard", "forwards": "forward", "centers": "center"}
    if shooters != "all" and shooters not in roles:
        raise ValueError("Unknown comparison group")
    cutoff = utc(as_of)
    finals = [g for g in contexts if g["status"] == 3 and utc(g["startsAt"]) < cutoff]
    if game:
        opponent = next(game[s] for s in ("away", "home") if game[s]["id"] != scenario.team_id)
        season = game["season"]
        finals = [g for g in finals if utc(g["startsAt"]) < utc(game["startsAt"])]
    else:
        opponent = None
        season = max(
            (
                g["season"]
                for g in finals
                if scenario.player_id in g["rosters"].get(scenario.team_id, {})
            ),
            default=None,
        )
    eligible = {g["id"]: g for g in finals if g["season"] == season}
    feeds = store.shooting(season, as_of)
    classes = store.shot_classes(as_of)
    player, defense, player_peers, other_defenses = (ShotSample() for _ in range(4))
    all_allowed, all_other_defenses = ShotSample(), ShotSample()
    tracked, total, receivers = Counter(), Counter(), Counter()
    unknown_positions = Counter()
    named = {}
    opponent_id = opponent["id"] if opponent else None
    shots_by_game = {
        gid: shots for gid, _, shots in store.nba_snapshots(as_of, "shots") if gid in eligible
    }
    for gid, shots in shots_by_game.items():
        if not shots:
            continue
        g = eligible[gid]
        chart = feeds.get(game_partition(g), {}).get("chart", {}).get(gid, {})
        for shot in shots:
            item = chart.get(str(shot["event_id"]))
            if item and item[:3] == [shot["team"], shot["shooter"], int(shot["made"])]:
                shot["zone"] = item[3] if item[3] in ZONES else None
        rosters = g["rosters"]
        named.update(rosters.get(scenario.team_id, {}))
        positions = {
            team: {pid: primary_position(g, team, pid) for pid in roster}
            for team, roster in rosters.items()
        }
        include_player_game = player_game_ids is None or gid in player_game_ids
        for shot in shots:
            team, shooter = shot["team"], shot["shooter"]
            is_player = team == scenario.team_id and shooter == scenario.player_id
            allowed = opponent_id in rosters and team != opponent_id
            if (
                boxes is None
                and include_player_game
                and team == scenario.team_id
                and shot["made"]
                and shot["passer"] == scenario.player_id
            ):
                receivers[shooter, shot["zone"]] += 1
            classification = classes.get((gid, shot["event_id"], team, shooter))
            classified = classification in ("other", "pull_up", "catch_and_shoot")
            if shot_type == "all":
                observed, matches = True, True
            elif shot_type == "pbp_pull_up":
                subtype = shot.get("subtype") or ""
                observed, matches = (
                    subtype.strip().lower() not in ("", "unknown"),
                    bool(PULL_UP.search(subtype)),
                )
            else:
                observed, matches = classified, classification == shot_type
            if is_player and include_player_game:
                total["offense"] += 1
                tracked["offense"] += classified
                player.add(gid, shot, observed, matches)
            position = positions.get(team, {}).get(shooter, "")
            if not position:
                unknown_positions["league"] += 1
                if allowed:
                    unknown_positions["defense"] += 1
            if shooters in roles and position != roles[shooters]:
                continue
            if shot_type != "all" and opponent:
                all_defense_sample = all_allowed if allowed else all_other_defenses
                all_defense_sample.add(gid, shot, True, True)
            if shooter != scenario.player_id:
                player_peers.add(gid, shot, observed, matches)
            if allowed:
                total["defense"] += 1
                tracked["defense"] += classified
                defense.add(gid, shot, observed, matches)
            else:
                other_defenses.add(gid, shot, observed, matches)
    box_stats = (
        box_matchups(boxes, eligible, game, opponent, scenario, player_game_ids, shots_by_game)
        if boxes is not None
        else {}
    )
    if box_stats:
        destinations = [
            {
                "recipient": named.get(r["recipient_id"], r["recipient_id"]),
                "zone": r["zone"],
                "assists": r["assists"],
            }
            for r in box_stats["assists"]["recipients"]
        ]
    else:
        destinations = [
            {"recipient": named.get(pid, pid), "zone": z, "assists": n}
            for (pid, z), n in receivers.most_common()
        ]
    return {
        "season": season,
        "threes": three_matchup(boxes, eligible, feeds, opponent, scenario, player_game_ids, classes)
        if boxes is not None else None,
        "scoring": box_stats.get("points"),
        "assists": box_stats.get("assists") if opponent else None,
        "player_assists": box_stats["assists"]["player"] if box_stats else None,
        "rebounding": {
            "rebounds": box_stats["rebounds"],
            "rebound_chances": box_stats["rebound_chances"],
        }
        if opponent and box_stats
        else None,
        "shot_type": shot_type,
        "shooters": shooters,
        "classified": dict(tracked),
        "all_attempts": dict(total),
        "unknown_position_attempts": dict(unknown_positions),
        "opponent": opponent["abbreviation"] if opponent else None,
        "player_games": len(player.located_by_game),
        "opponent_games": len(defense.located_by_game),
        "attempts": player.attempts.total(),
        "allowed": defense.attempts.total(),
        "unlocated": player.attempts[None],
        "unlocated_allowed": defense.attempts[None],
        "samples": {
            k: s.coverage()
            for k, s in (
                ("player", player),
                ("defense", defense),
                ("player_peers", player_peers),
                ("other_defenses", other_defenses),
                ("all_allowed", all_allowed),
            )
        },
        "zones": [
            {
                "zone": z,
                "attempts": player.attempts[z],
                "made": player.makes[z],
                "allowed": defense.attempts[z],
                "allowed_made": defense.makes[z],
                "player": player.zone(z, player_peers),
                "defense": defense.zone(z, other_defenses),
                "all_types_allowed": all_allowed.zone(z, all_other_defenses)
                if shot_type != "all" and opponent
                else None,
            }
            for z in ZONES
        ],
        "destinations": destinations,
    }
