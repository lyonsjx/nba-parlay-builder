"""Observed production and opportunities by the player's primary NBA position."""

from collections import Counter
from dataclasses import dataclass, field

from .assists import AssistLocations, assisted_baskets_by_team

POSITIONS = ("guard", "forward", "center")
PRIMARY = {
    "G": "guard",
    "PG": "guard",
    "SG": "guard",
    "GUARD": "guard",
    "F": "forward",
    "SF": "forward",
    "PF": "forward",
    "FORWARD": "forward",
    "C": "center",
    "CENTER": "center",
}


def primary_position(game, team_id, player_id):
    for source in ("roster_positions", "positions"):
        label = game.get(source, {}).get(team_id, {}).get(player_id) or ""
        position = PRIMARY.get(label.upper().partition("-")[0].strip())
        if position:
            return position
    return None


@dataclass
class PositionTotals:
    stat: str
    games: int = 0  # Team-games with a measurement for every participant.
    partial_games: int = 0
    missing_games: int = 0
    unavailable_boxes: int = 0
    fully_positioned_games: int = 0
    values: Counter = field(default_factory=Counter)
    minutes: Counter = field(default_factory=Counter)
    full_game_values: Counter = field(default_factory=Counter)

    def add(self, players, positions):
        game_values = Counter()
        measured = 0
        for p in players:
            value = getattr(p, self.stat)
            if value is None:
                continue
            measured += 1
            role = positions[p.player_id]
            game_values[role] += value
            self.minutes[role] += p.minutes
            self.minutes["all"] += p.minutes
        game_values["all"] = sum(game_values.values())
        self.values.update(game_values)
        if measured == len(players):
            self.games += 1
            self.full_game_values.update(game_values)
            if "unknown" not in game_values:
                self.fully_positioned_games += 1
        elif measured:
            self.partial_games += 1
        else:
            self.missing_games += 1

    def sample(self, role):
        total = self.full_game_values[role]
        unassigned = 0 if role == "all" else self.full_game_values["unknown"]
        minutes = self.minutes[role]
        return {
            self.stat: None if self.stat == "rebound_chances" and not minutes else self.values[role],
            "minutes": minutes,
            "per_game_min": total / self.games if self.games else None,
            "per_game_max": (total + unassigned) / self.games if self.games else None,
            "per_36": 36 * self.values[role] / minutes if minutes else None,
        }

    def coverage(self):
        result = {
            "games": self.games,
            "fully_positioned_games": self.fully_positioned_games,
            "unavailable_games": self.unavailable_boxes,
            f"unassigned_{self.stat}": self.values["unknown"],
            "unassigned_minutes": self.minutes["unknown"],
        }
        if self.stat == "rebound_chances":
            result.update(partial_games=self.partial_games, missing_games=self.missing_games)
        return result


def complete_roster(game, team, players):
    ids = {p.player_id for p in players}
    played = {pid for p in players for pid, status in p.teammate_status.items() if status == "played"}
    return (
        bool(players)
        and len(ids) == len(players)
        and played <= ids <= game["rosters"].get(team["id"], {}).keys()
    )


def player_sample(players, stat, position):
    known = [p for p in players if getattr(p, stat) is not None]
    total = sum(getattr(p, stat) for p in known)
    minutes = sum(p.minutes for p in known)
    return {
        "position": position,
        "games": len(known),
        stat: None if stat == "rebound_chances" and not known else total,
        "minutes": minutes,
        "per_game": total / len(known) if known else None,
        "per_36": 36 * total / minutes if minutes else None,
    }


def box_matchups(boxes, finals, target, opponent, scenario, player_game_ids, shots_by_game):
    stats = ("points", "rebounds", "rebound_chances", "assists") if opponent else ("assists",)
    locations = AssistLocations()
    samples = {
        stat: {"opponent": PositionTotals(stat), "league": PositionTotals(stat)} for stat in stats
    }
    player_rows = {stat: [] for stat in stats}
    for gid, game in finals.items():
        include_player = player_game_ids is None or gid in player_game_ids
        if not opponent and (not include_player or scenario.team_id not in game["rosters"]):
            continue
        rows = boxes.get(gid, ())
        baskets = assisted_baskets_by_team(shots_by_game.get(gid, ()))
        for side, other_side in (("home", "away"), ("away", "home")):
            team = game[side]
            tid = team["id"]
            if not opponent and tid != scenario.team_id:
                continue
            cohort = "opponent" if opponent and game[other_side]["id"] == opponent["id"] else "league"
            players = [p for p in rows if p.team_id == tid and p.game_id == gid]
            complete = complete_roster(game, team, players)
            score_ok = complete and sum(p.points for p in players) == team.get("score")
            # Older snapshots use participant records reconciled to the team score.
            rebound_total = team.get("player_rebounds")
            rebounds_ok = (
                score_ok
                if rebound_total is None
                else complete and sum(p.rebounds for p in players) == rebound_total
            )
            assist_total = team.get("player_assists")
            assists_ok = (
                score_ok
                if assist_total is None
                else complete and sum(p.assists for p in players) == assist_total
            )
            verified = {
                "points": score_ok,
                "rebounds": rebounds_ok,
                "rebound_chances": rebounds_ok,
                "assists": assists_ok,
            }
            positions = {
                p.player_id: primary_position(game, tid, p.player_id) or "unknown" for p in players
            }
            player = None
            if tid == scenario.team_id and include_player:
                player = next(
                    (
                        p
                        for p in players
                        if p.player_id == scenario.player_id and p.player_id not in p.early_exit_ids
                    ),
                    None,
                )
            for stat in stats:
                sample = samples[stat][cohort]
                if verified[stat]:
                    sample.add(players, positions)
                    if player is not None:
                        player_rows[stat].append(player)
                else:
                    sample.unavailable_boxes += 1
            if assists_ok:
                locations.add(cohort, positions, baskets.get(tid, {}), players, player)
    position = primary_position(target, scenario.team_id, scenario.player_id) if target else None
    reports = {
        stat: {
            "opponent": opponent["abbreviation"] if opponent else None,
            "player": player_sample(player_rows[stat], stat, position),
            "rows": [
                {"position": role, **{name: s.sample(role) for name, s in cohorts.items()}}
                for role in ("all", *POSITIONS)
            ],
            "coverage": {name: s.coverage() for name, s in cohorts.items()},
        }
        for stat, cohorts in samples.items()
    }
    locations.attach(reports["assists"])
    return reports
