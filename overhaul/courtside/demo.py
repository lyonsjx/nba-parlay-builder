"""Invented fixtures for local interaction checks, never historical NBA evidence."""

from dataclasses import asdict
from datetime import timedelta
from random import Random

from .domain import GameLog, Leg, Market, PairQuote, utc


def demo_bundle(as_of: str) -> dict:
    now, rng = utc(as_of), Random(46)
    logs, markets, quotes = [], [], []
    for number, name in enumerate(("Sample Guard", "Sample Wing", "Sample Center")):
        player, team = f"sample-{number}", f"sample-team-{number}"
        for i in range(60):
            played = now - timedelta(days=120 - 2 * i)
            wing_out, big_out = i % 5 == 0, i % 9 == 0
            minutes = 28 + 4 * wing_out + 2 * big_out + rng.randint(-3, 3)
            three = rng.randint(0, 4) + int(wing_out)
            two = rng.randint(3, 7) + int(wing_out)
            free = rng.randint(1, 5)
            logs.append(
                asdict(
                    GameLog(
                        game_id=f"sample-history-{number}-{i}",
                        player_id=player,
                        team_id=team,
                        played_at=played.isoformat(),
                        available_at=(played + timedelta(hours=4)).isoformat(),
                        minutes=minutes,
                        two_made=two,
                        two_attempts=two + rng.randint(4, 9),
                        three_made=three,
                        three_attempts=three + rng.randint(2, 6),
                        ft_made=free,
                        ft_attempts=free + rng.randint(0, 2),
                        rebounds=rng.randint(3, 7) + int(big_out) * 2,
                        assists=rng.randint(3, 7) + int(wing_out) * 2,
                        teammate_status={
                            "rotation-wing": "out" if wing_out else "played",
                            "rotation-big": "out" if big_out else "played",
                        },
                        touches=minutes * 2.1,
                        potential_assists=9 + wing_out * 4 + rng.randint(0, 5),
                        rebound_chances=9 + big_out * 4 + rng.randint(0, 5),
                        source="invented demonstration",
                    )
                )
            )
        player_markets = []
        for stat, line in (("points", 22.5), ("assists", 5.5), ("rebounds", 5.5), ("threes", 2.5)):
            item = Market(
                f"sample-{number}-{stat}",
                f"sample-game-{number}",
                player,
                name,
                team,
                "Sample book",
                stat,
                line,
                1.91,
                1.91,
                now.isoformat(),
                (now + timedelta(hours=3)).isoformat(),
                "invented demonstration",
            )
            player_markets.append(item)
            markets.append(asdict(item))
        for secondary in player_markets[1:]:
            for first_side in ("over", "under"):
                for second_side in ("over", "under"):
                    first, second = Leg(player_markets[0], first_side), Leg(secondary, second_side)
                    quotes.append(
                        asdict(
                            PairQuote(
                                f"sample-quote-{number}-{secondary.stat}-{first_side}-{second_side}",
                                "Sample book",
                                (first.key, second.key),
                                2.8,
                                now.isoformat(),
                                (now + timedelta(minutes=15)).isoformat(),
                                "invented demonstration",
                            )
                        )
                    )
    return {"schema_version": 1, "synthetic": True, "logs": logs, "markets": markets, "quotes": quotes}
