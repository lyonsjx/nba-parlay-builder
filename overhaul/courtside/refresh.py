"""One manual refresh per local server, shared by all open browser tabs."""

from datetime import UTC, datetime, timedelta, timezone
from threading import Lock, Thread
from zoneinfo import ZoneInfo

from .domain import utc
from .injuries import sync_report
from .nba import sync
from .odds import sync_odds
from .passing import EASTERN, SEASON_TYPES
from .player_dashboard import sync_dashboard


class Refresh:
    def __init__(self, store, book=None):
        self.store, self.book = store, book
        self.lock = Lock()
        self.result = {"status": "idle"}

    def state(self):
        with self.lock:
            return self.result.copy()

    def start(self):
        if self.store.status()["data_kind"] == "synthetic":
            raise ValueError("Use an observed workspace to refresh live data")
        with self.lock:
            if self.result["status"] != "running":
                self.result = {"status": "running"}
                Thread(target=self.run, daemon=True).start()
            return self.result.copy()

    def run(self):
        today = datetime.now(ZoneInfo("America/Toronto")).date()
        result = {"status": "complete", "warnings": []}
        try:
            history = 1 if self.store.status()["counts"]["nba_games"] else 7
            report = sync(self.store, today, history)
            result["games_seen"] = report["games_seen"]
            if report["failures"]:
                result["warnings"].append(f"{len(report['failures'])} NBA imports unavailable")
            if report.get("tracking_warnings"):
                result["warnings"].append(
                    f"Tracking incomplete for {len(report['tracking_warnings'])} games"
                )
            passing = report.get("passing", {})
            if report.get("shooting", {}).get("warnings"):
                result["warnings"].append(
                    f"{len(report['shooting']['warnings'])} three-point shooting feeds unavailable"
                )
            if passing.get("unmatched_games"):
                result["warnings"].append(
                    f"NBA potential assists available for {passing['matched']} of "
                    f"{passing['appearances']} checked player appearances"
                )
            if passing.get("warnings"):
                result["warnings"].append(
                    f"{len(passing['warnings'])} NBA passing import warnings"
                )
            now = datetime.now(UTC)
            competitions = {
                (g["season"], SEASON_TYPES[gid[:3]])
                for gid, _, g in self.store.nba_snapshots(now)
                if gid[:3] in SEASON_TYPES and g["status"] == 3
                and today - timedelta(days=2) <= utc(g["startsAt"]).astimezone(EASTERN).date() <= today
            }
            for season, phase in sorted(competitions):
                try:
                    _, stamp = self.store.dashboard(season, phase, now)
                    if not stamp or utc(stamp).astimezone(EASTERN).date() < today:
                        sync_dashboard(self.store, season, phase)
                except (OSError, ValueError, KeyError, RuntimeError) as error:
                    result["warnings"].append(f"Player dashboard ({phase}): {error}")
            for name, call in [
                ("Injury report", lambda: sync_report(self.store)),
                ("Sportsbook", lambda: sync_odds(self.store, today, self.book)),
            ]:
                if name == "Sportsbook" and not self.book:
                    continue
                try:
                    call()
                except (OSError, ValueError, KeyError, RuntimeError) as error:
                    result["warnings"].append(f"{name}: {error}")
        except Exception as error:
            result.update(status="failed", warnings=[str(error)])
        finally:
            result["finished_at"] = datetime.now(UTC).isoformat()
            with self.lock:
                self.result = result
