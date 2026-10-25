"""Private, bounded cache-only research view. No worker or provider requests."""
from urllib.parse import urlsplit, parse_qs
import copy
from access_policy import allowed_request
from player_explorer import PlayerExplorer


def attach_player_explorer(base, root, players):
    def markets(gid, book, ids):
        from points_feed import JOBS, JOBS_LOCK
        fields = ('id', 'book', 'gameId', 'playerId', 'name', 'team', 'metric', 'threshold', 'american', 'decimal',
                  'checkedAt', 'updatedAt', 'priceStale', 'offerUnavailable', 'recommendation', 'pregame')
        with JOBS_LOCK:
            return [{k: copy.deepcopy(r.get(k)) for k in fields} for j in JOBS.values()
                    if j.get('book') == book and j.get('game', {}).get('id') == gid
                    for r in j.get('rows', []) if str(r.get('playerId')) in ids and r.get('metric') in ('PTS', 'REB', 'AST', 'FG3M')]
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
