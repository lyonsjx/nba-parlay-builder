"""Capture what the NBA reported before tip; actual rotations come from earlier final boxes."""

import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from http.client import HTTPException
from statistics import mean
from urllib.request import Request, urlopen

from .domain import utc
from .injuries import ET, sync_report
from .nba import ingest_game, schedule
from .store import Store

LINEUPS = "https://stats.nba.com/js/data/leaders/00_daily_lineups_{:%Y%m%d}.json"
FRESH = timedelta(minutes=20)
UNCERTAIN = {
    "Doubtful",
    "Questionable",
    "Projected inactive",
    "Conflicting reports",
    "Availability unverified",
}
POSITION = {"PG", "SG", "SF", "PF", "C", "G", "F"}


def read_lineups(url):
    request = Request(
        url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.nba.com/"}
    )
    with urlopen(request, timeout=10) as response:
        body = response.read(2_000_001)
    if len(body) > 2_000_000:
        raise ValueError("NBA lineup feed exceeded its size limit")
    return json.loads(body)


def team_lineup(team, tid, roster):
    if str(team["teamId"]) != tid or not isinstance(team["players"], list):
        raise ValueError("NBA lineup team identity mismatch")
    rows = {}
    for p in team["players"]:
        pid = str(p["personId"])
        if pid in rows or str(p["teamId"]) != tid:
            raise ValueError("NBA lineup contains duplicate or mismatched player IDs")
        rows[pid] = p
    positioned = {pid for pid, p in rows.items() if p.get("position") in POSITION}
    five = (
        len(positioned) == 5
        and positioned <= roster.keys()
        and all(
            rows[pid].get("rosterStatus") == "Active"
            and rows[pid].get("lineupStatus") in ("Projected", "Expected", "Confirmed")
            for pid in positioned
        )
        and all(
            not p.get("position") or p["position"] in POSITION for p in rows.values()
        )
    )
    confirmed_five = five and all(
        rows[pid]["lineupStatus"] == "Confirmed" for pid in positioned
    )
    mapped = {}
    for pid in rows.keys() & roster.keys():
        p = rows[pid]
        status = p.get("lineupStatus")
        certainty = {
            "Expected": "projected",
            "Projected": "projected",
            "Confirmed": "confirmed",
        }.get(status)
        availability = p.get("rosterStatus")
        role = None
        roster_certainty = certainty
        if five and certainty and availability == "Active":
            role = "starter" if pid in positioned else "bench"
            if not confirmed_five:
                certainty = "projected"
        mapped[pid] = {
            "role": role,
            "certainty": certainty,
            "roster_status": availability,
            "roster_certainty": roster_certainty,
            "source_stamp": p.get("timestamp"),
        }
    return mapped


def capture_lineups(
    store, day, games, *, read=read_lineups, clock=lambda: datetime.now(UTC)
):
    started = clock()
    url = LINEUPS.format(day)
    feed = read(url)
    received = clock()
    by_id = {}
    if not isinstance(feed, dict) or not isinstance(feed.get("games"), list):
        raise TypeError("NBA lineup feed is missing its games")
    for item in feed["games"]:
        gid = str(item["gameId"])
        if gid in by_id:
            raise ValueError("Duplicate NBA lineup game")
        by_id[gid] = item
    updates, warnings = [], []
    for g in games:
        tip = utc(g["startsAt"])
        if tip.astimezone(ET).date() != day or tip <= received or g["status"] != 1:
            continue
        feed_game = by_id.get(g["id"], {})
        for side in ("away", "home"):
            tid = g[side]["id"]
            team = feed_game.get(side + "Team")
            players = {}
            unmatched = 0
            if team and feed_game.get("gameStatus") == 1:
                try:
                    players = team_lineup(team, tid, g["rosters"].get(tid, {}))
                    unmatched = len(team["players"]) - len(players)
                    if unmatched:
                        warnings.append(
                            f"{g['id']}/{tid}: {unmatched} lineup players outside loaded roster"
                        )
                except (KeyError, TypeError, ValueError):
                    warnings.append(f"{g['id']}/{tid}: invalid lineup")
                    continue
            if not players:
                warnings.append(f"{g['id']}/{tid}: no matched pregame lineup")
            stamps = {p["source_stamp"] for p in players.values()}
            revision = next(iter(stamps)) if len(stamps) == 1 else None
            updates.append(
                (
                    g["id"],
                    tid,
                    {
                        "starts_at": g["startsAt"],
                        "source": url,
                        "source_revision": revision,
                        "unmatched": unmatched,
                        "players": players,
                    },
                )
            )
    store.save_lineups(updates, started, received)
    return {
        "teams": len(updates),
        "matched_players": sum(len(x[2]["players"]) for x in updates),
        "warnings": warnings,
        "checked": received.isoformat(),
    }


