"""Personal unit ledger and same-contract closing benchmarks for logged and paper tickets."""

import json
import logging
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta
from uuid import UUID

from .bookfeeds import SOURCE as FANLINE_SOURCE
from .decision import ticket_read
from .domain import COMBOS, STATS, finite, utc
from .entry import american
from .odds import TORONTO
from .paper import opportunities
from .pricing import two_sided_reference

CLOSE_WINDOW = timedelta(minutes=5)
FIELDS = ("game_id", "team_id", "player_id", "stat", "line", "side")
READ_TAGS = ("matchup", "minutes", "absence", "price", "personal")


def options(store, day, now):
    selected = date.fromisoformat(day)
    result = []
    for _, _, game in store.nba_snapshots(now):
        if utc(game["startsAt"]).astimezone(TORONTO).date() != selected:
            continue
        for side in ("away", "home"):
            team = game[side]
            for pid, name in game["rosters"].get(team["id"], {}).items():
                result.append(
                    {
                        "game_id": game["id"],
                        "team_id": team["id"],
                        "player_id": pid,
                        "name": name,
                        "team": team["abbreviation"],
                        "starts_at": game["startsAt"],
                        "matchup": game["away"]["abbreviation"]
                        + " @ "
                        + game["home"]["abbreviation"],
                    }
                )
    return sorted(result, key=lambda p: (p["starts_at"], p["name"]))


def line_value(raw):
    value = finite(raw, "prop line")
    if isinstance(raw, bool) or not (2 * value).is_integer():
        raise ValueError("Enter a whole or half-unit prop line")
    return value


def record(store, payload, now):
    ticket_id = str(UUID(str(payload["id"])))
    placed = utc(str(payload["placed"]))
    if placed > utc(now):
        raise ValueError("The time taken cannot be in the future")
    book = (
        payload["book"].strip().casefold() if isinstance(payload["book"], str) else ""
    )
    if not (1 <= len(book) <= 60) or not book.isprintable():
        raise ValueError("Enter the sportsbook name and region")
    stake = finite(payload["stake"], "stake")
    if stake <= 0 or isinstance(payload["stake"], bool):
        raise ValueError("Stake must be positive")
    price = american(payload["american"])
    finite(stake * price, "total units returned")
    submitted = payload["legs"]
    if not isinstance(submitted, list) or not 1 <= len(submitted) <= 25:
        raise ValueError("Choose 1–25 ticket legs")
    legs, seen = [], set()
    for item in submitted:
        leg = {k: item[k] for k in FIELDS}
        leg["line"] = line_value(leg["line"])
        if leg["side"] not in ("over", "under") or leg["stat"] not in (*STATS, *COMBOS):
            raise ValueError("Choose a supported stat and side")
        game, _, _, _ = store.latest_nba_game(leg["game_id"])
        name = game["rosters"].get(leg["team_id"], {}).get(leg["player_id"])
        if not name or placed >= utc(game["startsAt"]):
            raise ValueError(
                "Check the player and enter the pregame time on your ticket"
            )
        key = (game["id"], leg["player_id"], leg["stat"])
        if key in seen:
            raise ValueError("A ticket cannot repeat the same player market")
        seen.add(key)
        if item.get("tag"):
            if item["tag"] not in READ_TAGS:
                raise ValueError("Choose a listed reason tag")
            leg["tag"] = item["tag"]
        if item.get("entry") in ("shortlist", "screener", "player"):
            leg["entry"] = item["entry"]
        if "scenario_out" in item:
            outs = item["scenario_out"]
            if (not isinstance(outs, list) or not all(isinstance(p,str) and p != leg["player_id"]
                and p in game["rosters"][leg["team_id"]] for p in outs)):
                raise ValueError("Choose teammates from the selected player's roster")
            leg["scenario_out"] = sorted(set(outs))
        legs.append(dict(leg, name=name, starts_at=game["startsAt"]))
    with closing(store.connect()) as db, db:
        exists = db.execute("SELECT 1 FROM tracked_tickets WHERE id=?", (ticket_id,)).fetchone()
        if not exists:
            try:
                read = ticket_read(store, legs, book, price, placed, utc(now))
            except (ValueError, KeyError) as error:
                logging.getLogger(__name__).warning("Ticket evidence unavailable (%s)", type(error).__name__)
                read = {"recorded_at": utc(now).isoformat(), "legs": [
                    {"source": "unavailable", "detail": "Incomplete pregame evidence."} for _ in legs
                ]}
        db.execute("BEGIN IMMEDIATE")
        old = db.execute(
            "SELECT placed,book,stake,price,legs FROM tracked_tickets WHERE id=?",
            (ticket_id,),
        ).fetchone()
        if old:
            original = json.loads(old[4])
            fields = (*FIELDS, "tag", "entry", "scenario_out")
            if old[:4] != (placed.isoformat(), book, stake, price) or [
                [l.get(k) for k in fields] for l in original
            ] != [[l.get(k) for k in fields] for l in legs]:
                raise ValueError("This entry was already saved with different terms")
        else:
            db.execute(
                "INSERT INTO tracked_tickets VALUES (?,?,?,?,?,?,?)",
                (
                    ticket_id,
                    utc(now).isoformat(),
                    placed.isoformat(),
                    book,
                    stake,
                    price,
                    json.dumps(legs),
                ),
            )
            db.execute("INSERT INTO ticket_reads VALUES (?,?)", (ticket_id, json.dumps(read)))
    return {"id": ticket_id}


