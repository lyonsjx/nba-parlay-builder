"""Pinned pregame API replay; temporary/synthetic QA only, no upstream calls."""
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
from datetime import datetime,timezone
import importlib.util,copy,json,sys
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
spec=importlib.util.spec_from_file_location('base_fixture',ROOT/'reports/selected-game-suggestions/fixture_server.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
from market_coverage import board_coverage,source_coverage
from player_identity import match_players
import fanline_feed as fd,moviodds_feed as mv
from points import canonical_name
E=ROOT/'reports/market-coverage-audit/evidence';NOW=datetime(2026,10,24,21,27,tzinfo=timezone.utc);GAMES=json.loads((E/'manifest.json').read_text())['games'];phase='after';boards={}
f=json.loads((E/'api-before/raw-fanlinewire.json').read_text());v=json.loads((E/'api-before/raw-moviodds.json').read_text())
for g in GAMES:
 teams=[{'side':side,'team':g[side],**json.loads((E/'rosters'/f'roster_{g[side]["id"]}_2026-27.json').read_text())} for side in ('away','home')]
 for book in ('fanduel','bet365'):
  for metric in ('PTS','REB','AST','FG3M'):
   old=json.loads((E/'api-before'/f'{g["id"]}_{book}_{metric}.json').read_text());b=copy.deepcopy(old)
   raw=fd.normalize(f['data']['markets'],g,metric,f['fetchedAt'])[0] if book=='fanduel' else mv.normalize_milestones(mv.matching_fixture(v,g),metric,v['server_time'])
   resolved=match_players(raw,teams);bykey={(r['playerId'],r['threshold']):r for r in resolved};b['rows']=[{**r,**{k:x[k] for k in ('sportsbookName','identityVersion','identityStatus','identityMethod','identityReason') if k in x}} for r in b['rows'] for x in [bykey.get((r.get('playerId'),r['threshold']),{})]]
   source=fd.coverage_for(f['data']['markets'],g,metric,f['fetchedAt'],raw,f['data']) if book=='fanduel' else mv.coverage_for({**mv.matching_fixture(v,g),'nbaGameId':g['id']},metric,v['server_time'],raw,v)
   b['coverage']=board_coverage(source,b['rows'],g,NOW);boards[(g['id'],book,metric)]=(old,b)

def large(g,book,metric):
 b=copy.deepcopy(boards[(g['id'],book,metric)][1]);template=b['rows'][0];rs=[]
 for i in range(27):
  r=copy.deepcopy(template);r.update(id=f'{g["id"]}:{7000+i}:{metric}:10',name=f'Bench Player {i:02}',sportsbookName=f'Bench Player {i:02}',playerId=str(7000+i),team=g['home' if i%2 else 'away']['abbreviation'],checkedAt=NOW.isoformat(),american=-200,decimal=1.5,threshold=10 if metric=='PTS' else 3 if book=='bet365' and metric in ('REB','AST') else 2 if metric in ('REB','AST') else 1,offerUnavailable=False,priceStale=False)
  r['recommendation'].update(eligible=False,estimatedHit=20 if i%2 else 95,edge=-20);r['id']=f'{book}:{g["id"]}:{r["playerId"]}:{metric}:{r["threshold"]}'
  if i==26:r.update(name='Unverified bench offer',sportsbookName='Unverified bench offer',playerId=None,historyStatus='unmatched',identityStatus='unverified');r['recommendation'].update(status='unmatched',estimatedHit=None,eligible=False)
  rs.append(r)
 raw=[{'name':r['sportsbookName'],'threshold':r['threshold'],'validPrice':True,'validIdentity':True} for r in rs];source=source_coverage('synthetic',book,g,metric,'fixture',raw,rs,NOW.isoformat(),{'has_more':phase=='partial'});b.update(rows=rs,coverage=board_coverage(source,rs,g,NOW),status='ready');return b
class Handler(m.Handler):
 def do_GET(self):
  u=urlsplit(self.path);q=parse_qs(u.query);one=lambda k,d='':q.get(k,[d])[0]
  if u.path in ('/points.js','/mobile-markets.js') and phase=='before':
   raw=(ROOT/'reports/market-coverage-audit/before/web'/u.path.lstrip('/')).read_bytes();self.send_response(200);self.send_header('Content-Type','application/javascript');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
  if u.path=='/api/slate-boost':return self.reply({'promotions':[],'evaluations':[],'health':{'status':'idle'}})
  if u.path=='/api/tonight':return self.reply({'date':'2026-10-24','season':'2026-27','timezone':'America/Toronto','games':GAMES,'fetchedAt':NOW.isoformat(),'cachedAt':NOW.timestamp()})
  if u.path=='/api/game-roster':
   g=next(g for g in GAMES if g['id']==one('game'));return self.reply({'game':g,'season':'2026-27','teams':[{'side':s,'team':g[s],**json.loads((E/'rosters'/f'roster_{g[s]["id"]}_2026-27.json').read_text())} for s in ('away','home')]})
  if u.path=='/api/prop-board':
   g=next(g for g in GAMES if g['id']==one('game'));book=one('book','fanduel');metric=one('metric','PTS');b=large(g,book,metric) if phase in ('large','partial') else copy.deepcopy(boards[(g['id'],book,metric)][0 if phase=='before' else 1]);b['season']=one('season','2025-26');return self.reply(b)
  if u.path=='/api/market-coverage':
   g=next(g for g in GAMES if g['id']==one('game'));book=one('book','fanduel');return self.reply({'version':'market-coverage-v1','gameId':g['id'],'book':book,'categories':{metric:(large(g,book,metric) if phase in ('large','partial') else boards[(g['id'],book,metric)][1])['coverage']|{'loadStatus':'ready'} for metric in ('PTS','REB','AST','FG3M')}})
  return super().do_GET()
 def do_POST(self):
  global phase
  if urlsplit(self.path).path=='/fixture/phase':phase=json.loads(self.rfile.read(int(self.headers['Content-Length'])))['phase'];return self.reply({'phase':phase})
  return self.reply({'error':'Read-only market replay'},403)
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8767),Handler).serve_forever()
