from __future__ import annotations

from math import floor, isfinite, sqrt

from .domain import Leg, Market, PairQuote


def american_to_decimal(value: float) -> float:
    if not isfinite(value) or abs(value) < 100:
        raise ValueError("American odds must be <= -100 or >= +100")
    return 1 + (value / 100 if value > 0 else 100 / -value)


def two_sided_reference(over_odds: float, under_odds: float) -> dict:
    over, under = 1 / over_odds, 1 / under_odds
    total = over + under
    return {
        "overround": total - 1,
        "over": over / total,
        "under": under / total,
    }


def market_reference(market: Market) -> dict:
    return {
        **two_sided_reference(market.over_odds, market.under_odds),
        "method": "proportional normalization; an estimate, not a true probability",
        "conditional_on_no_push": market.line.is_integer() if isinstance(market.line, float) else True,
    }


def outcome(value: float, leg: Leg) -> int:
    """+1 win, 0 push, -1 loss; count markets use their actual thresholds."""
    difference = value - leg.market.line
    if difference == 0:
        return 0
    return 1 if (difference > 0) == (leg.side == "over") else -1


def single_summary(draws: list[dict], leg: Leg) -> dict:
    if not draws:
        raise ValueError("A forecast must have simulation outcomes")
    states = [outcome(draw[leg.market.stat], leg) for draw in draws]
    n = len(states)
    win = states.count(1) / n
    push = states.count(0) / n
    loss = states.count(-1) / n
    odds = leg.market.odds(leg.side)
    return {
        "win_probability": win,
        "push_probability": push,
        "loss_probability": loss,
        "expected_return_per_unit": win * (odds - 1) - loss,
        "break_even_probability_given_no_push": 1 / odds,
        "probability_given_no_push": win / (1 - push) if push < 1 else None,
        "market_reference": market_reference(leg.market)[leg.side],
        "draws": n,
    }


def phi(a: list[bool], b: list[bool]) -> float | None:
    if not a or len(a) != len(b):
        raise ValueError("Paired outcomes must share the same simulated games")
    n = len(a)
    pa, pb = sum(a) / n, sum(b) / n
    denominator = sqrt(pa * (1 - pa) * pb * (1 - pb))
    if denominator == 0:
        return None
    return (sum(x and y for x, y in zip(a, b)) / n - pa * pb) / denominator


def structurally_redundant(first: Leg, second: Leg) -> bool:
    if first.market.stat == second.market.stat:
        return True
    by_stat = {leg.market.stat: leg for leg in (first, second)}
    if set(by_stat) != {"points", "threes"}:
        return False
    points, threes = by_stat["points"], by_stat["threes"]
    if points.side == threes.side == "over":
        return 3 * (floor(threes.market.line) + 1) > points.market.line
    if points.side == threes.side == "under":
        max_points = int(points.market.line) - (points.market.line % 1 == 0)
        return floor(max_points / 3) < threes.market.line
    return False


def pair_summary(draws: list[dict], first: Leg, second: Leg, quote: PairQuote) -> dict:
    if (
        first.market.player_id != second.market.player_id
        or first.market.game_id != second.market.game_id
    ):
        raise ValueError("Each slice must contain one player's two props in the same game")
    if first.market.book != second.market.book or quote.book != first.market.book:
        raise ValueError("A ticket needs a quote from its own sportsbook")
    if set(quote.leg_keys) != {first.key, second.key}:
        raise ValueError("Quote does not match the exact selected markets and directions")
    if not draws:
        raise ValueError("A pair needs shared simulation outcomes")
    outcomes = [
        (outcome(row[first.market.stat], first), outcome(row[second.market.stat], second))
        for row in draws
    ]
    returns = []
    for a, b in outcomes:
        if a < 0 or b < 0:
            returns.append(-1.0)
        elif a == b == 1:
            returns.append(quote.decimal_odds - 1)
        elif a == b == 0:
            returns.append(0.0)
        else:
            remaining = first.key if a == 1 else second.key
            if remaining not in quote.remaining_leg_odds:
                raise ValueError("A push is possible but the quote lacks the remaining-leg payout rule")
            returns.append(quote.remaining_leg_odds[remaining] - 1)
    n = len(outcomes)
    joint = sum(a == b == 1 for a, b in outcomes) / n
    first_hit = sum(a == 1 for a, b in outcomes) / n
    second_hit = sum(b == 1 for a, b in outcomes) / n
    return {
        "joint_win_probability": joint,
        "independent_reference_probability": first_hit * second_hit,
        "conditional_second_hit_given_first": joint / first_hit if first_hit else None,
        "hit_correlation": phi([a == 1 for a, b in outcomes], [b == 1 for a, b in outcomes]),
        "expected_return_per_unit": sum(returns) / n,
        "some_push_probability": sum(a == 0 or b == 0 for a, b in outcomes) / n,
        "quote_id": quote.id,
        "decimal_odds": quote.decimal_odds,
    }


def correlation_grid(draws, markets):
    """Phi of each leg's hit indicator. Pushes count as non-hits for both axes."""
    by_book = {}
    for market in markets:
        by_book.setdefault(market.book, []).extend([Leg(market, side) for side in ("over", "under")])
    grids = []
    for book, legs in by_book.items():
        # Bitsets make co-hit intersections inexpensive even across several props.
        masks = []
        for leg in legs:
            bits = bytearray((len(draws) + 7) // 8)
            for i, draw in enumerate(draws):
                if outcome(draw[leg.market.stat], leg) == 1:
                    bits[i // 8] |= 1 << (i % 8)
            masks.append(int.from_bytes(bits, "little"))
        matrix = []
        for i, first in enumerate(legs):
            cells = []
            for j, second in enumerate(legs):
                if i == j or structurally_redundant(first, second):
                    cells.append(None)
                    continue
                a, b = masks[i].bit_count(), masks[j].bit_count()
                joint = (masks[i] & masks[j]).bit_count()
                n = len(draws)
                denom = sqrt(a * b * (n - a) * (n - b))
                cells.append(
                    {
                        "phi": (n * joint - a * b) / denom if denom else None,
                        "cohit": joint / n,
                        "conditional": joint / a if a else None,
                    }
                )
            matrix.append(cells)
        grids.append(
            {
                "book": book,
                "labels": [f"{l.side.title()} {l.market.line:g} {l.market.stat}" for l in legs],
                "cells": matrix,
            }
        )
    return grids
