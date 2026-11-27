from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path

from .domain import GameLog, Market, PairQuote, utc

SCHEMA = """
CREATE TABLE IF NOT EXISTS book_balance_snapshots (
 book TEXT NOT NULL, reported_at TEXT NOT NULL,
 initial_deposit_cents INTEGER NOT NULL CHECK(initial_deposit_cents>=0),
 available_cents INTEGER NOT NULL CHECK(available_cents>=0),
 pending_cash_cents INTEGER NOT NULL CHECK(pending_cash_cents>=0),
 pending_bonus_cents INTEGER NOT NULL CHECK(pending_bonus_cents>=0),
 PRIMARY KEY(book, reported_at)
);
CREATE TABLE IF NOT EXISTS tracked_tickets (
 id TEXT PRIMARY KEY, recorded TEXT NOT NULL, placed TEXT NOT NULL, book TEXT NOT NULL,
 stake REAL NOT NULL CHECK(stake>0), price REAL NOT NULL CHECK(price>1), legs TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ticket_reads (
 ticket TEXT PRIMARY KEY REFERENCES tracked_tickets(id), payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ticket_updates (
 ticket TEXT NOT NULL REFERENCES tracked_tickets(id), version INTEGER NOT NULL,
 kind TEXT NOT NULL, recorded TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(ticket,version)
);
CREATE TABLE IF NOT EXISTS archived_fanduel_lines (
 game_id TEXT NOT NULL, team_id TEXT NOT NULL, player_id TEXT NOT NULL, stat TEXT NOT NULL,
 captured TEXT NOT NULL, starts_at TEXT NOT NULL, line REAL NOT NULL, over_american INTEGER NOT NULL,
 under_american INTEGER NOT NULL, source TEXT NOT NULL, received TEXT NOT NULL,
 PRIMARY KEY(game_id,team_id,player_id,stat,captured)
);
CREATE TABLE IF NOT EXISTS player_dashboards (
 season TEXT NOT NULL, phase TEXT NOT NULL, received TEXT NOT NULL, payload TEXT NOT NULL,
 PRIMARY KEY(season,phase,received)
);
CREATE TABLE IF NOT EXISTS pregame_lineups (
 game_id TEXT NOT NULL, team_id TEXT NOT NULL, started TEXT NOT NULL, received TEXT NOT NULL,
 payload TEXT NOT NULL, PRIMARY KEY(game_id,team_id,started)
);
CREATE INDEX IF NOT EXISTS lineup_receipts ON pregame_lineups(received);
CREATE TABLE IF NOT EXISTS injury_reports (
 published TEXT NOT NULL, received TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(published,received)
);
CREATE TABLE IF NOT EXISTS shot_classes (
 game_id TEXT NOT NULL, event_id TEXT NOT NULL, received TEXT NOT NULL, payload TEXT NOT NULL,
 PRIMARY KEY(game_id,event_id,received)
);
CREATE TABLE IF NOT EXISTS nba_shooting (
 day TEXT NOT NULL, season TEXT NOT NULL, phase TEXT NOT NULL, series TEXT NOT NULL,
 received TEXT NOT NULL, source TEXT NOT NULL, payload TEXT NOT NULL,
 PRIMARY KEY(day,season,phase,series,received)
);
CREATE TABLE IF NOT EXISTS fanduel_board_checks (
 received TEXT PRIMARY KEY, sequence INTEGER NOT NULL, confirmed TEXT
);
CREATE TABLE IF NOT EXISTS fanduel_milestones (
 game_id TEXT NOT NULL, received TEXT NOT NULL, payload TEXT NOT NULL,
 PRIMARY KEY(game_id, received)
);
CREATE TABLE IF NOT EXISTS boards (
 game_id TEXT NOT NULL, book TEXT NOT NULL, received TEXT NOT NULL, payload TEXT NOT NULL,
 PRIMARY KEY(game_id, book, received)
);
CREATE TABLE IF NOT EXISTS nba_games (
 id TEXT NOT NULL, received TEXT NOT NULL, digest TEXT NOT NULL, context TEXT NOT NULL,
 logs TEXT NOT NULL, shots TEXT NOT NULL, PRIMARY KEY(id, received)
);
CREATE TABLE IF NOT EXISTS logs (
 game_id TEXT NOT NULL, player_id TEXT NOT NULL, available_at TEXT NOT NULL,
 payload TEXT NOT NULL, PRIMARY KEY(game_id, player_id, available_at)
);
CREATE TABLE IF NOT EXISTS markets (
 id TEXT NOT NULL, observed_at TEXT NOT NULL, payload TEXT NOT NULL,
 PRIMARY KEY(id, observed_at)
);
CREATE TABLE IF NOT EXISTS quotes (
 id TEXT NOT NULL, observed_at TEXT NOT NULL, payload TEXT NOT NULL,
 PRIMARY KEY(id, observed_at)
);
CREATE TABLE IF NOT EXISTS forecasts (
 id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.executescript(SCHEMA)
            db.commit()

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def import_bundle(self, bundle: dict) -> dict:
        if bundle.get("schema_version") != 1:
            raise ValueError("Expected canonical import schema_version=1")
        # Validate the whole batch before changing the database.
        logs = [
            GameLog(**{**row, "early_exit_ids": tuple(row.get("early_exit_ids", []))})
            for row in bundle.get("logs", [])
        ]
        markets = [Market(**row) for row in bundle.get("markets", [])]
        quotes = [
            PairQuote(**{**row, "leg_keys": tuple(row["leg_keys"])}) for row in bundle.get("quotes", [])
        ]
        counts = {"logs": 0, "markets": 0, "quotes": 0}
        classes = bundle.get("shot_classifications", [])
        if classes:
            counts["shot_classes"] = 0
        kind = "synthetic" if bundle.get("synthetic") is True else "observed"
        with closing(self.connect()) as db, db:
            existing = db.execute("SELECT value FROM metadata WHERE key='data_kind'").fetchone()
            if existing and existing[0] != kind:
                raise ValueError("Synthetic and observed data must use separate databases")
            db.execute("INSERT OR IGNORE INTO metadata VALUES ('data_kind', ?)", (kind,))
            for row in classes:
                if row.get("shot_type") not in (
                    "catch_and_shoot",
                    "pull_up",
                    "other",
                    "unknown",
                ) or not row.get("source"):
                    raise ValueError("Tracking classification needs a measured shot type and source")
                if not all(
                    isinstance(row.get(k), str) and row[k]
                    for k in ("game_id", "event_id", "shooter", "team")
                ):
                    raise ValueError(
                        "A tracking classification needs exact NBA event, player and team IDs"
                    )
                values = (
                    row["game_id"],
                    row["event_id"],
                    utc(row["available_at"]).isoformat(),
                    json.dumps(row, sort_keys=True),
                )
                self._insert_immutable(
                    db, "shot_classes", ("game_id", "event_id", "received"), values, counts
                )
            for row in logs:
                values = (
                    row.game_id,
                    row.player_id,
                    utc(row.available_at).isoformat(),
                    json.dumps(asdict(row), sort_keys=True),
                )
                self._insert_immutable(
                    db, "logs", ("game_id", "player_id", "available_at"), values, counts
                )
            for row in markets:
                payload = asdict(row)
                if payload.pop("confirmed_at", None) is not None:
                    raise ValueError("Only a verified board can confirm a market")
                values = (
                    row.id,
                    utc(row.observed_at).isoformat(),
                    json.dumps(payload, sort_keys=True),
                )
                self._insert_immutable(db, "markets", ("id", "observed_at"), values, counts)
            for row in quotes:
                values = (
                    row.id,
                    utc(row.observed_at).isoformat(),
                    json.dumps(asdict(row), sort_keys=True),
                )
                self._insert_immutable(db, "quotes", ("id", "observed_at"), values, counts)
        return counts

    @staticmethod
    def _insert_immutable(db, table, key_columns, values, counts):
        where = " AND ".join(f"{column}=?" for column in key_columns)
        old = db.execute(f"SELECT payload FROM {table} WHERE {where}", values[:-1]).fetchone()
        if old and old[0] != values[-1]:
            raise ValueError(
                f"Conflicting immutable {table} snapshot; provide a later observation timestamp"
            )
        if not old:
            db.execute(f"INSERT INTO {table} VALUES ({','.join('?' for _ in values)})", values)
            counts[table] += 1

    def log_history(self, as_of):
        boxes = {
            gid: [GameLog(**{**entry, "available_at": received}) for entry in entries]
            for gid, received, entries in self.nba_snapshots(as_of, "logs")
        }
        history = self._imported("logs", as_of)
        for rows in boxes.values():
            history.extend(rows)
        return history, boxes

    def load(self, table: str, as_of: str | None = None):
        if table == "logs":
            return self.log_history(as_of)[0]
        return self._imported(table, as_of)

    def _imported(self, table, as_of):
        mapping = {
            "logs": (GameLog, "available_at"),
            "markets": (Market, "observed_at"),
            "quotes": (PairQuote, "observed_at"),
        }
        if table not in mapping:
            raise ValueError("Unknown table")
        cls, timestamp = mapping[table]
        query = f"SELECT payload FROM {table}"
        params = ()
        if as_of:
            query += f" WHERE {timestamp}<=?"
            params = (utc(as_of).isoformat(),)
        with closing(self.connect()) as db:
            rows = [json.loads(row[0]) for row in db.execute(query, params)]
        for row in rows:
            if "leg_keys" in row:
                row["leg_keys"] = tuple(row["leg_keys"])
            if "early_exit_ids" in row:
                row["early_exit_ids"] = tuple(row["early_exit_ids"])
        return [cls(**row) for row in rows]

    def shot_classes(self, as_of):
        query = """SELECT payload FROM shot_classes JOIN
          (SELECT game_id,event_id,max(received) received FROM shot_classes WHERE received<=?
           GROUP BY game_id,event_id) USING(game_id,event_id,received)"""
        with closing(self.connect()) as db:
            rows = [json.loads(v) for (v,) in db.execute(query, (utc(as_of).isoformat(),))]
        return {(r["game_id"], r["event_id"], r["team"], r["shooter"]): r["shot_type"] for r in rows}

    def save_shooting(self, day, season, phase, batch, received, started):
        received, started = utc(received).isoformat(), utc(started).isoformat()
        changed = 0
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT value FROM metadata WHERE key='data_kind'").fetchone() != ("observed",):
                raise ValueError("Shooting data requires an observed NBA workspace")
            for series, (source, rows) in batch.items():
                key = (day, season, phase, series)
                payload = json.dumps(rows, sort_keys=True, separators=(",", ":"))
                last = db.execute(
                    """SELECT received,source,payload FROM nba_shooting WHERE
                    day=? AND season=? AND phase=? AND series=? ORDER BY received DESC LIMIT 1""", key,
                ).fetchone()
                if last and last[1:] == (source, payload):
                    continue
                if last and (last[0] > started or last[0] >= received):
                    raise ValueError("A newer NBA shooting observation already exists")
                if last and not rows and last[2] != "{}":
                    raise ValueError(f"Empty NBA {series} response after a populated observation")
                db.execute("INSERT INTO nba_shooting VALUES (?,?,?,?,?,?,?)",
                           (*key, received, source, payload))
                changed += 1
        return changed

    def shooting(self, season, as_of):
        query = """SELECT day,phase,series,payload FROM nba_shooting JOIN
          (SELECT day,season,phase,series,max(received) received FROM nba_shooting
          WHERE season=? AND received<=? GROUP BY day,season,phase,series)
          USING(day,season,phase,series,received)"""
        result = {}
        with closing(self.connect()) as db:
            for day, phase, kind, raw in db.execute(query, (season, utc(as_of).isoformat())):
                result.setdefault((day, season, phase), {})[kind] = json.loads(raw)
        return result

    def save_board(self, game_id, book, received, markets):
        self.save_boards(book, received, {game_id: markets})

    def save_boards(self, book, received, boards, *, started=None, milestones=None, wire_version=None):
        received = utc(received).isoformat()
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            kind = db.execute("SELECT value FROM metadata WHERE key='data_kind'").fetchone()
            if not kind or kind[0] != "observed":
                raise ValueError("Sync an observed NBA slate before adding a sportsbook board")
            if wire_version is not None:
                sequence, newest = wire_version
                prior = db.execute("SELECT received,sequence,confirmed FROM fanduel_board_checks "
                                   "ORDER BY received DESC LIMIT 1").fetchone()
                if prior:
                    last_seen, last_sequence, confirmed = prior
                    replay = sequence < last_sequence and (newest is None or newest <= utc(last_seen))
                    if utc(last_seen) >= utc(started) or replay:
                        raise ValueError("A newer FanLine Wire board was already seen")
                    # A repeated version may be a frozen upstream board.
                    if sequence != last_sequence:
                        confirmed = received
                else:
                    # On first contact the only upstream clock available is market activity.
                    confirmed = newest.isoformat() if newest else None
                db.execute("INSERT INTO fanduel_board_checks VALUES (?,?,?)", (received, sequence, confirmed))
            for game_id, markets in boards.items():
                if started is not None and db.execute(
                    "SELECT 1 FROM boards WHERE game_id=? AND book=? AND received>=? LIMIT 1",
                    (game_id, book, utc(started).isoformat()),
                ).fetchone():
                    raise ValueError("A newer sportsbook capture already exists")
                markets = [{k: v for k, v in row.items() if k != "confirmed_at"} for row in markets]
                self._insert_immutable(
                    db, "boards", ("game_id", "book", "received"),
                    (game_id, book, received, json.dumps(markets, sort_keys=True)), {"boards": 0},
                )

                if milestones and game_id in milestones:
                    self._insert_immutable(
                        db, "fanduel_milestones", ("game_id", "received"),
                        (game_id, received, json.dumps(milestones[game_id], sort_keys=True)),
                        {"fanduel_milestones": 0},
                    )

    def fanduel_milestones(self, games, as_of):
        """Read only the alternatives attached to the latest eligible FanDuel snapshot."""
        rows = []
        cutoff = utc(as_of).isoformat()
        with closing(self.connect()) as db:
            for game in games:
                row = db.execute("""
                    SELECT m.payload,c.confirmed FROM fanduel_milestones m
                    LEFT JOIN fanduel_board_checks c USING(received) WHERE m.game_id=? AND m.received=(
                        SELECT max(received) FROM boards WHERE game_id=? AND book='fanduel'
                        AND received<=? AND received<?)
                    """, (game["id"], game["id"], cutoff, utc(game["startsAt"]).isoformat())).fetchone()
                if row:
                    rows.extend(self.confirmed_offer(r, row[1]) for r in json.loads(row[0])
                                if utc(r["starts_at"]) == utc(game["startsAt"]))
        return rows

    @staticmethod
    def confirmed_offer(row, confirmed):
        if confirmed and utc(confirmed) >= utc(row["observed_at"]):
            return {**row, "confirmed_at": confirmed}
        return row

    def wire_board_status(self):
        with closing(self.connect()) as db:
            row = db.execute("SELECT received,confirmed FROM fanduel_board_checks ORDER BY received DESC LIMIT 1").fetchone()
        return {"received": row[0], "confirmed": row[1]} if row else {}

    def board_markets(self, as_of):
        query = """SELECT payload,confirmed FROM boards JOIN
          (SELECT game_id,book,max(received) received FROM boards WHERE received<=?
           GROUP BY game_id,book) USING(game_id,book,received)
           LEFT JOIN fanduel_board_checks c ON book='fanduel' AND c.received=boards.received"""
        with closing(self.connect()) as db:
            return [
                Market(**self.confirmed_offer(row, confirmed))
                for blob, confirmed in db.execute(query, (utc(as_of).isoformat(),))
                for row in json.loads(blob)
            ]

    def historical_lines(self, games, *, as_of=None):
        """Latest available standard line per player/stat/book before each actual tip."""
        cutoffs = {g["id"]: utc(g["startsAt"]).isoformat() for g in games}
        cutoff = utc(as_of).isoformat() if as_of else "9999"
        latest = {}

        def add(row):
            gid = row["game_id"]
            if (gid not in cutoffs or utc(row["starts_at"]).isoformat() != cutoffs[gid]
                    or utc(row["observed_at"]).isoformat() >= cutoffs[gid]):
                return
            key = (gid, row["team_id"], row["player_id"], row["stat"], row["book"])
            if key not in latest or utc(row["observed_at"]) > utc(latest[key]["observed_at"]):
                latest[key] = row

        if cutoffs:
            with closing(self.connect()) as db:
                for raw, in db.execute("SELECT payload FROM markets WHERE observed_at < ? AND observed_at <= ?",
                                       (max(cutoffs.values()), cutoff)):
                    add(json.loads(raw))
                for gid, tip in cutoffs.items():
                    for raw, in db.execute("""
                        SELECT payload FROM boards JOIN (
                            SELECT game_id,book,max(received) received FROM boards
                            WHERE game_id=? AND received<? AND received<=? GROUP BY game_id,book
                        ) USING(game_id,book,received)""", (gid, tip, cutoff)):
                        for row in json.loads(raw):
                            add(row)
        return latest

    def player_research_lines(self, games, as_of):
        """Supplement local observations with externally archived pregame evidence in research only."""
        games = list(games)
        latest = self.historical_lines(games, as_of=as_of)
        local_keys = set(latest)
        with closing(self.connect()) as db:
            for game in games:
                tip = utc(game["startsAt"]).isoformat()
                for tid, pid, stat, stamp, line, source in db.execute("""
                    SELECT team_id,player_id,stat,captured,line,source FROM archived_fanduel_lines
                    WHERE game_id=? AND starts_at=? AND captured<? AND received<=?
                    ORDER BY captured
                """, (game["id"], tip, tip, utc(as_of).isoformat())):
                    key = (game["id"], tid, pid, stat, "fanduel")
                    if key not in local_keys:
                        latest[key] = {"line": line, "observed_at": stamp, "source": source}
        return latest

    def latest_nba_game(self, game_id):
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT context,logs,shots,received FROM nba_games WHERE id=? ORDER BY received DESC LIMIT 1",
                (game_id,),
            ).fetchone()
        if row is None:
            raise ValueError("No saved NBA game")
        return json.loads(row[0]), json.loads(row[1]), json.loads(row[2]), row[3]

    def save_nba_game(self, game, logs, shots, received, *, expected_previous=None):
        received = utc(received).isoformat()
        # Arrival time is stored once for the entire verified snapshot.
        logs = [{k: v for k, v in row.items() if k != "available_at"} for row in logs]
        game = dict(game)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT value FROM metadata WHERE key='data_kind'").fetchone()
            if existing and existing[0] != "observed":
                raise ValueError("Use a separate database for observed NBA data")
            db.execute("INSERT OR IGNORE INTO metadata VALUES ('data_kind','observed')")
            last = db.execute(
                "SELECT received,digest,context,logs FROM nba_games WHERE id=? ORDER BY received DESC LIMIT 1",
                (game["id"],),
            ).fetchone()
            if expected_previous is not None and (not last or last[0] != expected_previous):
                raise ValueError("NBA box changed during passing import; retry the game")
            if last and expected_previous is None and game.get("status") == 3:
                from .passing import retain_passing

                previous = json.loads(last[2])
                if previous.get("passing_source"):
                    retain_passing(game, logs, previous, json.loads(last[3]))
            parts = [
                json.dumps(value, sort_keys=True, separators=(",", ":")) for value in (game, logs, shots)
            ]
            digest = hashlib.sha256("\n".join(parts).encode()).hexdigest()
            if last and last[1] == digest:
                return False
            if last and last[0] >= received:
                raise ValueError("NBA snapshot conflicts with a newer or simultaneous observation")
            db.execute(
                "INSERT INTO nba_games VALUES (?,?,?,?,?,?)",
                (game["id"], received, digest, *parts),
            )
        return True

    def nba_snapshots(self, as_of, part="context"):
        if part not in ("context", "logs", "shots"):
            raise ValueError("Unknown NBA snapshot field")
        cutoff = utc(as_of).isoformat() if as_of else "9999"
        query = f"""SELECT n.id,n.received,n.{part} FROM nba_games n JOIN
          (SELECT id,max(received) received FROM nba_games WHERE received<=? GROUP BY id)
          latest USING (id,received)"""
        with closing(self.connect()) as db:
            return [(gid, stamp, json.loads(data)) for gid, stamp, data in db.execute(query, (cutoff,))]

    def save_lineups(self, teams, started, received):
        start, seen = utc(started), utc(received)
        if seen < start:
            raise ValueError("Invalid lineup observation time")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if teams and db.execute("SELECT value FROM metadata WHERE key='data_kind'").fetchone() != ("observed",):
                raise ValueError("NBA lineups require an observed database")
            for gid, tid, payload in teams:
                if seen >= utc(payload["starts_at"]):
                    raise ValueError("Post-tip lineup cannot be used for pregame reads")
                raw = json.dumps(payload, sort_keys=True, allow_nan=False)
                key = (gid, tid, start.isoformat())
                prev = db.execute("SELECT payload FROM pregame_lineups WHERE game_id=? AND team_id=? AND started=?", key).fetchone()
                if prev:
                    if prev[0] != raw:
                        raise ValueError("Conflicting lineup observation")
                    continue
                # Source timestamps are timezone-unspecified. Only compare editions for
                # the same game, team and scheduled tip, never to our receipt clock.
                previous = db.execute(
                    "SELECT payload FROM pregame_lineups WHERE game_id=? AND team_id=? AND started<? ORDER BY started DESC LIMIT 1",
                    key,
                ).fetchone()
                if previous:
                    prior = json.loads(previous[0])
                    old, new = prior.get("source_revision"), payload.get("source_revision")
                    if old and new and prior["starts_at"] == payload["starts_at"] and new < old:
                        continue
                db.execute("INSERT INTO pregame_lineups VALUES (?,?,?,?,?)", (*key, seen.isoformat(), raw))

    def lineup_snapshots(self, as_of):
        now = utc(as_of)
        with closing(self.connect()) as db:
            rows = db.execute("""SELECT game_id,team_id,received,payload FROM pregame_lineups
                JOIN (SELECT game_id,team_id,max(started) started FROM pregame_lineups
                      WHERE received BETWEEN ? AND ? GROUP BY game_id,team_id)
                USING(game_id,team_id,started)""", ((now - timedelta(days=1)).isoformat(), now.isoformat()))
            return {(g, t): dict(json.loads(raw), received=stamp) for g, t, stamp, raw in rows}

    def save_report(self, published, received, report):
        if utc(received) < utc(published):
            raise ValueError("Report has a future publication time")
        with closing(self.connect()) as db, db:
            existing = db.execute(
                "SELECT payload FROM injury_reports WHERE published=? ORDER BY received DESC LIMIT 1",
                (published,),
            ).fetchone()
            payload = json.dumps(report, sort_keys=True)
            if not existing or existing[0] != payload:
                db.execute("INSERT INTO injury_reports VALUES (?,?,?)", (published, received, payload))

    def latest_report(self, as_of):
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT published,payload,received FROM injury_reports WHERE received<=? ORDER BY published DESC,received DESC LIMIT 1",
                (utc(as_of).isoformat(),),
            ).fetchone()
        return dict(json.loads(row[1]), published=row[0], received=row[2]) if row else None

    def save_dashboard(self, season, phase, snapshot, received, started):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT value FROM metadata WHERE key='data_kind'").fetchone() != ("observed",):
                raise ValueError("NBA dashboards need an observed workspace")
            last = db.execute("SELECT received,payload FROM player_dashboards WHERE season=? AND phase=? ORDER BY received DESC LIMIT 1",
                              (season, phase)).fetchone()
            payload = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
            if last and last[1] == payload:
                return
            if last and last[0] >= utc(started).isoformat():
                raise ValueError("A newer NBA dashboard already exists")
            db.execute("INSERT INTO player_dashboards VALUES (?,?,?,?)", (season, phase, utc(received).isoformat(), payload))

    def dashboard(self, season, phase, as_of):
        with closing(self.connect()) as db:
            row = db.execute("SELECT payload,received FROM player_dashboards WHERE season=? AND phase=? AND received<=? ORDER BY received DESC LIMIT 1",
                             (season, phase, utc(as_of).isoformat())).fetchone()
        return (json.loads(row[0]), row[1]) if row else ({}, None)

    def save_review(self, report):
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT OR REPLACE INTO metadata VALUES ('latest_review',?)", (json.dumps(report),)
            )

    def latest_review(self):
        with closing(self.connect()) as db:
            row = db.execute("SELECT value FROM metadata WHERE key='latest_review'").fetchone()
        return json.loads(row[0]) if row else None

    def paper_forecasts(self, as_of):
        with closing(self.connect()) as db:
            return [
                json.loads(row[0])
                for row in db.execute(
                    "SELECT payload FROM forecasts WHERE id LIKE 'paper:%' AND created_at<=? ORDER BY created_at",
                    (utc(as_of).isoformat(),),
                )
            ]

    def record_forecast(self, id: str, created_at: str, payload: dict):
        encoded = json.dumps(payload, sort_keys=True)
        with closing(self.connect()) as db, db:
            old = db.execute("SELECT created_at,payload FROM forecasts WHERE id=?", (id,)).fetchone()
            values = (utc(created_at).isoformat(), encoded)
            if old and old != values:
                raise ValueError("Frozen forecasts cannot be overwritten")
            db.execute("INSERT OR IGNORE INTO forecasts VALUES (?,?,?)", (id, *values))

    def status(self) -> dict:
        with closing(self.connect()) as db:
            counts = {
                name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
                for name in ("logs", "markets", "quotes", "forecasts")
            }
            counts["nba_games"] = db.execute("SELECT count(DISTINCT id) FROM nba_games").fetchone()[0]
            counts["markets"] += db.execute(
                "SELECT coalesce(sum(json_array_length(payload)),0) FROM boards"
            ).fetchone()[0]
            counts["logs"] += db.execute("""SELECT coalesce(sum(json_array_length(logs)),0)
              FROM nba_games JOIN (SELECT id,max(received) received FROM nba_games GROUP BY id)
              USING(id,received)""").fetchone()[0]
            kind = db.execute("SELECT value FROM metadata WHERE key='data_kind'").fetchone()
        return {"counts": counts, "data_kind": kind[0] if kind else "empty"}
