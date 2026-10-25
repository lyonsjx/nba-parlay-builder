"""Private, bounded cache-only research view. No worker or provider requests."""
from urllib.parse import urlsplit, parse_qs
import copy
from access_policy import allowed_request
from player_explorer import PlayerExplorer
from datetime import datetime, timezone


def cached_market_rows(jobs, gid, book, ids, now):
    """Newest board per category, including empty/withdrawn observations."""
    from parlay_service import observation_time
    fields = ('id', 'book', 'gameId', 'playerId', 'name', 'team', 'metric', 'threshold', 'american', 'decimal',
              'checkedAt', 'updatedAt', 'priceStale', 'offerUnavailable', 'recommendation', 'pregame')
    newest = {}
    for board in jobs:
        metric = board.get('metric')
        if board.get('book') != book or board.get('game', {}).get('id') != gid or metric not in ('PTS', 'REB', 'AST', 'FG3M'):continue
        if metric not in newest or observation_time(board, now) >= observation_time(newest[metric], now):newest[metric] = board
    result = []
    for board in newest.values():
        for row in board.get('rows', []):
            if str(row.get('playerId')) not in ids:continue
            entry = {k: copy.deepcopy(row.get(k)) for k in fields}
            if board.get('status') == 'error' or board.get('refreshError'):entry['priceStale'] = True
            result.append(entry)
    return result


def attach_player_explorer(base, root, players):
    def markets(gid, book, ids):
        from points_feed import JOBS, JOBS_LOCK
        with JOBS_LOCK:
            return cached_market_rows(JOBS.values(), gid, book, ids, datetime.now(timezone.utc))
    service = PlayerExplorer(root, players, markets, getattr(getattr(base, 'pregame', None), 'annotate', None))
    class PlayerExplorerHandler(base):
        def do_GET(self):
            u = urlsplit(self.path)
            if u.path != '/api/player-explorer':return super().do_GET()
            if not allowed_request(self.headers.get('Host', '')):return self.send_json({'error': 'Open player research from the private app'}, 403)
            try:
                q = parse_qs(u.query); ids = q.get('players', [''])[0].split(',')
                return self.send_json(service.get(ids, q.get('game', [''])[0], q.get('book', ['fanduel'])[0]))
            except (ValueError, KeyError, TypeError):return self.send_json({'error': 'Choose verified NBA players, a valid matchup and sportsbook.'}, 422)
            except OSError:return self.send_json({'error': 'Saved player inputs are unavailable. Original data is preserved.'}, 503)
    return PlayerExplorerHandler
