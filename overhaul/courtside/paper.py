"""Freeze experimental picks at decision time and grade them against final boxes."""

import json
from contextlib import closing
from dataclasses import asdict
from datetime import time
from zoneinfo import ZoneInfo

from .domain import Leg, Market, utc
from .evaluation import GradedPrediction, evaluate
from .pricing import outcome


def scoped_markets(markets, scope, timezone, as_of):
    games = scope.get("games", [])
    book = scope.get("book", "")
    if not isinstance(games, list) or any(not isinstance(game, str) for game in games):
        raise ValueError("Choose valid games")
    if not isinstance(book, str):
        raise ValueError("Choose a valid sportsbook")
    start = time.fromisoformat(scope["start"]) if scope.get("start") else time.min
    end = time.fromisoformat(scope["end"]) if scope.get("end") else time.max
    if start.tzinfo or end.tzinfo or start > end:
        raise ValueError("Choose a local time window on this slate")
    now = utc(as_of)
    zone = ZoneInfo(timezone)
    return [
        market for market in markets
        if (not games or market.game_id in games)
        and (not book or market.book == book)
        and utc(market.observed_at) <= now < utc(market.starts_at)
        and start <= utc(market.starts_at).astimezone(zone).time() <= end
    ]


def contract(slate, market, side):
    return json.dumps([
        slate, market.game_id, market.player_id, market.book,
        market.stat, side, float(market.line),
    ], separators=(",", ":"))


def record_opportunity(store, card, markets):
    now = utc(card["as_of"]).isoformat()
    slate = card["slate_date"]
    pick = card["opportunity"]
    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if pick:
            market = Market(**pick["market"])
            db.execute(
                """INSERT INTO paper_opportunity_quotes
                SELECT ?,?,?,?,? WHERE NOT EXISTS (
                    SELECT 1 FROM paper_opportunity_quotes WHERE contract=?
                )""",
                (contract(slate, market, pick["side"]), utc(market.observed_at).isoformat(),
                 now, json.dumps(pick["market"]), json.dumps(pick),
                 contract(slate, market, pick["side"])),
            )
        append_quote_updates(db, markets, now)


def append_quote_updates(db, markets, recorded):
    now = utc(recorded)
    for market in markets:
        observed = utc(market.observed_at)
        tip = utc(market.starts_at)
        if not observed <= now < tip:
            continue
        slate = tip.astimezone(ZoneInfo("America/Toronto")).date().isoformat()
        for side in ("over", "under"):
            key = contract(slate, market, side)
            db.execute(
                """INSERT OR IGNORE INTO paper_opportunity_quotes
                SELECT ?,?,?,?,NULL WHERE EXISTS (
                    SELECT 1 FROM paper_opportunity_quotes
                    WHERE contract=? AND pick IS NOT NULL AND observed<? AND recorded<=?
                )""",
                (key, observed.isoformat(), now.isoformat(), json.dumps(asdict(market)),
                 key, observed.isoformat(), observed.isoformat()),
            )


def opportunities(store, as_of):
    with closing(store.connect()) as db:
        rows = list(db.execute(
            """SELECT contract,recorded,market,pick FROM paper_opportunity_quotes
            WHERE recorded<=? ORDER BY observed""", (utc(as_of).isoformat(),)
        ))
    entries = {}
    for key, recorded, raw, pick in rows:
        if pick is not None:
            entries[key] = {
                "placed": recorded, "pick": json.loads(pick), "quote_updates": [],
            }
        elif key in entries:
            entries[key]["quote_updates"].append(dict(json.loads(raw), recorded_at=recorded))
    return sorted(entries.values(), key=lambda entry: entry["placed"])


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
