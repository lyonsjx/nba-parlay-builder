"""Compare box-score threes and measured shooting splits at player-game grain."""

from collections import Counter, defaultdict

from .scoring import POSITIONS, complete_roster, primary_position
from .shooting_feed import DISTANCE, STYLE, ZONES, game_partition

DIMENSIONS = {
    "box": ("all",),
    "zones": (*ZONES.values(), "unknown"),
    "style": (*STYLE, "other"),
    "distance": (*DISTANCE, "unknown"),
}


def chart_counts(events):
    counts = defaultdict(dict)
    for team, player, made, zone in events.values():
        bucket = counts[team, player].setdefault(zone, [0, 0])
        bucket[0] += made
        bucket[1] += 1
    return counts


def partition(counts, box, remainder):
    """Reject contradictory counts; explicitly account for unclassified makes and misses."""
    made = box[0] - sum(pair[0] for pair in counts.values())
    attempts = box[1] - sum(pair[1] for pair in counts.values())
    if not 0 <= made <= attempts:
        return None
    result = dict(counts)
    m, a = result.get(remainder, (0, 0))
    result[remainder] = (m + made, a + attempts)
    return result


def overlap_bounds(full, tagged):
    """Bound the cross-tab per player-game, separately for makes and misses."""
    if "zones" not in full or "style" not in full:
        return None
    bounds = Counter()
    for outcome in ("made", "missed"):

        def count(pair, side=outcome):
            return pair[0] if side == "made" else pair[1] - pair[0]

        zones = Counter({z: count(v) for z, v in full["zones"].items()})
        styles = Counter({s: count(v) for s, v in full["style"].items()})
        exact = Counter()
        for zone, style, made in tagged:
            if made == (outcome == "made"):
                zones[zone] -= 1
                styles[style] -= 1
                exact[zone, style] += 1
        if any(n < 0 for n in (*zones.values(), *styles.values())):
            return None
        remaining = zones.total()
        for zone, n in zones.items():
            if zone == "unknown" or not (n or tagged):
                continue
            for style in STYLE:
                certain = exact[zone, style]
                bounds[style, zone, outcome, "low"] = certain + max(0, n + styles[style] - remaining)
                bounds[style, zone, outcome, "high"] = certain + min(n, styles[style])
    return bounds


class Overlap:
    def __init__(self):
        self.counts = Counter()
        self.attempts = self.appearances = 0

    def add(self, p, bounds):
        self.counts.update(bounds)
        self.attempts += p.three_attempts
        self.appearances += 1

    def report(self):
        rows = {}
        for style in STYLE:
            rows[style] = {}
            for zone in ZONES.values():
                made = [self.counts[style, zone, "made", k] for k in ("low", "high")]
                missed = [self.counts[style, zone, "missed", k] for k in ("low", "high")]
                rows[style][zone] = {"made": made, "attempts": [m + n for m, n in zip(made, missed)]}
        return {"rows": rows, "attempts": self.attempts, "appearances": self.appearances}


def player_splits(p, daily, locations, has_chart, tracked_game, unique):
    box = (p.three_made, p.three_attempts)
    breakdown = {"box": {"all": box}}
    key = (p.team_id, p.player_id)
    if has_chart:
        zones = partition(locations.get(key, {}), box, "unknown")
        if zones is not None:
            breakdown["zones"] = zones
    if not unique or not tracked_game:
        return breakdown
    overall = daily.get("overall", {}).get(p.player_id)
    # These NBA dashboards list a player's LAST team. A game-keyed chart verifies traded shooters.
    if overall:
        if overall[0] != p.team_id and key not in locations:
            return breakdown
        if partition({"tracked": overall[1:]}, box, "unknown") is None:
            return breakdown
    elif box[1]:
        return breakdown

    for dimension, kinds, remainder in (("style", STYLE, "other"), ("distance", DISTANCE, "unknown")):
        if not all(k in daily for k in kinds):
            continue
        counts = {}
        for kind in kinds:
            row = daily[kind].get(p.player_id)
            if row is not None:
                if not overall or row[0] != overall[0]:
                    break
                counts[kind] = row[1:]
        else:
            measured = overall[1:] if overall else (0, 0)
            if partition(counts, measured, remainder) is not None:
                values = partition(counts, box, remainder)
                breakdown[dimension] = values
    return breakdown


class Sample:
    def __init__(self):
        self.games = set()
        self.appearances = 0
        self.minutes = 0
        self.fga = 0
        self.makes = Counter()
        self.attempts = Counter()
        self.team_games = self.possessions = 0
        self.team_attempts, self.team_makes = Counter(), Counter()

    def add_team(self, poss, samples):
        if not poss:
            return
        self.team_games += 1
        self.possessions += poss
        for counts in samples:
            for category, (m, a) in counts.items():
                self.team_makes[category] += m
                self.team_attempts[category] += a

    def add(self, p, counts):
        self.games.add((p.game_id, p.team_id))
        self.appearances += 1
        self.minutes += p.minutes
        self.fga += p.two_attempts + p.three_attempts
        for category, (made, attempts) in counts.items():
            self.makes[category] += made
            self.attempts[category] += attempts

    def report(self, categories):
        total = self.attempts.total()
        return {
            "games": len(self.games),
            "appearances": self.appearances,
            "minutes": self.minutes,
            "team_games": self.team_games,
            "possessions": self.possessions,
            "attempts": total,
            "made": self.makes.total(),
            "classified": total - self.attempts["unknown"] - self.attempts["other"],
            "three_attempt_rate": total / self.fga if self.fga else None,
            "rows": {
                k: {
                    "made": self.makes[k],
                    "attempts": self.attempts[k],
                    "pct": self.makes[k] / self.attempts[k] if self.attempts[k] else None,
                    "share": self.attempts[k] / total if total else None,
                    "a36": 36 * self.attempts[k] / self.minutes if self.minutes else None,
                    "m36": 36 * self.makes[k] / self.minutes if self.minutes else None,
                    "a100": 100 * self.team_attempts[k] / self.possessions if self.possessions else None,
                    "m100": 100 * self.team_makes[k] / self.possessions if self.possessions else None,
                    "a_team_game": self.team_attempts[k] / self.team_games if self.team_games else None,
                    "m_team_game": self.team_makes[k] / self.team_games if self.team_games else None,
                }
                for k in categories
            },
        }