def update(store, data, now):
    with closing(store.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT stake,legs FROM tracked_tickets WHERE id=?", (data["id"],)
        ).fetchone()
        if not row:
            raise ValueError("Unknown ticket")
        version = db.execute(
            "SELECT coalesce(max(version),0) FROM ticket_updates WHERE ticket=?",
            (data["id"],),
        ).fetchone()[0]
        if type(data.get("version")) is not int or data["version"] < 0:
            raise ValueError("Invalid ticket version")
        kind = data["kind"]
        archived = db.execute(
            "SELECT payload FROM ticket_updates WHERE ticket=? AND kind='receipt' ORDER BY version DESC LIMIT 1",
            (data["id"],),
        ).fetchone()
        receipt = json.loads(archived[0]) if archived else {}
        if kind == "settlement":
            outcome = data["status"]
            if outcome not in (
                "auto",
                "won",
                "lost",
                "push",
                "void",
                "cashout",
                "excluded",
            ):
                raise ValueError("Unknown settlement")
            returned = None
            if outcome in ("push", "void"):
                returned = row[0]
            elif outcome == "lost":
                returned = 0
            elif outcome in ("won", "cashout"):
                returned = finite(data["returned"], "total units returned")
                cash_stake = row[0] - receipt.get("bonus_stake", 0)
                if outcome == "won" and (
                    returned <= 0
                    or (returned <= cash_stake and not receipt.get("doubles"))
                ):
                    raise ValueError(
                        "A winning return must include the stake and winnings"
                    )
            value = {"status": outcome, "returned": returned}
        elif kind == "close":
            if receipt and (
                receipt.get("combined_price") is None or receipt.get("bonus_stake")
            ):
                raise ValueError(
                    "This receipt has no single confirmed ticket price for CLV"
                )
            legs = json.loads(row[1])
            tips = [
                utc(
                    json.loads(
                        db.execute(
                            "SELECT context FROM nba_games WHERE id=? ORDER BY received DESC LIMIT 1",
                            (l["game_id"],),
                        ).fetchone()[0]
                    )["startsAt"]
                )
                for l in legs
            ]
            if utc(now) < min(tips):
                raise ValueError(
                    "Enter the book’s closing price after the ticket starts"
                )
            if data.get("clear") is True:
                value = None
            elif len(legs) == 1:
                value = {
                    "line": line_value(data["line"]),
                    "over": american(data["over"]),
                    "under": american(data["under"]),
                }
            else:
                value = {"combined": american(data["american"])}
        else:
            raise ValueError("Unknown ticket update")
        raw = json.dumps(value, sort_keys=True)
        if data["version"] != version:
            previous = db.execute(
                "SELECT kind,payload FROM ticket_updates WHERE ticket=? AND version=?",
                (data["id"], version),
            ).fetchone()
            if data["version"] + 1 == version and previous == (kind, raw):
                return {"version": version}
            raise ValueError(
                "Ticket changed on another device. Reload the tracker and try again"
            )
        db.execute(
            "INSERT INTO ticket_updates VALUES (?,?,?,?,?)",
            (data["id"], version + 1, kind, utc(now).isoformat(), raw),
        )
        return {"version": version + 1}


