"""Record locally observed prices for games on the imported slate."""

import json
from dataclasses import asdict
from datetime import timedelta
from math import isfinite

from .domain import Leg, Market, PairQuote, utc
from .pricing import american_to_decimal, structurally_redundant


def american(raw):
    value = float(raw)
    if not isfinite(value) or not value.is_integer():
        raise ValueError("Enter whole-number American odds")
    return american_to_decimal(value)


def record(app, payload):
    state = app.state()
    if state["data_kind"] != "observed":
        raise ValueError("Load an observed NBA slate before recording prices")
    kind = payload.get("kind")
    if kind == "market":
        book = str(payload.get("book", "")).strip().casefold()
        if book in ("bet365", "bet365 on"):
            book = "bet365 ontario"
        if not book or len(book) > 60:
            raise ValueError("Enter the sportsbook name")
        game = next((g for g in app.game_contexts()[0] if g["id"] == payload["game_id"]), None)
        if not game or game["status"] != 1 or utc(game["startsAt"]) <= utc(app.as_of):
            raise ValueError("Choose an upcoming NBA game")
        tid, pid, stat = payload["team_id"], payload["player_id"], payload["stat"]
        name = game["rosters"].get(tid, {}).get(pid)
        if not name or pid in game["inactive"]:
            raise ValueError("Choose an eligible roster player")
        mid = json.dumps(["entry", book, game["id"], pid, stat], separators=(",", ":"))
        market = Market(
            mid,
            game["id"],
            pid,
            name,
            tid,
            book,
            stat,
            float(payload["line"]),
            american(payload["over"]),
            american(payload["under"]),
            app.as_of,
            game["startsAt"],
            "Observed by user",
        )
        return app.store.import_bundle({"schema_version": 1, "markets": [asdict(market)]})
    if kind != "pair":
        raise ValueError("Choose a market or two-leg quote")
    keys = payload["legs"]
    eligible_ids = {row["id"] for row in state["markets"]}
    active = {
        Leg(m, side).key: Leg(m, side)
        for m in app.current_markets()
        for side in ("over", "under")
        if m.id in eligible_ids
        and utc(m.starts_at) > utc(app.as_of)
        and utc(app.as_of) - utc(m.observed_at)
        <= timedelta(minutes=app.policy.maximum_price_age_minutes)
    }
    if len(keys) != 2 or any(key not in active for key in keys):
        raise ValueError("Choose two current lines and refresh any expired prices")
    a, b = (active[k] for k in keys)
    if (a.market.book, a.market.game_id, a.market.player_id) != (
        b.market.book,
        b.market.game_id,
        b.market.player_id,
    ) or structurally_redundant(a, b):
        raise ValueError("Choose two distinct props for one player at the same book")
    remaining = {k: american(v) for k, v in payload.get("remaining", {}).items() if v not in ("", None)}
    for leg, other in ((a, b), (b, a)):
        if float(leg.market.line).is_integer() and other.key not in remaining:
            raise ValueError(
                "For a whole-number line, enter the book's remaining-leg price if that leg pushes"
            )
    expiry = min(utc(app.as_of) + timedelta(minutes=5), utc(a.market.starts_at))
    q = PairQuote(
        json.dumps(sorted(keys)),
        a.market.book,
        tuple(keys),
        american(payload["price"]),
        app.as_of,
        expiry.isoformat(),
        "User-observed combined sportsbook price",
        remaining,
    )
    return app.store.import_bundle({"schema_version": 1, "quotes": [asdict(q)]})
