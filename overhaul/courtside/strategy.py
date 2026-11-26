from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import timedelta
from zoneinfo import ZoneInfo

from .domain import COMBOS, Leg, Market, PairQuote, Projection, utc
from .pricing import outcome, pair_summary, phi, single_summary, structurally_redundant


@dataclass(frozen=True)
class SelectionPolicy:
    max_players: int = 3
    slice_units: float = 0.25
    minimum_single_ev: float = 0.03
    minimum_slice_ev: float = 0.03
    minimum_effective_games: float = 20
    maximum_price_age_minutes: int = 15
    maximum_projection_age_minutes: int = 60
    timezone: str = "America/Toronto"
    # An approval is model-version specific. Research forecasts do not self-certify.
    approved_models: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        if not 1 <= self.max_players <= 3 or self.slice_units != 0.25:
            raise ValueError("This strategy uses at most three players and 0.25u per slice")
        if self.maximum_price_age_minutes <= 0 or self.maximum_projection_age_minutes <= 0:
            raise ValueError("Freshness windows must be positive")
        if self.minimum_effective_games < 1 or min(self.minimum_single_ev, self.minimum_slice_ev) < 0:
            raise ValueError("Invalid selection thresholds")
        if any(not version or not evidence for version, evidence in self.approved_models):
            raise ValueError("A model approval needs a version and an evaluation reference")
        ZoneInfo(self.timezone)


def leg_view(leg: Leg, summary: dict) -> dict:
    return {
        "key": leg.key,
        "market": asdict(leg.market),
        "side": leg.side,
        "decimal_odds": leg.market.odds(leg.side),
        **summary,
    }


def research_partner(anchor, projection, markets, as_of, price_age, minimum_ev):
    """Rank listed half-lines by joint hit correlation and flag stale references."""
    draws = projection.draws
    if not anchor.market.line % 1:
        return None
    wins = [outcome(row[anchor.market.stat], anchor) == 1 for row in draws]
    best = None
    best_order = None
    for market in markets:
        if (
            (market.player_id, market.game_id, market.book)
            != (anchor.market.player_id, anchor.market.game_id, anchor.market.book)
            or not market.line % 1
            or market.stat == anchor.market.stat
        ):
            continue
        for side in ("over", "under"):
            other = Leg(market, side)
            if (market.book == "fanduel" and anchor.side == side == "under"
                    and {anchor.market.stat, market.stat} == {"points", "threes"}):
                continue
            if structurally_redundant(anchor, other):
                continue
            hits = [outcome(row[market.stat], other) == 1 for row in draws]
            correlation = phi(wins, hits)
            if correlation is None or correlation <= 0:
                continue
            joint = sum(a and b for a, b in zip(wins, hits)) / len(draws)
            fresh = as_of - utc(market.observed_at) <= price_age
            order = (not fresh, -correlation, -joint, other.key)
            if best_order is None or order < best_order:
                best_order = order
                best = {
                    "secondary": leg_view(other, single_summary(draws, other)),
                    "hit_correlation": correlation,
                    "joint_win_probability": joint,
                    "minimum_decimal_odds": (1 + minimum_ev) / joint,
                    "secondary_price_fresh": fresh,
                }
    return best