def paper_tickets(store, now):
    for entry in opportunities(store, now):
        pick = entry["pick"]
        market = pick["market"]
        yield {
            "placed": entry["placed"],
            "book": market["book"],
            "price": pick["decimal_odds"],
            "legs": [dict(market, name=market["player_name"], side=pick["side"])],
            "opportunity": True,
            "quote_updates": entry["quote_updates"],
        }
    for card in store.paper_forecasts(now):
        for pick in [*card["singles"], *card["slices"]]:
            entries = (
                [pick["anchor"], pick["secondary"]] if "secondary" in pick else [pick]
            )
            legs = [
                dict(e["market"], name=e["market"]["player_name"], side=e["side"])
                for e in entries
            ]
            yield {
                "placed": card["as_of"],
                "book": legs[0]["book"],
                "price": pick["decimal_odds"],
                "legs": legs,
            }


def watched_games(store, now):
    """Only games belonging to logged tickets or explicitly saved paper cards trigger captures."""
    with closing(store.connect()) as db:
        rows = db.execute("""SELECT book,legs FROM tracked_tickets t WHERE 1=1
            AND coalesce((SELECT json_extract(payload,'$.status') FROM ticket_updates
            WHERE ticket=t.id AND kind='settlement' ORDER BY version DESC LIMIT 1),'auto') != 'excluded'""")
        books = defaultdict(set)
        for book, raw in rows:
            for leg in json.loads(raw):
                books[leg["game_id"]].add(book)
        for ticket in paper_tickets(store, now):
            for leg in ticket["legs"]:
                books[leg["game_id"]].add(ticket["book"])
        result = []
        for gid in books:
            row = db.execute(
                "SELECT context,received FROM nba_games WHERE id=? ORDER BY received DESC LIMIT 1",
                (gid,),
            ).fetchone()
            if row:
                game = json.loads(row[0])
                if game["status"] != 3:
                    result.append((game, row[1], books[gid]))
        return result


def benchmark(leg, entry, closing):
    movement = (closing["line"] - leg["line"]) * (1 if leg["side"] == "over" else -1)
    result = {**closing, "movement": movement}
    if movement == 0 and entry is not None:
        side = leg["side"]
        fair = two_sided_reference(closing["over"], closing["under"])[side]
        result.update(raw=entry / closing[side] - 1, fair=entry * fair - 1)
    return result