def refresh_availability(store: Store, now=None, *, discover=False):
    if store.status()["data_kind"] == "synthetic":
        raise ValueError("Availability capture requires an observed workspace")
    now = now or datetime.now(UTC)
    day = now.astimezone(ET).date()
    snapshots = [
        (g, stamp)
        for _, stamp, g in store.nba_snapshots(now)
        if utc(g["startsAt"]).astimezone(ET).date() == day
    ]
    cache = {g["id"]: g for g, _ in snapshots}
    revisions = {g["id"]: stamp for g, stamp in snapshots}
    warnings = []
    if discover:
        try:
            roster_cache = {}
            lineups = store.lineup_snapshots(now)
            for g in schedule(day):
                if g["status"] != 1 or utc(g["startsAt"]) <= now:
                    cache.pop(g["id"], None)
                    continue
                old = cache.get(g["id"])
                if (
                    old
                    and old["status"] == 1
                    and utc(old["startsAt"]) == utc(g["startsAt"])
                    and not any(
                        lineups.get((g["id"], g[side]["id"]), {}).get("unmatched")
                        for side in ("home", "away")
                    )
                ):
                    continue
                try:
                    data = ingest_game(g, roster_cache=roster_cache)
                    previous = revisions.get(g["id"])
                    store.save_nba_game(*data, expected_previous=previous)
                    cache[g["id"]] = data[0]
                except (
                    OSError,
                    HTTPException,
                    ValueError,
                    KeyError,
                    TypeError,
                    RuntimeError,
                ) as error:
                    warnings.append(f"Roster {g['id']}: {type(error).__name__}")
        except (
            OSError,
            HTTPException,
            ValueError,
            KeyError,
            TypeError,
            RuntimeError,
        ) as error:
            warnings.append(f"Schedule: {type(error).__name__}")
    upcoming = [
        g for g in cache.values() if g["status"] == 1 and utc(g["startsAt"]) > now
    ]
    result = {"upcoming": len(upcoming), "warnings": warnings}
    if upcoming:
        for key, fetch in (
            ("lineups", lambda: capture_lineups(store, day, upcoming)),
            ("injuries", lambda: sync_report(store)),
        ):
            try:
                result[key] = fetch()
                warnings.extend(result[key].get("warnings", []))
            except (
                OSError,
                HTTPException,
                ValueError,
                TypeError,
                KeyError,
                RuntimeError,
            ) as error:
                warnings.append(f"{key}: {type(error).__name__}: {error}")
    return result


