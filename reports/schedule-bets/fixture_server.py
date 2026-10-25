"""Isolated schedule badges and real journal; no upstream or production writes."""
from pathlib import Path
import importlib.util,json,uuid,re
from urllib.parse import urlsplit
from http.server import ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('journal_fixture',ROOT/'reports/free-bet-moonshot/fixture_server.py');base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
store=base.store

def seed():
 with store.connect() as db:
  db.execute('DELETE FROM bet_events');db.execute('DELETE FROM bets')
 def ticket(book,groups):
  legs=[]
  for game_index,count in groups:
   board=base.base.board(base.base.GAMES[game_index],'PTS',book)
   players=set()
   for row in board['rows']:
    if row['playerId'] in players:continue
    players.add(row['playerId']);legs.append(row)
    if len(players)==count:break
  return store.create({'requestId':str(uuid.uuid4()),'legs':legs,'stake':25,'boostPercent':0,'quotedAmerican':'+775'})
 ticket('fanduel',[(0,3)])
 ticket('fanduel',[(0,1),(1,1)])
 ticket('bet365',[(0,1)])
 archived=ticket('fanduel',[(0,1)]);store.archive(archived['id'],True)
 settled=ticket('fanduel',[(0,1)]);store.settle_manually(settled['id'],{'status':'won','returned':218.75})
seed()
class Handler(base.Handler):
 def do_POST(self):
  path=urlsplit(self.path).path
  match=re.fullmatch('/api/bets/([^/]+)/archive',path)
  if match or path=='/fixture/reset':
   data=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))) or '{}')
   if match:store.archive(match[1],data['archived'])
   else:seed()
   return self.reply({'ok':True})
  return super().do_POST()
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