class GameEvidence:
    def __init__(self, db, gid, now):
        row = db.execute(
            "SELECT context,logs FROM nba_games WHERE id=? AND received<=? ORDER BY received DESC LIMIT 1",
            (gid, now.isoformat()),
        ).fetchone()
        self.game, logs = (json.loads(v) for v in row) if row else ({}, [])
        self.logs = {(r["team_id"], r["player_id"]): r for r in logs}
        self.tip = utc(self.game["startsAt"]) if row else None
        self.boards = {}
        self.db, self.gid = db, gid
        if not self.tip or now < self.tip:
            return
        # A later empty board withdraws all earlier prices, including same-line offers.
        latest = db.execute(
            """SELECT b.book,b.received,b.payload FROM boards b JOIN (
            SELECT game_id,book,max(received) received FROM boards WHERE game_id=?
            AND received>=? AND received<? GROUP BY game_id,book) USING(game_id,book,received)""",
            (gid, (self.tip - CLOSE_WINDOW).isoformat(), self.tip.isoformat()),
        )
        for book, received, raw in latest:
            self.boards[book] = (
                received,
                {
                    (m["team_id"], m["player_id"], m["stat"]): m
                    for m in json.loads(raw)
                    if (book != "fanduel" or m["source"] == FANLINE_SOURCE)
                    and m["book"] == book
                    and m["game_id"] == gid
                    and utc(m["starts_at"]) == self.tip
                    and utc(m["observed_at"]) <= utc(received)
                    and utc(received) - utc(m["observed_at"]) <= timedelta(minutes=15)
                },
            )

    def closing(self, leg, book, placed):
        received, offers = self.boards.get(book, (None, {}))
        m = offers.get((leg["team_id"], leg["player_id"], leg["stat"]))
        if m and utc(received) >= utc(placed):
            return {
                "line": m["line"],
                "over": m["over_odds"],
                "under": m["under_odds"],
                "at": received,
                "updated": m["observed_at"],
                "source": m["source"],
            }

    def manual_market_close(self, leg, book, placed, now):
        if not self.tip or now < self.tip or book != "bet365 ontario":
            return None
        rows = self.db.execute(
            """SELECT observed_at,payload FROM markets WHERE observed_at>=? AND observed_at<?
            AND json_extract(payload,'$.game_id')=?
            AND json_extract(payload,'$.book')=?
            AND json_extract(payload,'$.player_id')=?
            AND json_extract(payload,'$.stat')=? ORDER BY observed_at DESC""",
            (max(utc(placed), self.tip - CLOSE_WINDOW).isoformat(), self.tip.isoformat(),
             self.gid, book, leg["player_id"], leg["stat"]),
        )
        for observed, raw in rows:
            market = json.loads(raw)
            if (market["source"] == "Observed by user" and
                    market["team_id"] == leg["team_id"] and
                    utc(market["starts_at"]) == self.tip):
                return {
                    "line": market["line"], "over": market["over_odds"],
                    "under": market["under_odds"], "at": observed,
                    "updated": observed, "source": market["source"],
                }

    def grade(self, leg):
        if self.game.get("status") != 3:
            return "open", None
        pid = leg["player_id"]
        row = self.logs.get((leg["team_id"], pid))
        if not row:
            confirmed_out = pid in self.game["inactive"] or any(
                r.get("teammate_status", {}).get(pid) in ("out", "dnp")
                for r in self.logs.values()
            )
            return ("void" if confirmed_out else "review"), None
        values = dict(
            row,
            points=2 * row["two_made"] + 3 * row["three_made"] + row["ft_made"],
            threes=row["three_made"],
        )
        actual = sum(values[stat] for stat in COMBOS.get(leg["stat"], (leg["stat"],)))
        if pid in row.get("early_exit_ids", []):
            return "review", actual
        if actual == leg["line"]:
            return "push", actual
        return (
            "won" if (actual > leg["line"]) == (leg["side"] == "over") else "lost"
        ), actual


def exact_pair_closes(store, now):
    """Only saved quotes on the identical book, contracts and sides can price the whole ticket."""
    quotes = defaultdict(list)
    for quote in store.load("quotes", now):
        try:
            keys = [json.loads(key) for key in quote.leg_keys]
        except (json.JSONDecodeError, TypeError):
            continue
        if len(keys) != 2 or any(
            not isinstance(key, list)
            or len(key) != 7
            or key[3] != quote.book
            or not all(isinstance(key[i], str) for i in (0, 1, 2, 3, 4, 6))
            or not isinstance(key[5], (int, float))
            for key in keys
        ):
            continue
        contracts = tuple(
            sorted(
                (game, pid, stat, line, side)
                for _, game, pid, _, stat, line, side in keys
            )
        )
        quotes[quote.book, contracts].append(quote)
    return quotes


def auto_result(results, stake, price):
    if "review" in results:
        return "review", None
    if "lost" in results:
        return "lost", 0
    if "open" in results:
        return "open", None
    if all(r == "won" for r in results):
        return "won", stake * price
    if "won" in results:
        return "review", None  # remaining-leg payout depends on the book
    return ("void" if all(r == "void" for r in results) else "push"), stake


def receipt_result(receipt, legs):
    """Grade the purchased combinations. Mixed or repriced payouts need the book's return."""
    if "settlement" in receipt:
        settled = receipt["settlement"]
        return settled["status"], settled["returned"]
    groups = [
        set(legs[i]["result"] for i in group["legs"]) for group in receipt["groups"]
    ]
    bets = receipt.get("doubles") or [range(len(groups))]
    outcomes = [set.union(*(groups[i] for i in bet)) for bet in bets]
    surviving = [outcome for outcome in outcomes if "lost" not in outcome]
    if not surviving:
        return "lost", 0
    if any("open" in outcome for outcome in surviving):
        return "open", None
    if len(surviving) == len(outcomes) and all(
        outcome == {"won"} for outcome in surviving
    ):
        return "won", receipt["full_return"]
    return "review", None