def attach_availability(game, lineups, report, now):
    """Resolve evidence at the decision cutoff while keeping each source's status visible."""
    game["availability"], game["pregame"] = {}, {}
    if game["status"] != 1 or utc(game["startsAt"]) <= now:
        return
    inactive = set(game["inactive"])
    fresh_report = report and now - utc(report["published"]) < timedelta(hours=2)
    for tid, roster in game["rosters"].items():
        snapshot = lineups.get((game["id"], tid))
        if snapshot and utc(snapshot["starts_at"]) != utc(game["startsAt"]):
            snapshot = None
        fresh = bool(snapshot and now - utc(snapshot["received"]) <= FRESH)
        for pid in roster:
            reported = (
                report["players"].get(game["id"], {}).get(pid) if report else None
            )
            injury = reported if fresh_report else None
            row = snapshot["players"].get(pid, {}) if snapshot else {}
            status = injury
            listed = row.get("roster_status") if fresh else None
            confirmed = row.get("roster_certainty") == "confirmed"
            box_out = pid in inactive
            lineup_out = listed == "Inactive" and confirmed
            lineup_active = listed == "Active" and confirmed
            if (lineup_active and (injury == "Out" or box_out)) or (
                injury == "Available" and (lineup_out or box_out)
            ):
                status = "Conflicting reports"
                inactive.discard(pid)
            elif box_out or lineup_out or injury == "Out":
                inactive.add(pid)
                status = "Out"
            elif listed == "Inactive":
                status = "Projected inactive"
            elif lineup_active and injury is None:
                status = "Available"
            elif status is None and (
                reported in ("Out", "Doubtful", "Questionable")
                or row.get("roster_status") == "Inactive"
            ):
                status = "Availability unverified"
            if status:
                game["availability"][pid] = status
            game["pregame"][pid] = {
                "status": status,
                "injury_status": reported,
                "injury_fresh": bool(reported and fresh_report),
                "injury_received": report.get("received") if reported else None,
                "injury_published": report["published"] if reported else None,
                "injury_source": report["url"] if reported else None,
                "role": row.get("role")
                if fresh
                and pid not in inactive
                and status != "Conflicting reports"
                and listed == "Active"
                else None,
                "certainty": row.get("certainty") if fresh else None,
                "lineup_checked": snapshot["received"] if snapshot else None,
                "lineup_source": snapshot["source"] if snapshot else None,
                "source_stamp": row.get("source_stamp"),
                "roster_status": listed,
                "lineup_fresh": fresh,
            }
    game["inactive"] = sorted(inactive)


class RotationHistory:
    """Reconstruct actual starts only from five reconciled final box-score positions."""

    def __init__(self, contexts, boxes, now):
        self.games = defaultdict(list)
        for g in sorted(contexts, key=lambda item: utc(item["startsAt"])):
            if g["status"] != 3 or utc(g["startsAt"]) >= utc(now):
                continue
            for tid, roster in g["rosters"].items():
                rows = {
                    r.player_id: r for r in boxes.get(g["id"], []) if r.team_id == tid
                }
                five = set(g.get("positions", {}).get(tid, {}))
                known = (
                    len(five) == 5
                    and five <= rows.keys()
                    and all(
                        str(pos).upper() in POSITION
                        for pos in g["positions"][tid].values()
                    )
                )
                self.games[g["season"], tid].append(
                    (roster, rows, five if known else None, set(g["inactive"]))
                )

    def read(self, game, tid, pid):
        if not game or pid not in game.get("pregame", {}):
            return None
        info = game["pregame"][pid]
        minutes = {"starter": [], "bench": []}
        missed = 0
        leading = True
        last_role = None
        for roster, rows, five, inactive in reversed(self.games[game["season"], tid]):
            if pid not in roster:
                break
            if leading and pid in inactive:
                missed += 1
            else:
                leading = False
            r = rows.get(pid)
            if r and five is not None and pid not in r.early_exit_ids:
                role = "starter" if pid in five else "bench"
                last_role = last_role or role
                if len(minutes[role]) < 5:
                    minutes[role].append(r.minutes)
        return {
            **info,
            "teammate_availability": [
                {"id": mate, "name": name, "status": game["availability"][mate]}
                for mate, name in game["rosters"][tid].items()
                if mate != pid
                and game["availability"].get(mate) not in (None, "Available")
            ],
            "last_known_role": last_role,
            "prior_inactive_games": missed,
            "minutes_by_role": {
                k: {"games": len(vals), "mean": mean(vals) if vals else None}
                for k, vals in minutes.items()
            },
        }