def daily_card(
    markets: list[Market],
    projections: list[Projection],
    quotes: list[PairQuote],
    *,
    as_of: str,
    slate_date: str,
    policy: SelectionPolicy | None = None,
    research_only: bool = False,
    include_scores: bool = False,
) -> dict:
    policy = policy or SelectionPolicy()
    now = utc(as_of)
    zone = ZoneInfo(policy.timezone)
    # Retain the latest prediction available at decision time; future rows cannot leak in.
    forecast_map = {}
    for projection in projections:
        if utc(projection.as_of) > now:
            continue
        key = (projection.game_id, projection.player_id)
        if key not in forecast_map or utc(projection.as_of) > utc(forecast_map[key].as_of):
            forecast_map[key] = projection
    latest_markets = {}
    for market in markets:
        if utc(market.observed_at) > now:
            continue
        if market.id not in latest_markets or utc(market.observed_at) > utc(
            latest_markets[market.id].observed_at
        ):
            latest_markets[market.id] = market
    price_age = timedelta(minutes=policy.maximum_price_age_minutes)
    projection_age = timedelta(minutes=policy.maximum_projection_age_minutes)
    candidates, usable_legs, exclusions = [], [], []
    scores = {}
    for market in latest_markets.values():
        if utc(market.starts_at).astimezone(zone).date().isoformat() != slate_date:
            continue
        reason = None
        projection = forecast_map.get((market.game_id, market.player_id))
        if utc(market.starts_at) <= now:
            reason = "game_started"
        elif now - utc(market.observed_at) > price_age:
            reason = "stale_price"
        elif projection is None:
            reason = "missing_projection"
        elif now - utc(projection.as_of) > projection_age:
            reason = "stale_projection"
        elif not research_only and (
            not projection.validation_id
            or (projection.model_version, projection.validation_id) not in policy.approved_models
        ):
            reason = "model_not_validated"
        elif (
            not research_only
            and projection.evidence.get("effective_games", 0) < policy.minimum_effective_games
        ):
            reason = "insufficient_independent_history"
        if reason:
            exclusions.append({"market_id": market.id, "reason": reason})
            continue
        for side in ("over", "under"):
            leg = Leg(market, side)
            summary = single_summary(projection.draws, leg)
            if include_scores:
                score = scores.setdefault(market.id, {
                    "observed_at": market.observed_at, "line": market.line,
                    "over_odds": market.over_odds, "under_odds": market.under_odds,
                    "games": projection.evidence.get("games"),
                })
                score[side] = {"ev": summary["expected_return_per_unit"], "p": summary["win_probability"]}
            usable_legs.append((leg, summary, projection))
            if summary["expected_return_per_unit"] >= policy.minimum_single_ev:
                candidates.append((leg, summary, projection))
    candidates.sort(
        key=lambda item: (
            -item[1]["expected_return_per_unit"],
            -item[2].evidence.get("effective_games", 0),
            item[0].key,
        )
    )
    singles, slices, picked = [], [], set()
    for anchor, summary, projection in candidates:
        if anchor.market.player_id in picked:
            continue
        picked.add(anchor.market.player_id)
        single = leg_view(anchor, summary)
        single["evidence"] = projection.evidence
        if include_scores:
            fields = COMBOS.get(anchor.market.stat, (anchor.market.stat,))
            values = sorted(sum(draw[field] for field in fields) for draw in projection.draws)
            minutes = sorted(draw["minutes"] for draw in projection.draws if "minutes" in draw)
            single["projection_range"] = [values[round((len(values) - 1) * q)] for q in (0.1, 0.9)]
            single["minutes_range"] = (
                [minutes[round((len(minutes) - 1) * q)] for q in (0.1, 0.9)] if minutes else None
            )
            single["projection_as_of"] = projection.as_of
        single["stake_units"] = None  # User has not specified a singles stake.
        pair_candidates = []
        for secondary, second_summary, other_projection in usable_legs:
            if (
                secondary.market.player_id != anchor.market.player_id
                or secondary.market.game_id != anchor.market.game_id
            ):
                continue
            if secondary.market.book != anchor.market.book or structurally_redundant(anchor, secondary):
                continue
            matching = [
                q
                for q in quotes
                if q.book == anchor.market.book
                and set(q.leg_keys) == {anchor.key, secondary.key}
                and utc(q.observed_at) <= now
            ]
            # Use only the newest exact quote, never a better but superseded old price.
            if not matching:
                continue
            quote = max(matching, key=lambda q: utc(q.observed_at))
            if utc(quote.observed_at) < max(
                utc(anchor.market.observed_at), utc(secondary.market.observed_at)
            ):
                continue
            if now >= utc(quote.expires_at) or now - utc(quote.observed_at) > price_age:
                continue
            try:
                paired = pair_summary(projection.draws, anchor, secondary, quote)
            except ValueError as error:
                exclusions.append({"quote_id": quote.id, "reason": str(error)})
                continue
            correlation = paired["hit_correlation"]
            if (
                correlation is None
                or correlation <= 0
                or paired["expected_return_per_unit"] < policy.minimum_slice_ev
            ):
                continue
            pair_candidates.append(
                (
                    correlation,
                    paired["expected_return_per_unit"],
                    secondary.key,
                    secondary,
                    second_summary,
                    paired,
                    quote,
                )
            )
        if research_only:
            single["research_partner"] = research_partner(
                anchor,
                projection,
                latest_markets.values(),
                now,
                price_age,
                policy.minimum_slice_ev,
            )
        if pair_candidates:
            pair_candidates.sort(key=lambda x: (-x[0], -x[1], x[2]))
            _, _, _, secondary, second_summary, paired, quote = pair_candidates[0]
            slices.append(
                {
                    "player_id": anchor.market.player_id,
                    "anchor": leg_view(anchor, summary),
                    "secondary": leg_view(secondary, second_summary),
                    "stake_units": policy.slice_units,
                    "quote": asdict(quote),
                    **paired,
                }
            )
            single["slice_status"] = "available"
        else:
            single["slice_status"] = "no_qualifying_priced_pair"
        singles.append(single)
        if len(singles) == policy.max_players:
            break
    return {
        "as_of": as_of,
        "slate_date": slate_date,
        "timezone": policy.timezone,
        "research_only": research_only,
        "status": "ready" if singles else "no_qualifying_selection",
        "singles": singles,
        "slices": slices,
        "slice_exposure_units": policy.slice_units * len(slices),
        "singles_stake_units": None,
        "candidate_count": len(candidates),
        **({"scores": scores, "price_age_minutes": policy.maximum_price_age_minutes} if include_scores else {}),
        "exclusions": exclusions,
        "method": "Rank qualifying singles by estimated EV, one per player; keep each anchor and choose the most positively correlated secondary that passes quoted-pair EV checks.",
        "portfolio_note": "A single and its own slice share exposure. Total-card risk is not the sum of independent bets.",
    }
