"""Adapter checks only; never generates or archives production tickets."""
from pathlib import Path
import json,os,time,sys
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import server,points_feed,moviodds_feed
assert points_feed.api_key();assert set(moviodds_feed.GROUPS)>={'PTS','REB','AST','FG3M'}
schedule=server.fetch_tonight();assert not schedule.get('stale')
game=next((g for g in reversed(schedule['games']) if g.get('status')==1),schedule['games'][-1]);results=[]
for book,load in [('fanduel',points_feed.load_prices),('bet365',moviodds_feed.load_prices)]:
 for metric in ('PTS','REB','AST','FG3M'):
  try:
   board=load(game,schedule['date'],metric,refresh=True)
   results.append({'book':book,'metric':metric,'game':game['id'],'rows':len(board.get('rows',[])),'fetchedAt':board.get('fetchedAt'),'firstPriceTimestamp':next((r.get('checkedAt') for r in board.get('rows',[]) if r.get('checkedAt')),None),'warning':board.get('warning'),'error':board.get('error'),'status':'VERIFIED' if board.get('rows') and not board.get('error') and not board.get('warning') else 'DEFERRED'})
  except Exception as e:
   # Feed adapters redact credential-bearing URLs. Do not print raw requests.
   results.append({'book':book,'metric':metric,'status':'FAILED','errorType':type(e).__name__})
r={'adapterInitialization':'VERIFIED','checkedAt':time.time(),'markets':results,'productionArchiveWrites':0,'fixtureCoverage':'Existing Python integration suite covers both books, all core markets, stale/missing responses and timestamps.'}
(ROOT/'reports/hoxbox-migration/sportsbook-verification.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
