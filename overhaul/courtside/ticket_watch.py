"""Monitor only saved tickets and paper picks while this preview serves its private database."""

import fcntl
import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from http.client import HTTPException
from threading import Event, Thread

from .bookfeeds import fanline_key
from .domain import utc
from .nba import ingest_game, schedule
from .odds import TORONTO
from .tracker import CLOSE_WINDOW, watched_games


class TicketWatch:
    def __init__(self, store, capture):
        self.store, self.capture = store, capture
        self.stop_event = Event()
        self.guard = None
        self.running = False
        self.last_capture = None
        self.capture_status = "Waiting for tracked games"
        self.final_status = "Waiting for final boxes"

    def start(self):
        self.guard = self.store.path.with_suffix(".ticket-watch.lock").open("a")
        try:
            fcntl.flock(self.guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.guard.close()
            self.guard = None
            self.capture_status = "Another preview monitors this database"
            return
        self.running = True
        self.threads = [
            Thread(target=self.loop, args=(self.close_pass, 20), daemon=True),
            Thread(target=self.loop, args=(self.final_pass, 600), daemon=True),
        ]
        for thread in self.threads:
            thread.start()

    def stop(self):
        self.stop_event.set()
        if self.running:
            for thread in self.threads:
                thread.join()
            self.guard.close()
        self.running = False

    def loop(self, action, interval):
        while not self.stop_event.is_set():
            try:
                action(datetime.now(UTC))
            except (
                OSError,
                ValueError,
                RuntimeError,
                KeyError,
                TypeError,
                sqlite3.Error,
                HTTPException,
            ) as error:
                logging.getLogger(__name__).warning(
                    "Ticket monitor %s: %s", action.__name__, type(error).__name__
                )
                if action == self.close_pass:
                    self.capture_status = (
                        "Capture unavailable; retrying during the pregame window"
                    )
                else:
                    self.final_status = "Final box unavailable; retrying"
            self.stop_event.wait(interval)

    def close_pass(self, now):
        if not fanline_key():
            self.capture_status = "FanLine Wire is not configured"
            return
        remaining = [
            utc(g["startsAt"]) - now
            for g, _, books in watched_games(self.store, now)
            if g["status"] == 1 and "fanduel" in books
        ]
        if not any(timedelta(0) < delta <= CLOSE_WINDOW for delta in remaining):
            return
        if self.capture():
            self.last_capture = now.isoformat()
            self.capture_status = "Checked the pregame FanDuel board"

    def final_pass(self, now):
        due = {}
        for game, revision, _ in watched_games(self.store, now):
            tip = utc(game["startsAt"])
            if tip + timedelta(hours=2) <= now:
                due.setdefault(tip.astimezone(TORONTO).date(), {})[game["id"]] = (
                    revision
                )
        for day, targets in due.items():
            for game in schedule(day):
                if self.stop_event.is_set():
                    return
                if game["id"] in targets and game["status"] == 3:
                    data = ingest_game(game, tracking=True)
                    if data[0]["status"] == 3:
                        self.store.save_nba_game(
                            *data, expected_previous=targets[game["id"]]
                        )
                        self.final_status = "Updated a tracked final box"

    def status(self):
        return {
            "running": self.running,
            "capture": self.capture_status,
            "last_check": self.last_capture,
            "finals": self.final_status,
        }
