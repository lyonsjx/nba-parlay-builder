"""Freeze experimental picks at decision time and grade them against final boxes."""

from .domain import Leg, Market, utc
from .evaluation import GradedPrediction, evaluate
from .pricing import outcome


def evidence(store, as_of):
    cards = store.paper_forecasts(as_of)
    if not cards:
        return {"cards": 0, "singles": None, "slices": None, "pending_or_ungraded": 0}
    actuals = {}
    for log in store.load("logs", as_of):
        key = (log.game_id, log.player_id)
        if key not in actuals or utc(log.available_at) > utc(actuals[key].available_at):
            actuals[key] = log
    singles, slices, pending = [], [], 0
    for card in cards:
        for pick in [*card["singles"], *card["slices"]]:
            pair = "secondary" in pick
            anchor = pick["anchor"] if pair else pick
            leg = Leg(Market(**anchor["market"]), anchor["side"])
            row = actuals.get((leg.market.game_id, leg.market.player_id))
            if row is None or row.player_id in row.early_exit_ids:
                pending += 1
                continue
            first = outcome(getattr(row, leg.market.stat), leg)
            p_push = anchor["push_probability"]
            prob = anchor["win_probability"]
            result = first
            net = first if first <= 0 else leg.market.odds(leg.side) - 1
            identifier = leg.key
            if pair:
                other = Leg(Market(**pick["secondary"]["market"]), pick["secondary"]["side"])
                second = outcome(getattr(row, other.market.stat), other)
                identifier = repr(sorted((leg.key, other.key)))
                # Binary target: both legs win outright. Reduced payouts are priced separately.
                result = 1 if first == second == 1 else -1
                prob, p_push = pick["joint_win_probability"], 0
                if min(first, second) < 0:
                    net = -1
                elif first == second:
                    net = pick["decimal_odds"] - 1 if first == 1 else 0
                else:
                    surviving = leg.key if first == 1 else other.key
                    remaining = pick["quote"]["remaining_leg_odds"].get(surviving)
                    net = remaining - 1 if remaining is not None else None
            target = slices if pair else singles
            target.append(
                GradedPrediction(
                    identifier,
                    leg.market.game_id,
                    card["model_version"],
                    card["as_of"],
                    card["as_of"],
                    leg.market.starts_at,
                    prob,
                    p_push,
                    result,
                    net,
                    True,
                )
            )

    def summarize(rows):
        versions = sorted({r.model_version for r in rows})
        return [evaluate([r for r in rows if r.model_version == version]) for version in versions]

    return {
        "cards": len(cards),
        "singles": summarize(singles),
        "slices": summarize(slices),
        "pending_or_ungraded": pending,
    }
