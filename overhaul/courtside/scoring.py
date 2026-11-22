"""Observed full-game points by the scorer's primary NBA position."""

from collections import Counter
from dataclasses import dataclass, field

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
class PointsAllowed:
    games: int = 0
    fully_positioned_games: int = 0
    unavailable_games: int = 0
    points: Counter = field(default_factory=Counter)
    minutes: Counter = field(default_factory=Counter)

    def add(self, game, team, players):
        # Only an NBA team's own complete, reconciled scoring box can describe the opposing defense.
        ids = {p.player_id for p in players}
        recorded_teammates = {
            pid for p in players for pid, status in p.teammate_status.items() if status == "played"
        }
        if (
            not players
            or len(ids) != len(players)
            or not ids.issubset(game["rosters"].get(team["id"], {}))
            or not recorded_teammates.issubset(ids)
            or sum(p.points for p in players) != team.get("score")
        ):
            self.unavailable_games += 1
            return False
        self.games += 1
        game_points = Counter()
        for p in players:
            role = primary_position(game, team["id"], p.player_id) or "unknown"
            game_points[role] += p.points
            self.minutes[role] += p.minutes
            self.minutes["all"] += p.minutes
        self.points.update(game_points)
        self.points["all"] += team["score"]
        if "unknown" not in game_points:
            self.fully_positioned_games += 1
        return True

    def sample(self, position):
        points = self.points[position]
        minutes = self.minutes[position]
        # Unassigned points can belong to any one position. These are data bounds, not a forecast.
        unassigned = 0 if position == "all" else self.points["unknown"]
        return {
            "points": points,
            "minutes": minutes,
            "per_game_min": points / self.games if self.games else None,
            "per_game_max": (points + unassigned) / self.games if self.games else None,
            "per_36": 36 * self.points[position] / minutes if minutes else None,
        }

    def coverage(self):
        return {
            "games": self.games,
            "fully_positioned_games": self.fully_positioned_games,
            "unavailable_games": self.unavailable_games,
            "unassigned_points": self.points["unknown"],
            "unassigned_minutes": self.minutes["unknown"],
        }


def points_matchup(boxes, finals, target, opponent, scenario, player_game_ids):
    defense, elsewhere = PointsAllowed(), PointsAllowed()
    player_points = player_minutes = player_games = 0
    for gid, game in finals.items():
        rows = boxes.get(gid, ())
        for side, other_side in (("home", "away"), ("away", "home")):
            team = game[side]
            sample = defense if game[other_side]["id"] == opponent["id"] else elsewhere
            players = [r for r in rows if r.team_id == team["id"] and r.game_id == gid]
            verified = sample.add(game, team, players)
            if (
                verified
                and team["id"] == scenario.team_id
                and (player_game_ids is None or gid in player_game_ids)
            ):
                player = next((p for p in players if p.player_id == scenario.player_id), None)
                if player and player.player_id not in player.early_exit_ids:
                    player_games += 1
                    player_points += player.points
                    player_minutes += player.minutes
    return {
        "opponent": opponent["abbreviation"],
        "player": {
            "position": primary_position(target, scenario.team_id, scenario.player_id),
            "games": player_games,
            "points": player_points,
            "minutes": player_minutes,
            "per_game": player_points / player_games if player_games else None,
            "per_36": 36 * player_points / player_minutes if player_minutes else None,
        },
        "rows": [
            {
                "position": position,
                "opponent": defense.sample(position),
                "league": elsewhere.sample(position),
            }
            for position in ("all", *POSITIONS)
        ],
        "coverage": {"opponent": defense.coverage(), "league": elsewhere.coverage()},
    }
