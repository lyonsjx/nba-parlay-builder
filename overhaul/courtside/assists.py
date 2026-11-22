"""Assist destinations from verified assisted made-shot events, not passer locations."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from .domain import utc
from .spatial import ZONES


@dataclass(frozen=True)
class AssistedShot:
    game_id: str
    event_id: str
    shooter_id: str
    assister_id: str | None
    made: bool
    zone: str | None
    available_at: str
    source: str

    def __post_init__(self):
        if not self.game_id or not self.event_id or not self.shooter_id or not self.source:
            raise ValueError("Shot event identity and provenance are required")
        if self.zone is not None and self.zone not in ZONES:
            raise ValueError("Unknown shot zone")
        if self.assister_id == self.shooter_id:
            raise ValueError("A player cannot assist their own basket")
        utc(self.available_at)


def assist_destinations(events: list[AssistedShot], player_id: str, *, as_of: str) -> dict:
    latest = {}
    for event in events:
        if utc(event.available_at) > utc(as_of):
            continue
        key = (event.game_id, event.event_id)
        previous = latest.get(key)
        if previous is None or utc(event.available_at) > utc(previous.available_at):
            latest[key] = event
        elif event.available_at == previous.available_at and event != previous:
            raise ValueError("Conflicting shot-event snapshots")
    assisted = [event for event in latest.values() if event.made and event.assister_id == player_id]
    known = [event for event in assisted if event.zone is not None]
    counts = {}
    for event in known:
        key = (event.shooter_id, event.zone)
        counts[key] = counts.get(key, 0) + 1
    return {
        "player_id": player_id,
        "recorded_assists": len(assisted),
        "located_assists": len(known),
        "coverage": len(known) / len(assisted) if assisted else 0,
        "destinations": [
            {
                "recipient_id": recipient,
                "zone": zone,
                "assists": count,
                "share_of_located_assists": count / len(known),
            }
            for (recipient, zone), count in sorted(counts.items())
        ],
        "pass_release_location_available": False,
        "includes_missed_potential_assists": False,
    }


def assisted_baskets_by_team(shots):
    """Count unique assisted makes; conflicting versions of an event have no usable destination."""
    events = {}
    for shot in shots:
        event = shot.get("event_id")
        if event is None or event == "":
            continue
        event = str(event)
        play = (shot["team"], shot["made"], shot["passer"], shot["shooter"], shot["zone"])
        events[event] = play if events.get(event, play) == play else None
    baskets = defaultdict(lambda: defaultdict(Counter))
    for play in events.values():
        if play is not None:
            team, made, passer, scorer, zone = play
            if made and passer and passer != scorer:
                baskets[team][passer][scorer, zone if zone in ZONES else None] += 1
    return baskets


class AssistLocations:
    def __init__(self):
        self.by_position = {side: defaultdict(Counter) for side in ("opponent", "league")}
        self.player_baskets = Counter()
        self.player_zones = Counter()

    def add(self, side, positions, baskets, players, selected_player):
        for player in players:
            passer = player.player_id
            if passer not in baskets:
                continue
            counts = {key: n for key, n in baskets[passer].items() if key[0] in positions}
            if sum(counts.values()) > player.assists:
                continue
            for (scorer, zone), count in counts.items():
                if zone is not None:
                    self.by_position[side]["all"][zone] += count
                    self.by_position[side][positions[passer]][zone] += count
                if selected_player is not None and selected_player.player_id == passer:
                    self.player_baskets[scorer, zone] += count
                    if zone is not None:
                        self.player_zones[zone] += count

    @staticmethod
    def coverage(counts, credited):
        located = counts.total()
        return {
            "located": located,
            "unresolved": credited - located,
            "zones": {z: counts[z] for z in ZONES},
        }

    def attach(self, report):
        player = report["player"]
        player["locations"] = self.coverage(self.player_zones, player["assists"])
        for row in report["rows"]:
            for side in ("opponent", "league"):
                sample = row[side]
                sample["locations"] = self.coverage(
                    self.by_position[side][row["position"]], sample["assists"]
                )
        report["recipients"] = [
            {"recipient_id": pid, "zone": zone, "assists": n}
            for (pid, zone), n in self.player_baskets.most_common()
        ]
