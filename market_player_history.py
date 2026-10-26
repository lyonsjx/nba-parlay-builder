"""Small descriptive display payload from history the board already loaded.

No probability, price, role inference, IO, or additional history requests.
"""
from datetime import date
import math
import re

COMBOS = {'PRA': ('PTS', 'REB', 'AST'), 'PR': ('PTS', 'REB'),
          'PA': ('PTS', 'AST'), 'RA': ('REB', 'AST')}
METRICS = {'PTS', 'REB', 'AST', 'FG3M', 'STL', 'BLK', 'TOV', *COMBOS}


def recent_performances(data, player_id, model, game_id, metric):
    """At most five played current-season games, oldest to newest.

    NBA logs have dates rather than final timestamps, so exclude the entire
    selected game date. Missing observations are never converted into zeroes.
    """
    base = {'version': 1, 'playerId': str(player_id), 'gameId': game_id,
            'season': model['currentSeason'], 'seasonType': model['seasonType'],
            'asOfDate': model['asOfDate'], 'metric': metric, 'games': [],
            'available': False, 'stale': bool(data and data.get('stale'))}
    if not data or metric not in METRICS:
        return base
    if (data.get('player', {}).get('id') is not None and str(data['player']['id']) != str(player_id)
            or data.get('season') not in (None, model['currentSeason'])
            or data.get('seasonType') not in (None, model['seasonType'])):
        return base
    cutoff = date.fromisoformat(model['asOfDate'])
    year = int(model['currentSeason'][:4])
    start, end = date(year, 10, 1), date(year + 1, 10, 1)
    records, conflicts = {}, set()
    for game in data.get('games', []):
        try:
            gid = str(game['id']); day = date.fromisoformat(game['date'])
            minutes = game['MIN']
            if (not re.fullmatch(r'\d{10}', gid) or gid == str(game_id)
                    or not start <= day < min(cutoff, end)
                    or isinstance(minutes, bool) or not isinstance(minutes, (float, int))
                    or not math.isfinite(minutes) or minutes <= 0
                    or game.get('result') not in ('W', 'L')):
                continue
            values = [game[k] for k in COMBOS.get(metric, (metric,))]
            if any(isinstance(v, bool) or not isinstance(v, (float, int))
                   or not math.isfinite(v) or v < 0 or v != int(v) for v in values):
                continue
            item = {'id': gid, 'date': day.isoformat(), 'value': int(sum(values)),
                    'team': game.get('team'), 'opponent': game.get('opponent')}
            if gid in records and records[gid] != item:
                conflicts.add(gid)
            records[gid] = item
        except (KeyError, TypeError, ValueError):
            continue
    games = sorted((g for gid, g in records.items() if gid not in conflicts),
                   key=lambda g: (g['date'], g['id']))[-5:]
    return {**base, 'available': True, 'fetchedAt': data.get('fetchedAt'), 'games': games}
