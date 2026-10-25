"""Synthetic three-game UI replay. No production or upstream calls."""
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from http.server import ThreadingHTTPServer
import importlib.util,copy
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('advisor_fixture',ROOT/'reports/betslip-advisor/fixture_server.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
NOW=m.service.clock();pairs=[('MIA','CHA'),('BKN','CLE'),('MIL','PHI')]
games=[]
for i,(away,home) in enumerate(pairs):
 g=copy.deepcopy(m.base.GAMES[0]);g.update(id=f'00226000{7+i:02d}',away={**g['away'],'abbreviation':away,'name':away},home={**g['home'],'abbreviation':home,'name':home});games.append(g)
def board(g,metric,book,season,kind):
 rows=[]
 for i in range(2):
  pid=str(9000+int(g['id'][-2:])*10+i);sample={'hits':17,'n':20,'pct':85};r={'id':('bet365:' if book=='bet365' else '')+f'{g["id"]}:{pid}:{metric}:10','gameId':g['id'],'playerId':pid,'name':g['away']['abbreviation']+' Test Player '+str(i+1),'team':g['away']['abbreviation'],'gameLabel':g['away']['abbreviation']+' @ '+g['home']['abbreviation'],'book':book,'metric':metric,'threshold':10,'american':-200,'decimal':1.5,'breakEven':100/1.5,'startsAt':g['startsAt'],'gameStatus':1,'checkedAt':NOW.isoformat(),'updatedAt':NOW.isoformat(),'historyStatus':'ready','season':sample,'venue':sample,'opponent':sample,'recommendation':{'version':'season-blend-v1','status':'ready','eligible':True,'estimatedHit':85,'lower':75,'upper':94,'edge':18.333,'estimatedROI':27.5,'priorSeason':'2025-26','currentSeason':'2026-27','seasonType':kind,'current':sample,'prior':sample,'recent':sample,'priorGames':20,'effectiveGames':40,'currentWeight':50,'priorWeight':50,'evidence':'Moderate','tier':'Review','flags':[]}}
  rows.append(r)
 return {'game':g,'book':book,'metric':metric,'season':season,'seasonType':kind,'date':'2026-10-23','status':'ready','pricesAt':NOW.isoformat(),'source':'Synthetic UI fixture','totalPlayers':2,'rows':rows}
class Handler(m.Handler):
 def do_GET(self):
  u=urlsplit(self.path);q=parse_qs(u.query);one=lambda k,d='':q.get(k,[d])[0]
  if u.path=='/api/tonight':return self.reply({**m.base.schedule(),'games':games})
  if u.path=='/api/prop-board':
   g=next(g for g in games if g['id']==one('game'));return self.reply(board(g,one('metric','PTS'),one('book','fanduel'),one('season','2026-27'),one('type','Regular Season')))
  if u.path=='/api/game-roster':
   g=next(g for g in games if g['id']==one('game'));return self.reply({'game':g,'season':'2026-27','teams':[{'side':s,'team':g[s],'players':[]} for s in ('away','home')]})
  return super().do_GET()
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
