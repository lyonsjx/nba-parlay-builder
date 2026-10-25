"""Private historical replay endpoints. No wager mutations or settlement calls."""
from urllib.parse import urlsplit, parse_qs
import sqlite3
from access_policy import allowed_request
from courtside_replay import GameReplay


def attach_replay(base, root, bets):
    replay = GameReplay(root, bets)
    class ReplayHandler(base):
        def do_GET(self):
            u = urlsplit(self.path)
            if u.path != '/api/game-replay':
                return super().do_GET()
            if not allowed_request(self.headers.get('Host', '')):
                return self.send_json({'error': 'Open Replay from private Courtside'}, 403)
            try:
                q = parse_qs(u.query)
                ticket = q.get('ticket', [''])[0]
                if len(ticket) > 100:
                    raise ValueError('Invalid recorded ticket.')
                return self.send_json(replay.report(ticket) if ticket else replay.directory())
            except ValueError as error:
                return self.send_json({'error': str(error)}, 422)
            except (OSError, sqlite3.Error, TypeError, KeyError):
                return self.send_json({'error': 'Saved replay evidence is unavailable. Original wagers are unchanged.'}, 503)
    ReplayHandler.game_replay = replay
    return ReplayHandler
