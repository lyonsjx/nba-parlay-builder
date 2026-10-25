"""Black-Box only: reuse the audited complete-box-score context reconstruction."""
from pathlib import Path
import sys,gzip,json,hashlib,time
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from contextual_data import team_games,TEAM_KEYS
start=time.perf_counter();rows=[];hashes={};audits={}
for season in ('2024-25','2025-26'):
 p=ROOT/'data/backtests'/f'nba_{season}_Regular_Season.json.gz';hashes[str(p.relative_to(ROOT))]=hashlib.sha256(p.read_bytes()).hexdigest()
 with gzip.open(p,'rt') as f:data=json.load(f)
 games,audit=team_games(data);audits[season]=audit
 rows.extend({**{k:g[k] for k in ('id','date','team')},'season':season,'values':[round(v,5) for v in g['values']]} for g in games)
v={'version':'player-explorer-team-context-v1','fields':list(TEAM_KEYS),'games':rows,'sourceHashes':hashes,'definition':'Complete paired NBA player box-score aggregates from existing contextual research. Pace is a box-score possession proxy per 48 minutes; defensive efficiency is opponent points per 100 proxy possessions. Allowed categories are opponent player totals per 48 minutes and omit credited team rebounds. Descriptive historical context, not official possessions or a live probability adjustment.'}
p=ROOT/'web/player-explorer-context-v1.json';p.write_text(json.dumps(v,separators=(',',':'))+'\n');(Path(__file__).parent/'context-build.json').write_text(json.dumps({'sourceHashes':hashes,'audits':audits,'rows':len(rows),'bytes':p.stat().st_size,'elapsedSeconds':time.perf_counter()-start,'machine':'Black-Box','training':False},indent=2)+'\n');print(p.stat().st_size,len(rows))