def open_exposure(tickets):
    exposure = {}
    for ticket in tickets:
        if ticket["status"] != "open":
            continue
        legs = ticket["legs"]
        receipt = ticket.get("receipt") or {}
        doubles = receipt.get("doubles")
        components = (
            [[i for g in double for i in receipt["groups"][g]["legs"]] for double in doubles]
            if doubles else [list(range(len(legs)))]
        )
        keys = set()
        for component in components:
            if any(legs[i]["result"] == "lost" for i in component):
                continue
            pending = {
                tuple(legs[i][field] for field in FIELDS): legs[i]
                for i in component if legs[i]["result"] in ("open", "review")
            }
            for key, leg in pending.items():
                row = exposure.setdefault(key, {
                    **{field: leg[field] for field in FIELDS}, "name": leg["name"],
                    "tickets": 0, "cash_stake": 0, "bonus_stake": 0,
                })
                row["cash_stake"] += ticket["cash_stake"] / len(components)
                row["bonus_stake"] += receipt.get("bonus_stake", 0) / len(components)
                keys.add(key)
        for key in keys:
            exposure[key]["tickets"] += 1
    return sorted(exposure.values(), key=lambda row: (-row["tickets"], -row["cash_stake"], row["name"]))


def opportunity_results(paper):
    selections = [t for t in paper if t.get("opportunity")]
    outcomes = defaultdict(int)
    net = 0
    for ticket in selections:
        status = ticket["legs"][0]["result"]
        outcomes[status] += 1
        if status == "won":
            net += ticket["price"] - 1
        elif status == "lost":
            net -= 1
    risked = sum(outcomes.get(key, 0) for key in ("won", "lost", "push"))
    covered = [t["clv"] for t in selections if t["clv"] is not None]
    raw = [t["raw_clv"] for t in selections if t["raw_clv"] is not None]
    return {
        "count": len(selections), "outcomes": dict(outcomes), "net": net, "risked": risked,
        "roi": net / risked if risked else None,
        "close_eligible": sum(t["started"] for t in selections),
        "fair_covered": len(covered), "avg_fair_clv": sum(covered) / len(covered) if covered else None,
        "raw_covered": len(raw), "avg_raw_clv": sum(raw) / len(raw) if raw else None,
    }


