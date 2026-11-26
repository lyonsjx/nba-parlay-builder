from __future__ import annotations

import argparse
import gzip
import json
import re
import tempfile
from datetime import UTC, date, datetime
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from time import monotonic
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from .application import Application
from .demo import demo_bundle
from .store import Store

WEB = Path(__file__).resolve().parent.parent / "web"


@lru_cache(maxsize=128)
def nba_image(kind, nba_id):
    path, mime = (
        (f"headshots/nba/latest/260x190/{nba_id}.png", "image/png") if kind == "headshots"
        else (f"logos/nba/{nba_id}/primary/L/logo.svg", "image/svg+xml")
    )
    with urlopen("https://cdn.nba.com/" + path, timeout=4) as response:
        if response.headers.get_content_type() != mime:
            raise ValueError("Unexpected image format")
        data = response.read(512001)
    if len(data) > 512000:
        raise ValueError("Image exceeds size limit")
    return mime, data


def tailscale_origin(value):
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not re.fullmatch(r"(?:[a-z0-9-]+\.)+ts\.net(?::[0-9]+)?", parsed.netloc)
        or parsed.path not in ("", "/")
        or parsed.query or parsed.fragment
    ):
        raise argparse.ArgumentTypeError("Use the HTTPS origin of the Tailscale Serve address")
    port = parsed.port
    return f"https://{parsed.hostname}" + (f":{port}" if port is not None and port != 443 else "")


def accepts_gzip(header):
    weights = {}
    for item in header.lower().split(","):
        coding, _, parameter = item.strip().partition(";")
        if coding.strip() in ("gzip", "*"):
            match = re.fullmatch(r"\s*q\s*=\s*(0(?:\.\d{0,3})?|1(?:\.0{0,3})?)\s*", parameter)
            weights[coding.strip()] = float(match[1]) if match else (0 if parameter else 1)
    return weights.get("gzip", weights.get("*", 0)) > 0


