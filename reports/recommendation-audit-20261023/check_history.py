from pathlib import Path
import sys,json,hashlib
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from shadow_audit import ReadOnlyStore
from recommendations import assess_leg
from betlog import instant
OUT=Path(__file__).resolve().parent;rows=ReadOnlyStore(OUT/'shadow-snapshot.sqlite3').records();results=[];seen=set()
for row in rows:
 if not row['eligible'] or not row['primary'] or row['state'] not in ('won','lost'):continue
 for leg in row['legs']:
  key=(leg['gameId'],leg['playerId'],leg['metric'],leg['threshold'])
  if key in seen:continue
  seen.add(key);rec=leg['recommendation'];data=[];sources=[]
  for season in [rec['currentSeason'],rec['priorSeason']]:
   p=OUT/'history-cache-check'/f"{leg['playerId']}_{season}_Regular_Season.json";d=json.loads(p.read_text());data.append(d);sources.append({'season':season,'fetchedAt':d['fetchedAt'],'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
  context={k:rec[k] for k in ['version','currentSeason','priorSeason','seasonType','asOfDate','basePriorGames']}
  actual=assess_leg(leg,context,*data,now=instant(row['predictedAt']))
  diffs={k:{'saved':rec[k],'reconstructed':actual[k]} for k in ['current','prior','priorGames','effectiveGames','roleChanged','priorMinutes','currentMinutes'] if actual.get(k)!=rec.get(k)}
  for k in ['estimatedHit','lower','upper']:
   if abs(actual[k]-rec[k])>1e-10:diffs[k]={'saved':rec[k],'reconstructed':actual[k]}
  results.append({'gameId':key[0],'playerId':key[1],'name':leg['name'],'metric':key[2],'threshold':key[3],'differences':diffs,'sources':sources})
summary={'checkedContracts':len(results),'mismatches':sum(bool(r['differences']) for r in results),'checks':results,'method':'Rebuild original as-of-date counts, role flags, beta posterior means and intervals from current official NBA history caches; all target-date and later games excluded. Agreement is a consistency check, not proof these were the exact original cache bytes.'}
(OUT/'history-reconstruction.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps({'checkedContracts':summary['checkedContracts'],'mismatches':summary['mismatches'],'differences':[r for r in results if r['differences']]}))