def report(store, as_of):
    now = utc(as_of)
    paper = list(paper_tickets(store, now))
    pairs = exact_pair_closes(store, now)
    with closing(store.connect()) as db:
        db.execute("BEGIN")
        balance_rows = db.execute(
            """SELECT s.* FROM book_balance_snapshots s JOIN
               (SELECT book, max(reported_at) reported_at FROM book_balance_snapshots
                WHERE reported_at<=? GROUP BY book) USING (book, reported_at)
               ORDER BY s.book""", (now.isoformat(),)
        )
        columns = [column[0] for column in balance_rows.description]
        balances = [dict(zip(columns, row)) for row in balance_rows]
        updates = defaultdict(dict)
        for tid, version, kind, raw in db.execute(
            "SELECT ticket,version,kind,payload FROM ticket_updates WHERE recorded<=? ORDER BY version",
            (now.isoformat(),),
        ):
            updates[tid].update({kind: json.loads(raw), "version": version})
        tickets = [
            {
                "id": i,
                "placed": p,
                "book": b,
                "stake": s,
                "price": o,
                "legs": json.loads(l),
                "decision": json.loads(read) if read else None,
                "version": updates[i].get("version", 0),
            }
            for i, p, b, s, o, l, read in db.execute(
                """SELECT t.id,placed,book,stake,price,legs,r.payload FROM tracked_tickets t
                   LEFT JOIN ticket_reads r ON r.ticket=t.id WHERE recorded<=? ORDER BY placed DESC, t.id""",
                (now.isoformat(),),
            )
        ]
        games = {}
        for ticket in [*tickets, *paper]:
            legs = ticket["legs"]
            settings = updates.get(ticket.get("id"), {})
            # Archived slips may specify a game date and component prices only.
            # A round robin has multiple prices, even when the book settles it in one payment.
            receipt = settings.get("receipt")
            if receipt:
                ticket["receipt"] = receipt
                ticket["price"] = receipt["combined_price"]
            comparable_price = (
                None if (receipt or {}).get("bonus_stake") else ticket["price"]
            )
            manual = settings.get("close")
            for leg in legs:
                gid = leg["game_id"]
                if gid not in games:
                    games[gid] = GameEvidence(db, gid, now)
                game = games[gid]
                leg["result"], leg["actual"] = game.grade(leg)
                snapshot = game.closing(leg, ticket["book"], ticket["placed"])
                if ticket.get("opportunity") and snapshot is None:
                    snapshot = game.manual_market_close(leg, ticket["book"], ticket["placed"], now)
                if len(legs) == 1 and manual and game.tip and now >= game.tip:
                    snapshot = dict(manual, source="Book close entered by user")
                leg["close"] = (
                    benchmark(
                        leg, comparable_price if len(legs) == 1 else None, snapshot
                    )
                    if snapshot
                    else None
                )
            tip = min(games[l["game_id"]].tip or utc(l["starts_at"]) for l in legs)
            ticket["started"] = now >= tip
            ticket["clv"] = (
                (legs[0]["close"] or {}).get("fair") if len(legs) == 1 else None
            )
            ticket["raw_clv"] = (
                (legs[0]["close"] or {}).get("raw") if len(legs) == 1 else None
            )
            if len(legs) > 1 and ticket["started"] and comparable_price is not None:
                contracts = tuple(
                    sorted(
                        (l["game_id"], l["player_id"], l["stat"], l["line"], l["side"])
                        for l in legs
                    )
                )
                matches = [
                    q
                    for q in pairs.get((ticket["book"], contracts), [])
                    if max(utc(ticket["placed"]), tip - CLOSE_WINDOW)
                    <= utc(q.observed_at)
                    < tip
                    <= utc(q.expires_at)
                ]
                close = max(matches, key=lambda q: utc(q.observed_at), default=None)
                if manual or close:
                    combined = manual["combined"] if manual else close.decimal_odds
                    ticket.update(
                        raw_clv=ticket["price"] / combined - 1,
                        combined_close=combined,
                        combined_source="Book close entered by user"
                        if manual
                        else close.source,
                    )
            ticket["manual_close"] = bool(manual)
            if "stake" in ticket:
                s = settings.get("settlement", {})
                if s and s["status"] != "auto":
                    ticket["status"], ticket["returned"] = s["status"], s["returned"]
                    ticket["book_settled"] = True
                elif receipt:
                    ticket["status"], ticket["returned"] = receipt_result(receipt, legs)
                    ticket["book_settled"] = "settlement" in receipt
                else:
                    ticket["status"], ticket["returned"] = auto_result(
                        [l["result"] for l in legs], ticket["stake"], ticket["price"]
                    )
                if receipt and receipt.get("game_date"):
                    ticket["placed"] = None  # Only the slate date is evidenced.
                ticket["cash_stake"] = ticket["stake"] - (receipt or {}).get(
                    "bonus_stake", 0
                )
                if ticket["status"] in ("push", "void"):
                    ticket["returned"] = ticket["cash_stake"]
    included = [t for t in tickets if t["status"] != "excluded"]
    settled = [t for t in included if t["returned"] is not None]
    risked = sum(t["cash_stake"] for t in settled if t["status"] != "void")
    net = sum(t["returned"] - t["cash_stake"] for t in settled)
    eligible = [t for t in included if t["started"] and len(t["legs"]) == 1]
    covered = [t["clv"] for t in eligible if t["clv"] is not None]
    return {
        "tickets": tickets,
        "paper": paper,
        "opportunity_results": opportunity_results(paper),
        "open_exposure": open_exposure(tickets),
        "balance_snapshots": balances,
        "summary": {
            "count": len(included),
            "won": sum(t["status"] == "won" for t in settled),
            "lost": sum(t["status"] == "lost" for t in settled),
            "net": net,
            "risked": risked,
            "open_stake": sum(
                t["cash_stake"] for t in included if t["returned"] is None
            ),
            "open_bonus": sum(
                (t.get("receipt") or {}).get("bonus_stake", 0)
                for t in included
                if t["returned"] is None
            ),
            "roi": net / risked if risked else None,
            "avg_clv": sum(covered) / len(covered) if covered else None,
            "covered": len(covered),
            "eligible": len(eligible),
        },
    }
