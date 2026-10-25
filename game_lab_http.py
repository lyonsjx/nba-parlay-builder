"""Read-only bounded cache adapter for the experimental browser Game Lab."""
from urllib.parse import urlsplit,parse_qs
from access_policy import allowed_request
from game_lab_data import GameLabInputs

def attach_game_lab(base,root):
    inputs=GameLabInputs(root)
    class GameLabHandler(base):
        def do_GET(self):
            url=urlsplit(self.path)
            if url.path!='/api/game-lab':return super().do_GET()
            if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open Game Lab from the private app'},403)
            try:
                q=parse_qs(url.query);gid=q.get('game',[''])[0];ids=q.get('players',[''])[0];ids=ids.split(',') if ids else []
                return self.send_json(inputs.get(gid,tuple(sorted(set(ids)))))
            except (ValueError,KeyError,OSError,TypeError):return self.send_json({'error':'Saved Game Lab inputs are missing, unsupported or inconsistent. Open the selected game in Builder while normal collection warms the cache; no player data or wager was invented.'},422)
    return GameLabHandler
