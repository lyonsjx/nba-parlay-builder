"""Temporary journals, recorded markets and synthetic history; no live APIs."""
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit
from datetime import timedelta
import importlib.util,tempfile,json,copy
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('fund_fixture',ROOT/'reports/free-bet-moonshot/fixture_server.py');base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
from duplicate_bets import GuardedJournalStore,DuplicateBet
from exact_shadow import ExactShadow
from recommendations import assess_leg,model_context
folder=tempfile.TemporaryDirectory(prefix='courtside-minutes-qa-');base.store=GuardedJournalStore(Path(folder.name)/'journal.sqlite3')
teams={r['playerId']:r['team'] for b in base.base.old.BOARDS.values() for r in b['rows']}
def history(pid,season,kind):
 games=[] if season=='2026-27' else [{'id':f'002250{i:04d}','date':f'2026-04-{20-i:02d}','team':teams.get(pid,'DEN'),'MIN':32,'PTS':25 if i%5 else 10,'REB':10 if i%5 else 3,'AST':8 if i%5 else 1,'FG3M':4 if i%5 else 0} for i in range(20)]
 return {'season':season,'seasonType':kind,'fetchedAt':base.base.NOW.isoformat(),'games':games}
def final(gid,refresh=False):
 return {'id':gid,'status':3,'source':'Synthetic test only','fetchedAt':base.base.NOW.isoformat(),'players':{pid:{'played':True,'statistics':{'points':25,'reboundsTotal':10,'assists':8,'threePointersMade':4}} for pid in teams}}
exact=ExactShadow(Path(folder.name)/'exact.sqlite3',history,final,clock=lambda:base.base.NOW)
scan=base.base.service.scanner
def scanner(*args):
 board,detail=scan(*args)
 for r in board['rows']:r['recommendation']=assess_leg(r,model_context(base.base.DAY,board['game']),history(r['playerId'],'2026-27','Regular Season'),history(r['playerId'],'2025-26','Regular Season'),now=base.base.NOW)
 return board,detail
base.base.service.scanner=scanner;base.base.service.on_ready=exact.capture
class Handler(base.Handler):
 def do_GET(self):
  if urlsplit(self.path).path=='/api/shadow/report':return self.reply({**base.base.old.DATA['shadow'],'exactOptimizer':exact.report()})
  return super().do_GET()
 def do_POST(self):
  path=urlsplit(self.path).path
  if path in ('/api/bets','/fixture/reset','/fixture/grade'):
   data=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))) or '{}')
   if path=='/fixture/reset':
    with base.store.connect() as db:db.execute('DELETE FROM bets');db.execute('DELETE FROM bet_events')
    with exact.store.connect() as db:
     for table in ['forecasts','pilot_commits','settlement_events','final_games']:db.execute('DELETE FROM '+table)
    base.base.service.cache.clear();return self.reply({'ok':True})
   if path=='/fixture/grade':exact.settler.run_once(base.base.NOW+timedelta(days=1));return self.reply(exact.report())
   try:return self.reply({'bet':base.store.create(data)},201)
   except DuplicateBet as e:return self.reply({'code':'DUPLICATE_BET','error':str(e),'duplicates':e.bets},409)
   except ValueError as e:return self.reply({'error':str(e)},400)
  return super().do_POST()
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
