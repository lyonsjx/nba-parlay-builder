"""Black-Box only: compact verified outcomes; no trained models are shipped."""
import gzip,json,collections
from pathlib import Path
root=Path(__file__).resolve().parents[2];games={}
with gzip.open(root/'reports/time-to-milestone/run-v3/data/outcomes.jsonl.gz','rt') as f:
 for line in f:
  r=json.loads(line)
  if not r['exactTiming']:continue
  g=games.setdefault(r['gameId'],{'id':r['gameId'],'date':r['date'],'players':{}})
  p=g['players'].setdefault(r['playerId'],{'id':r['playerId'],'name':r['name'],'team':r['team'],'stats':{}})
  v=p['stats'].setdefault(r['metric'],{'final':r['finalStatistic'],'times':[]});v['times'].append([r['threshold'],r['actualElapsedGameMinutes']])
for g in games.values():g['players']=list(g['players'].values())
p=root/'web/timing-assets/history.json';p.parent.mkdir(exist_ok=True)
p.write_text(json.dumps({'version':'ttm-pilot-outcomes-v1','sample':'120 prespecified games; incomplete seasons; descriptive only','games':list(games.values())},separators=(',',':'),allow_nan=False))
print(p.stat().st_size)
