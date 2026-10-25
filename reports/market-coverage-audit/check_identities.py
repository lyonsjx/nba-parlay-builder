"""Read existing raw boards and official cached rosters only."""
from pathlib import Path
import sys,json
r=Path('/home/lyonsjx/apps/courtside');sys.path.insert(0,str(r))
from points import match_players
import fanline_feed as fd,moviodds_feed as mv
out=Path('/tmp/coverage-identity-check');out.mkdir(exist_ok=True);s=json.loads((r/'.cache/nba/schedule_2026-10-24.json').read_text());f=json.loads((r/'.cache/fanlinewire/board.json').read_text());v=json.loads((r/'.cache/bet365/board_v1.json').read_text());result=[]
for g in s['games']:
 ts=[]
 for side in ('away','home'):
  p=r/'.cache/nba'/f'roster_{g[side]["id"]}_2026-27.json'
  if p.exists():ts.append({'side':side,'team':g[side],**json.loads(p.read_text())})
 for book in ('fanduel','bet365'):
  unresolved=[]
  for metric in ('PTS','REB','AST','FG3M'):
   try:rs=fd.normalize(f['data']['markets'],g,metric,f['fetchedAt'])[0] if book=='fanduel' else mv.normalize_milestones(mv.matching_fixture(v,g),metric,v['server_time'])
   except RuntimeError:continue
   unresolved +=[{k:x.get(k) for k in ('name','feedTeam','metric','threshold','sourceSelectionId')} for x in match_players(rs,ts) if not x.get('playerId')]
  result.append({'gameId':g['id'],'book':book,'unmatchedNames':sorted({x['name'] for x in unresolved}),'unmatchedContracts':unresolved})
(out/'all-slate-identities.json').write_text(json.dumps(result))
for season in ('2025-26','2026-27'):
 p=r/'.cache/nba'/f'1642259_{season}_Regular_Season.json'
 if p.exists():(out/p.name).write_bytes(p.read_bytes())
print(json.dumps([x for x in result if x['unmatchedNames']]))
