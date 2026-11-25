"""Read-only NBA scores for the bet tracker. Live observations never enter settlement."""

import json
import re
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import closing
from datetime import timedelta
from http.client import HTTPException
from threading import Lock

from .domain import utc
from .nba import game_page, page


def count(value):
    return value if type(value) is int and value >= 0 else None


def live_box(game, now, read):
    _, payload = game_page(game, read, query=f"?watch={int(now.timestamp()) // 20}")
    box = payload["game"]
    phase = {1: "scheduled", 2: "live", 3: "final"}[box["gameStatus"]]
    result = {
        "phase": phase,
        "clock": box.get("gameStatusText", "").strip(),
        "players": {},
    }
    for side in ("away", "home"):
        team = box[side + "Team"]
        tid = game[side]["id"]
        result[side] = {
            "team": game[side]["abbreviation"],
            "score": count(team.get("score")),
        }
        players = {}
        result["players"][tid] = players
        for player in team.get("players") or []:
            pid = str(player["personId"])
            if pid in players:
                raise ValueError("Duplicate NBA player in box")
            stats = player.get("statistics") or {}
            played = str(player.get("played", "")) == "1" or bool(
                re.search(r"[1-9]", str(stats.get("minutes") or ""))
            )
            players[pid] = {
                "played": played,
                "inactive": player.get("status") == "INACTIVE",
                "points": count(stats.get("points")),
                "assists": count(stats.get("assists")),
                "rebounds": count(stats.get("reboundsTotal")),
                "threes": count(stats.get("threePointersMade")),
            }
        for player in team.get("inactives") or []:
            players.setdefault(
                str(player["personId"]), {"played": False, "inactive": True}
            )
    pbp = payload.get("playByPlay") or {}
    if pbp.get("gameId") == game["id"]:
        play = next(
            (a for a in reversed(pbp.get("actions") or []) if a.get("description")),
            None,
        )
        if play:
            result["play"] = {"text": play["description"], "at": play.get("timeActual")}
    return result


class LiveScores:
    """Coalesce browser requests across tickets and devices. Keep the last good box on failure."""

    def __init__(self, read=page):
        self.read = read
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="live-box")
        self.lock = Lock()
        self.cache = {}
        self.pending = {}

    def fetch(self, game, now):
        gid = game["id"]
        try:
            snapshot = dict(
                live_box(game, now, self.read), checked=now.isoformat(), stale=False
            )
        except (
            OSError,
            HTTPException,
            KeyError,
            ValueError,
            TypeError,
            AttributeError,
        ):
            snapshot = None
        with self.lock:
            previous = self.cache.get(gid, (None, {}))[1]
            # Ignore a pregame page delivered after tip, or a live page after a final.
            phases = {"scheduled": 1, "live": 2, "final": 3}
            prior_play = (previous.get("play") or {}).get("at")
            new_play = ((snapshot or {}).get("play") or {}).get("at")
            older_live = (
                snapshot
                and previous.get("phase") == snapshot["phase"] == "live"
                and prior_play
                and new_play
                and new_play < prior_play
            )
            if (
                snapshot is None
                or phases[snapshot["phase"]] < phases.get(previous.get("phase"), 0)
                or older_live
            ):
                snapshot = dict(previous, stale=True)
            self.cache[gid] = (now, snapshot)
            self.pending.pop(gid, None)

    def boards(self, store, ids, now):
        if len(ids) > 30 or any(not re.fullmatch(r"[0-9]{10}", gid) for gid in ids):
            raise ValueError("Invalid NBA game IDs")
        base, due = {}, []
        with closing(store.connect()) as db:
            for gid in set(ids):
                row = db.execute(
                    "SELECT context FROM nba_games WHERE id=? ORDER BY received DESC LIMIT 1",
                    (gid,),
                ).fetchone()
                if not row:
                    continue
                game = json.loads(row[0])
                tip = utc(game["startsAt"])
                base[gid] = {
                    "starts_at": game["startsAt"],
                    "graded": game["status"] == 3,
                    "away": {"team": game["away"]["abbreviation"]},
                    "home": {"team": game["home"]["abbreviation"]},
                    "phase": "scheduled" if now < tip else "waiting",
                }
                if tip - timedelta(minutes=5) <= now <= tip + timedelta(hours=8):
                    due.append(game)
        with self.lock:
            for gid, (stamp, _) in list(self.cache.items()):
                if now - stamp > timedelta(hours=8) and gid not in self.pending:
                    del self.cache[gid]
            jobs = []
            for game in due:
                gid = game["id"]
                stamp, snapshot = self.cache.get(gid, (None, {}))
                ttl = 60 if snapshot.get("phase") == "final" else 18
                if gid not in self.pending and (
                    stamp is None or (now - stamp).total_seconds() >= ttl
                ):
                    self.pending[gid] = self.pool.submit(self.fetch, game, now)
                if gid in self.pending:
                    jobs.append(self.pending[gid])
        if jobs:
            wait(jobs, timeout=2)
        with self.lock:
            return {
                gid: board
                | self.cache.get(gid, (None, {}))[1]
                | {"loading": gid in self.pending}
                for gid, board in base.items()
            }
