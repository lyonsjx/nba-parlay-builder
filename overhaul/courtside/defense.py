"""Pregame opponent allowances matched to a player's position and measured shot/assist mix."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from statistics import mean

from .assists import assisted_baskets_by_team
from .domain import utc
from .scoring import complete_roster, primary_position
from .shooting_feed import game_partition
from .spatial import ZONES
from .threes import chart_counts, player_splits


@dataclass
class Exposure:
    minutes: float = 0
    attempts: Counter = field(default_factory=Counter)
    makes: Counter = field(default_factory=Counter)

    def add(self, minutes, bins):
        self.minutes += minutes
        for zone, (makes, attempts) in bins.items():
            self.attempts[zone] += attempts
            self.makes[zone] += makes


# Volumes for the same outcome are alternative measurements of the matchup.
# Average them rather than compounding e.g. corner threes and catch-and-shoot threes.
VIEWS = {
    "two_attempts": ("twos", "two_zones"),
    "three_attempts": ("threes", "three_zones", "three_style"),
    "ft_attempts": ("free_throws",),
    "rebounds": ("rebounds", "rebound_chances"),
    "assists": ("assists", "assist_zones", "potential_assists"),
}


def component(mix, defense, league):
    """Compare per-minute opportunities and shooting percentage to other teams."""
    peer_minutes = league.minutes - defense.minutes
    if not (defense.minutes and peer_minutes and mix.attempts.total()):
        return None
    volume, accuracy = 0.0, 0.0
    for zone, attempts in mix.attempts.items():
        peer_attempts = league.attempts[zone] - defense.attempts[zone]
        if not peer_attempts:
            continue
        share = attempts / mix.attempts.total()
        peer_rate = peer_attempts / peer_minutes
        allowed = defense.attempts[zone]
        # Prior exposure keeps early-season and rare-zone effects close to zero.
        volume += (
            share * (allowed / peer_rate - defense.minutes) / (defense.minutes + 720)
        )
        peer_pct = (league.makes[zone] - defense.makes[zone]) / peer_attempts
        accuracy += share * (defense.makes[zone] - peer_pct * allowed) / (allowed + 100)
    return volume, accuracy


def scope(game):
    return game["season"], game_partition(game)[2]


class DefenseHistory:
    def __init__(self):
        self.players = defaultdict(Exposure)
        self.allowed = defaultdict(Exposure)
        self.league = defaultdict(Exposure)

    def add(self, game, rows, shots, daily, identities):
        group = scope(game)
        tid_pid_zones = defaultdict(lambda: defaultdict(lambda: [0, 0]))
        chart = daily.get("chart", {}).get(game["id"])
        locations = chart_counts(chart or {})
        for shot in shots:
            zone = shot["zone"]
            official = (chart or {}).get(str(shot["event_id"]))
            if official and official[:3] == [
                shot["team"],
                shot["shooter"],
                int(shot["made"]),
            ]:
                zone = official[3]
            if zone in ZONES[:3]:
                counts = tid_pid_zones[shot["team"], shot["shooter"]][zone]
                counts[0] += int(shot["made"])
                counts[1] += 1
        assisted = assisted_baskets_by_team(shots)
        tracked = any(
            p.player_id in daily.get("overall", {})
            and identities[p.player_id] == 1
            and (
                daily["overall"][p.player_id][0] == p.team_id
                or (p.team_id, p.player_id) in locations
            )
            for p in rows
        )
        for side, other in (("home", "away"), ("away", "home")):
            team, opp = game[side], game[other]["id"]
            tid = team["id"]
            players = [p for p in rows if p.team_id == tid and p.game_id == game["id"]]
            if not complete_roster(game, team, players) or sum(
                p.points for p in players
            ) != team.get("score"):
                continue
            invalid_views = set()
            for key, stat, affected in (
                (
                    "player_assists",
                    "assists",
                    ("assists", "assist_zones", "potential_assists"),
                ),
                ("player_rebounds", "rebounds", ("rebounds", "rebound_chances")),
                ("three_made", "three_made", ("threes", "three_zones", "three_style")),
                (
                    "three_attempts",
                    "three_attempts",
                    ("threes", "three_zones", "three_style"),
                ),
            ):
                if (
                    team.get(key) is not None
                    and sum(getattr(p, stat) for p in players) != team[key]
                ):
                    invalid_views.update(affected)
            for p in players:
                pid = p.player_id
                role = primary_position(game, tid, pid)
                views = {
                    "twos": {"all": (p.two_made, p.two_attempts)},
                    "threes": {"all": (p.three_made, p.three_attempts)},
                    "free_throws": {"all": (0, p.ft_attempts)},
                    "assists": {"all": (0, p.assists)},
                    "rebounds": {"all": (0, p.rebounds)},
                }
                for name in ("potential_assists", "rebound_chances"):
                    value = getattr(p, name)
                    if value is not None:
                        views[name] = {"all": (0, value)}
                zones = tid_pid_zones[tid, pid]
                if (
                    sum(v[0] for v in zones.values()),
                    sum(v[1] for v in zones.values()),
                ) == (p.two_made, p.two_attempts):
                    views["two_zones"] = zones
                dest = Counter()
                for (receiver, zone), count in (
                    assisted.get(tid, {}).get(pid, {}).items()
                ):
                    if zone in ZONES and receiver in game["rosters"][tid]:
                        dest[zone] += count
                if dest.total() == p.assists:
                    views["assist_zones"] = {z: (0, n) for z, n in dest.items()}
                splits = player_splits(
                    p,
                    daily,
                    locations,
                    chart is not None,
                    tracked,
                    identities[pid] == 1,
                )
                for name, key in (("three_zones", "zones"), ("three_style", "style")):
                    if key in splits and not splits[key].get("unknown", (0, 0))[1]:
                        views[name] = splits[key]
                for view, bins in views.items():
                    if view in invalid_views:
                        continue
                    self.players[group, tid, pid, view].add(p.minutes, bins)
                    for cohort in ("all", role) if role else ("all",):
                        self.allowed[group, opp, cohort, view].add(p.minutes, bins)
                        self.league[group, cohort, view].add(p.minutes, bins)

    def estimate(self, game, tid, pid):
        if not game or tid not in (game["home"]["id"], game["away"]["id"]):
            return None
        opp = game["away"] if game["home"]["id"] == tid else game["home"]
        group, role = scope(game), primary_position(game, tid, pid) or "all"
        factors, accuracy, inputs = {}, {}, {}
        for field_name, views in VIEWS.items():
            estimates = []
            for view in views:
                mix = self.players.get((group, tid, pid, view))
                if not mix:
                    continue
                for cohort in dict.fromkeys((role, "all")):
                    defense = self.allowed.get((group, opp["id"], cohort, view))
                    league = self.league.get((group, cohort, view))
                    signal = (
                        component(mix, defense, league) if defense and league else None
                    )
                    if signal is not None:
                        estimates.append(signal)
                        inputs[view] = {
                            "position": cohort,
                            "opponent_minutes": round(defense.minutes, 1),
                            "player_minutes": round(mix.minutes, 1),
                        }
                        break
            if estimates:
                # Conservative paper-model settings, fixed before comparison with later games.
                factors[field_name] = 1 + max(
                    -0.15, min(0.15, 0.5 * mean(x[0] for x in estimates))
                )
                if field_name in ("two_attempts", "three_attempts"):
                    accuracy[field_name] = max(
                        -0.035, min(0.035, 0.5 * mean(x[1] for x in estimates))
                    )
        return {
            "opponent": opp["abbreviation"],
            "opponent_id": opp["id"],
            "volume": factors,
            "fg_pct_delta": accuracy,
            "inputs": inputs,
        }


def historical_batches(store, contexts, boxes, as_of):
    """Yield finals in date batches. All versions must have arrived by as_of."""
    finals = [
        g
        for g in contexts
        if g["status"] == 3 and utc(g["startsAt"]) < utc(as_of) and boxes.get(g["id"])
    ]
    feeds = {
        season: store.shooting(season, as_of)
        for season in {g["season"] for g in finals}
    }
    shots = {gid: s for gid, _, s in store.nba_snapshots(as_of, "shots")}
    days = defaultdict(list)
    appearances = defaultdict(Counter)
    for g in finals:
        part = game_partition(g)
        appearances[part].update(p.player_id for p in boxes[g["id"]])
        days[part[0]].append(
            (
                g,
                boxes[g["id"]],
                shots.get(g["id"], []),
                feeds[g["season"]].get(part, {}),
                appearances[part],
            )
        )
    return sorted(days.items())


def current_defense(store, contexts, boxes, as_of):
    history = DefenseHistory()
    for _, games in historical_batches(store, contexts, boxes, as_of):
        for args in games:
            history.add(*args)
    return history
