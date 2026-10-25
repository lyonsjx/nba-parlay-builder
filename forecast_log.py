"""Append-only local pregame forecast/price evidence for later evaluation.

This is separate from the user's bet journal. Recording a forecast places no bet.
"""
from datetime import datetime, timezone
from contextlib import closing
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from points import BOOKS, quote_is_fresh


class ForecastStore:
    def __init__(self,path):
        self.path=Path(path)

    def record(self,rows,now=None):
        now=now or datetime.now(timezone.utc)
        day=now.astimezone(ZoneInfo('America/Toronto')).date().isoformat()
        records=[]
        code_hash=hashlib.sha256(Path(__file__).with_name('recommendations.py').read_bytes()).hexdigest()
        for row in rows:
            model=row.get('recommendation') or {}
            if model.get('status')!='ready' or not model.get('eligible') or model.get('asOfDate')!=day:continue
            if row.get('book') not in BOOKS or not str(row.get('playerId','')).isdigit():continue
            if not str(row.get('gameId','')).isdigit() or len(str(row['gameId']))!=10:continue
            if row.get('priceStale') or row.get('offerUnavailable') or row.get('gameStatus')!=1:continue
            checked=row.get('checkedAt') or row.get('updatedAt')
            if not quote_is_fresh(checked,now):continue
            try:
                starts=datetime.fromisoformat(row['startsAt'].replace('Z','+00:00'))
                if starts<=now:continue
                decimal=float(row['decimal']);probability=float(model['estimatedHit'])
                if not math.isfinite(decimal) or decimal<=1 or not math.isfinite(probability) or not 0<probability<100:continue
            except (KeyError,TypeError,ValueError):continue
            snapshot={key:row.get(key) for key in ('book','gameId','gameLabel','playerId','name','team','metric','threshold','american','decimal','breakEven','startsAt','gameStatus')}
            snapshot.update(checkedAt=checked,modelCodeSha256=code_hash,recommendation=model)
            encoded=json.dumps(snapshot,sort_keys=True,separators=(',',':'),allow_nan=False)
            identity=hashlib.sha256(encoded.encode()).hexdigest()
            records.append((identity,now.isoformat(),model['version'],row['book'],row['gameId'],row['playerId'],row['metric'],row['threshold'],row['startsAt'],checked,decimal,probability/100,encoded))
        if not records:return 0
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(self.path,timeout=10)) as connection, connection:
            connection.execute('''CREATE TABLE IF NOT EXISTS forecasts (
                id TEXT PRIMARY KEY, recorded_at TEXT NOT NULL, model_version TEXT NOT NULL,
                book TEXT NOT NULL, game_id TEXT NOT NULL, player_id TEXT NOT NULL,
                metric TEXT NOT NULL, threshold INTEGER NOT NULL, starts_at TEXT NOT NULL,
                checked_at TEXT NOT NULL, decimal REAL NOT NULL, probability REAL NOT NULL,
                snapshot_json TEXT NOT NULL)''')
            connection.execute('CREATE INDEX IF NOT EXISTS forecast_game ON forecasts(game_id,book,recorded_at)')
            before=connection.total_changes
            connection.executemany('INSERT OR IGNORE INTO forecasts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',records)
            return connection.total_changes-before