def handler_for(store: Store, book=None, *, served_origin=None):
    from .refresh import Refresh

    from .bookfeeds import fanline_key, sync_fanline

    refresh = Refresh(store, book)
    feed_lock = Lock()
    next_feed_request = 0.0
    screen_locks = {path: Lock() for path in ("/api/screener", "/api/screener-model")}
    screen_cache = {}

    def capture(*, manual=False):
        nonlocal next_feed_request
        if not feed_lock.acquire(blocking=False):
            if manual:
                raise ValueError("FanDuel refresh is already running")
            return None
        try:
            if monotonic() < next_feed_request:
                if manual:
                    raise ValueError("FanDuel was just checked. Try again in a minute.")
                return None
            if not fanline_key() or store.status()["data_kind"] != "observed":
                raise ValueError("FanDuel refresh requires a configured observed workspace")
            next_feed_request = monotonic() + 60
            return sync_fanline(store)
        finally:
            feed_lock.release()

    from .ticket_watch import TicketWatch
    from .live_scores import LiveScores
    watcher = TicketWatch(store,capture)
    scores = LiveScores()

    class Handler(BaseHTTPRequestHandler):
        ticket_watch = watcher

        def application(self):
            return Application(store, datetime.now(UTC).isoformat())

        def encode_text(self, data):
            self.send_header("Vary", "Accept-Encoding")
            if accepts_gzip(self.headers.get("Accept-Encoding", "")):
                self.send_header("Content-Encoding", "gzip")
                return gzip.compress(data, compresslevel=4)
            return data

        def respond(self, value, status=200, *, compress=False):
            data = json.dumps(value, allow_nan=False, separators=(",", ":")).encode()
            self.send_response(status)
            if compress:
                data = self.encode_text(data)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path in ("/api/tracker", "/api/tracker-options", "/api/tracker-live"):
                from . import tracker
                try:
                    now = datetime.now(UTC)
                    if path == "/api/tracker-live":
                        ids = parse_qs(urlsplit(self.path).query).get("game", [])
                        self.respond(scores.boards(store, ids, now), compress=True)
                    elif path == "/api/tracker":
                        self.respond(dict(tracker.report(store,now), monitor=watcher.status()),compress=True)
                    else:
                        day = parse_qs(urlsplit(self.path).query).get("day", [""])[0]
                        self.respond(tracker.options(store,day,now),compress=True)
                except (TypeError,ValueError) as error:
                    self.respond({"error":str(error)},400)
                return
            if path in ("/api/screener", "/api/screener-model"):
                from .screener import slate_history

                with screen_locks[path]:
                    db_stamp = store.path.stat().st_mtime_ns
                    stamp, saved_at, data = screen_cache.get(path, (None, 0, None))
                    if data is None or stamp != db_stamp or monotonic() - saved_at > 25:
                        app = self.application()
                        data = (slate_history(app) if path == "/api/screener" else
                                app.paper_card(save=False, include_scores=True, book="fanduel"))
                        screen_cache[path] = (db_stamp, monotonic(), data)
                self.respond(data, compress=True)
                return
            asset = re.fullmatch(r"/nba-media/(headshots|teams)/([0-9]{1,10})", path)
            if asset:
                try:
                    mime, data = nba_image(*asset.groups())
                except (OSError, ValueError):
                    self.respond({"error": "NBA image unavailable"}, 404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "private, max-age=86400")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "sandbox; default-src 'none'; style-src 'unsafe-inline'")
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/refresh":
                self.respond(refresh.state())
                return
            if path == "/api/evidence":
                from .paper import evidence

                report = evidence(store, self.application().as_of)
                report["replay"] = store.latest_review()
                self.respond(report)
                return
            if path == "/api/state":
                state = self.application().state()
                state["fanline_enabled"] = state["data_kind"] == "observed" and bool(fanline_key())
                self.respond(state, compress=True)
                return
            paths = {
                "/": ("index.html", "text/html"),
                "/tracker.js": ("tracker.js", "text/javascript"),
                "/tracker.css": ("tracker.css", "text/css"),
                "/app.js": ("app.js", "text/javascript"),
                "/player.js": ("player.js", "text/javascript"),
                "/screener.js": ("screener.js", "text/javascript"),
                "/screener.css": ("screener.css", "text/css"),
                "/fanduel.png": ("fanduel.png", "image/png"),
                "/player.css": ("player.css", "text/css"),
                "/style.css": ("style.css", "text/css"),
            }
            if path not in paths:
                self.respond({"error": "Not found"}, 404)
                return
            filename, mime = paths[path]
            data = (WEB / filename).read_bytes()
            self.send_response(200)
            if mime.startswith("text/"):
                data = self.encode_text(data)
            self.send_header("Content-Type", f"{mime}; charset=utf-8" if mime.startswith("text/") else mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'",
            )
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            path = urlsplit(self.path).path
            if path not in ("/api/research", "/api/price", "/api/paper-card", "/api/refresh", "/api/refresh-fanduel", "/api/tracker", "/api/tracker-update"):
                self.respond({"error": "Not found"}, 404)
                return
            origin = self.headers.get("Origin")
            if origin and origin not in (
                f"http://127.0.0.1:{self.server.server_port}",
                f"http://localhost:{self.server.server_port}",
                served_origin,
            ):
                self.respond({"error": "Cross-origin requests are not allowed"}, 403)
                return
            if self.headers.get("Content-Type", "").split(";", 1)[0] != "application/json":
                self.respond({"error": "Expected application/json"}, 415)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 32768:
                    raise ValueError("Invalid request size")
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise ValueError("Expected an object")
                app = self.application()
                if path == "/api/refresh":
                    self.respond(refresh.start(), 202)
                elif path == "/api/refresh-fanduel":
                    try:
                        self.respond(capture(manual=True))
                    except ValueError as error:
                        msg = str(error)
                        self.respond({"error": msg}, 429 if "just checked" in msg else 409 if "already running" in msg else 400)
                elif path in ("/api/tracker", "/api/tracker-update"):
                    from . import tracker
                    if store.status()["data_kind"] != "observed":
                        raise ValueError("Log tickets in an observed workspace")
                    action = tracker.record if path == "/api/tracker" else tracker.update
                    self.respond(action(store,payload,app.as_of))
                elif path == "/api/price":
                    from .entry import record

                    self.respond(record(app, payload))
                elif path == "/api/paper-card":
                    if "opportunity" in payload:
                        if not isinstance(payload["opportunity"], dict):
                            raise ValueError("Expected an opportunity scope")
                        card = app.paper_card(
                            save=False, include_scores=True, scope=payload["opportunity"]
                        )
                        self.respond({
                            key: card[key] for key in ("as_of", "opportunity", "price_age_minutes")
                        })
                    else:
                        self.respond(app.paper_card())
                else:
                    self.respond(app.research(payload))
            except (ValueError, KeyError, TypeError) as error:
                self.respond({"error": str(error)}, 400)

        def log_message(self, format, *args):
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description="Local Courtside overhaul research workspace")
    parser.add_argument("--db", default="data/courtside-overhaul.sqlite3")
    parser.add_argument("--import-bundle", type=Path)
    parser.add_argument("--import-published-fanduel", type=Path, metavar="FOLDER",
                        help="Import archived FanDuel boards with pregame Git publication evidence")
    parser.add_argument("--import-fanduel-history", nargs=2, metavar=("ARCHIVE_FOLDER", "GIT_REVISION"),
                        help="Import dated Hoop Lab FanDuel pregame observations for completed NBA games")
    parser.add_argument(
        "--evaluate-history",
        type=date.fromisoformat,
        nargs=2,
        metavar=("FROM", "THROUGH"),
        help="Compare research projections with a last-ten baseline on earlier-game data",
    )
    parser.add_argument(
        "--sync-nba",
        type=date.fromisoformat,
        metavar="YYYY-MM-DD",
        help="Import a public NBA slate and final box scores",
    )
    parser.add_argument(
        "--sync-threes", action="store_true", help="Load NBA three-point splits for every saved final"
    )
    parser.add_argument(
        "--sync-passing",
        action="store_true",
        help="Backfill or recheck NBA potential assists for all loaded final games",
    )
    parser.add_argument("--availability", action="store_true", help="Capture official NBA injury and lineup information for today’s upcoming games")
    parser.add_argument(
        "--injuries",
        action="store_true",
        help="Fetch the latest official NBA injury report for the loaded upcoming games",
    )
    parser.add_argument(
        "--odds-book",
        help="Capture standard props for one book. FanDuel uses FanLine Wire. Other books use The Odds API.",
    )
    parser.add_argument(
        "--capture-prices", action="store_true",
        help="Capture today's pregame board once and freeze qualifying paper selections",
    )
    parser.add_argument(
        "--history-days", type=int, default=0, help="Also import this many preceding NBA days (max 31)"
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Use invented fixtures in an automatically deleted temporary database",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Run a foreground localhost preview, never a background service",
    )
    parser.add_argument("--port", type=int, default=8777)
    parser.add_argument(
        "--tailscale-origin", type=tailscale_origin,
        help="Exact private HTTPS origin allowed to submit browser requests through Tailscale Serve",
    )
    parser.add_argument("--sync-player-dashboard", metavar="SEASON", help="Capture NBA regular-season play types and shot types")
    args = parser.parse_args()
    if args.sync_player_dashboard and (args.demo or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", args.sync_player_dashboard)):
        parser.error("Use an observed NBA season such as 2026-27")
    if args.demo and (args.import_bundle or args.sync_nba or args.sync_passing or args.sync_threes or args.injuries or args.availability
                      or args.import_fanduel_history or args.import_published_fanduel):
        parser.error("Demo and observed imports must be separate")
    if args.capture_prices and (args.demo or args.sync_nba or not args.odds_book):
        parser.error("--capture-prices needs --odds-book and an already loaded observed slate")
    if args.odds_book and (args.demo or not (args.serve or args.sync_nba or args.capture_prices)):
        parser.error("--odds-book requires --capture-prices, --serve, or --sync-nba")
    temporary = tempfile.TemporaryDirectory(prefix="courtside-overhaul-demo-") if args.demo else None
    try:
        store = Store(Path(temporary.name) / "demo.sqlite3" if temporary else args.db)
        if args.sync_nba:
            from .nba import sync

            report = sync(store, args.sync_nba, args.history_days)
            print(json.dumps(report, indent=2), flush=True)
            if args.odds_book:
                from .odds import sync_odds

                try:
                    print(json.dumps(sync_odds(store, args.sync_nba, args.odds_book), indent=2))
                except ValueError as error:
                    parser.exit(1, str(error) + "\n")
            if report["failures"] and not args.serve:
                raise SystemExit(1)
        if args.demo:
            store.import_bundle(demo_bundle(datetime.now(UTC).isoformat()))
        if args.import_bundle:
            print(json.dumps(store.import_bundle(json.loads(args.import_bundle.read_text()))))
        if args.import_published_fanduel:
            from .line_archive import import_published_boards

            print(json.dumps(import_published_boards(store, args.import_published_fanduel, datetime.now(UTC)), indent=2))
        if args.import_fanduel_history:
            from .line_archive import import_archive

            folder, revision = args.import_fanduel_history
            print(json.dumps(import_archive(store, Path(folder), revision, datetime.now(UTC)), indent=2))
        if args.capture_prices:
            from .odds import sync_odds

            day = datetime.now(ZoneInfo("America/Toronto")).date()
            try:
                capture = sync_odds(store, day, args.odds_book)
            except ValueError as error:
                parser.exit(1, str(error) + "\n")
            card = Application(store, datetime.now(UTC).isoformat()).paper_card()
            print(json.dumps({
                "slate": day.isoformat(), "book": args.odds_book, **capture,
                "paper_singles": len(card["singles"]), "paper_pairs": len(card["slices"]),
            }, indent=2))
        if args.sync_player_dashboard:
            from .player_dashboard import sync_dashboard

            print(json.dumps(sync_dashboard(store, args.sync_player_dashboard)), flush=True)
        if args.sync_passing:
            from .passing import sync_passing

            passing = sync_passing(store)
            print(json.dumps(passing, indent=2), flush=True)
            if passing["warnings"] and not args.serve:
                raise SystemExit(1)
        if args.sync_threes:
            from .shooting_feed import sync_threes

            shooting = sync_threes(store)
            print(json.dumps(shooting, indent=2), flush=True)
            if shooting["warnings"] and not args.serve:
                raise SystemExit(1)
        if args.availability:
            from .availability import refresh_availability

            print(json.dumps(refresh_availability(store, discover=True), indent=2))
        if args.injuries:
            from .injuries import sync_report

            print(json.dumps(sync_report(store), indent=2))
        if args.evaluate_history:
            from .defense import historical_batches
            from .matchup_trial import trial
            from .replay import review

            cutoff = datetime.now(UTC).isoformat()
            logs, boxes = store.log_history(cutoff)
            contexts = [game for _, _, game in store.nba_snapshots(cutoff)]
            report = review(
                logs, *args.evaluate_history,
                defensive_batches=historical_batches(store, contexts, boxes, cutoff),
            )

            report["spatial_trial"] = trial(store, *args.evaluate_history)
            store.save_review(report)
            print(json.dumps(report, indent=2))
        if not args.serve:
            print(json.dumps(store.status(), indent=2))
            return
        server = ThreadingHTTPServer(
            ("127.0.0.1", args.port),
            handler_for(store, args.odds_book, served_origin=args.tailscale_origin),
        )
        print(f"Local preview: http://127.0.0.1:{args.port}", flush=True)
        watcher = server.RequestHandlerClass.ticket_watch
        if not args.demo:
            watcher.start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            watcher.stop()
            server.server_close()
    finally:
        if temporary:
            temporary.cleanup()


if __name__ == "__main__":
    main()