def three_matchup(boxes, games, feeds, opponent, scenario, player_game_ids, classes):
    player = defaultdict(Sample)
    cohorts = {
        name: defaultdict(lambda: defaultdict(Sample)) for name in ("opponent", "league", "peers")
    }
    overlaps = defaultdict(Overlap)
    missing_boxes = Counter()
    identities = Counter(
        (game_partition(g), p.player_id)
        for gid, g in games.items()
        for p in boxes.get(gid, ())
        if p.game_id == gid
    )
    for gid, g in games.items():
        part = game_partition(g)
        daily = feeds.get(part, {})
        chart = daily.get("chart", {}).get(gid, {})
        locations = chart_counts(chart)
        tags = defaultdict(list)
        if classes:
            styles = {"catch_and_shoot": "catch", "pull_up": "pull", "other": "other"}
            for event, (tid, pid, made, zone) in chart.items():
                style = styles.get(classes.get((gid, event, tid, pid)))
                if style:
                    tags[tid, pid].append((zone, style, made))
        logs = boxes.get(gid, ())
        known = daily.get("overall", {})
        tracked_game = any(
            p.player_id in known
            and (known[p.player_id][0] == p.team_id or (p.team_id, p.player_id) in locations)
            and identities[part, p.player_id] == 1
            for p in logs
        )
        for side, other in (("home", "away"), ("away", "home")):
            team = g[side]
            tid = team["id"]
            against = "opponent" if opponent and g[other]["id"] == opponent["id"] else "league"
            players = [p for p in logs if p.game_id == gid and p.team_id == tid]
            if not complete_roster(g, team, players):
                missing_boxes[against] += 1
                continue
            attempts = sum(p.three_attempts for p in players)
            makes = sum(p.three_made for p in players)
            if "three_made" in team and "three_attempts" in team:
                verified = (makes, attempts) == (team["three_made"], team["three_attempts"])
            else:
                verified = sum(p.points for p in players) == team.get("score")
            if not verified:
                missing_boxes[against] += 1
                continue
            role_samples = defaultdict(list)
            for p in players:
                role = primary_position(g, tid, p.player_id) or "unknown"
                selected = tid == scenario.team_id and p.player_id == scenario.player_id
                include = (
                    selected
                    and p.player_id not in p.early_exit_ids
                    and (player_game_ids is None or gid in player_game_ids)
                )
                splits = player_splits(
                    p, daily, locations, bool(chart), tracked_game, identities[part, p.player_id] == 1
                )
                overall = known.get(p.player_id)
                full = {
                    dim: counts
                    for dim, counts in splits.items()
                    if not counts.get("unknown", (0, 0))[1]
                    and (
                        dim != "style"
                        or not p.three_attempts
                        or (overall and overall[1:] == [p.three_made, p.three_attempts])
                    )
                }
                role_samples[role].append(full)
                role_samples["all"].append(full)
                bounds = overlap_bounds(full, tags.get((tid, p.player_id), ()))
                if bounds is not None:
                    if include:
                        overlaps["player", "all"].add(p, bounds)
                    for position in ("all", role):
                        overlaps[against, position].add(p, bounds)
                        if p.player_id != scenario.player_id:
                            overlaps["peers", position].add(p, bounds)
                for dim, counts in splits.items():
                    if include:
                        player[dim].add(p, counts)
                    for position in ("all", role):
                        cohorts[against][position][dim].add(p, counts)
                        if p.player_id != scenario.player_id:
                            cohorts["peers"][position][dim].add(p, counts)
            poss = daily.get("possessions", {}).get(gid, {}).get(tid)
            for role in ("all", *POSITIONS):
                if role != "all" and role_samples.get("unknown"):
                    continue
                subset = role_samples[role]
                for dim in DIMENSIONS:
                    if all(dim in s for s in subset) and any(dim in s for s in role_samples["all"]):
                        cohorts[against][role][dim].add_team(poss, (s[dim] for s in subset))

    def report(samples, name, role):
        return {
            **{dim: samples[dim].report(categories) for dim, categories in DIMENSIONS.items()},
            "overlap": overlaps[name, role].report(),
        }

    return {
        "opponent": opponent["abbreviation"] if opponent else None,
        "player": report(player, "player", "all"),
        "missing_boxes": dict(missing_boxes),
        **{
            ("opponent_samples" if k == "opponent" else k): {
                role: report(group[role], k, role) for role in ("all", *POSITIONS, "unknown")
            }
            for k, group in cohorts.items()
            if opponent or k == "peers"
        },
    }
