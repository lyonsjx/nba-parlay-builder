"""Assist destinations from verified assisted made-shot events, not passer locations."""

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
