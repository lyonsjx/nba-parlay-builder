"""Bounded, outcome-blind Black-Box historical timing collection. Never deploy."""
import sys,json,gzip,hashlib,time,argparse,platform
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from courtside_replay import nba_evidence,digest,event_frames,stamp
SEED=20261025
PHASES=[('training','2024-25','2024-10-22','2024-12-31',50),('selection','2024-25','2025-01-01','2025-02-14',20),('evaluation','2024-25','2025-02-15','2025-04-13',30),('secondary','2025-26','2025-10-21','2026-04-12',20)]

def plan():
 result=[];sources={}
 for phase,season,start,end,n in PHASES:
  path=ROOT/f'data/backtests/nba_{season}_Regular_Season.json.gz';raw=json.load(gzip.open(path,'rt'));sources[str(path.relative_to(ROOT))]=hashlib.sha256(path.read_bytes()).hexdigest();dates={}
  for r in raw['rows']:
   if start<=r['GAME_DATE']<=end:dates.setdefault(r['GAME_DATE'],set()).add(r['GAME_ID'])
  days=sorted(dates);n=min(n,len(days));chosen=[days[round(i*(len(days)-1)/max(1,n-1))] for i in range(n)]
  for day in chosen:
   gid=min(dates[day],key=lambda g:digest([SEED,g]));result.append(dict(gameId=gid,date=day,season=season,phase=phase))
 return {'version':'ttm-pilot-v1','seed':SEED,'phases':PHASES,'games':result,'inputHashes':sources,'selection':'One game per evenly spaced date; seeded hash tie-break. No scores, outcomes or model errors used.','prospectiveExcludedFrom':'2026-07-01','retrospectiveWarning':'All historical seasons have been inspected previously; this is not an untouched holdout.'}

if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--out',type=Path,required=True);a.add_argument('--limit',type=int,default=120);args=a.parse_args()
 if platform.system()!='Darwin':raise SystemExit('Run historical collection on Black-Box, never hoxbox.')
 if not 1<=args.limit<=120:raise SystemExit('Bounded to 120 historical games per run.')
 args.out.mkdir(parents=True,exist_ok=True);p=plan();path=args.out/'plan.json'
 if path.exists() and json.loads(path.read_text())!=p:raise SystemExit('Existing versioned plan differs; use a new output directory.')
 path.write_text(json.dumps(p,indent=2));results=[];began=time.monotonic()
 for i,g in enumerate(p['games'][:args.limit]):
  dest=args.out/(g['gameId']+'.json')
  if dest.exists():e=json.loads(dest.read_text())
  else:
   try:e=nba_evidence(g['gameId']);e['fetchedAt']=stamp(time.time());e['hash']=digest(e)
   except Exception as error:e={'error':type(error).__name__,'fetchedAt':stamp(time.time())}
   dest.write_text(json.dumps(e,allow_nan=False));time.sleep(.6)
  try:
   frames,players,teams,bad=event_frames(e['pbp'],e['box'],g['gameId']);summary={'mode':'play-by-play','periods':frames[-1]['period'],'players':len(players),'unreconciledPlayerMetrics':len(bad)}
  except Exception as error:summary={'mode':'period-only' if e.get('quarters') else 'unavailable','error':str(error)}
  results.append({**g,**summary,'rawSha256':hashlib.sha256(dest.read_bytes()).hexdigest()})
  if i%10==0 or i==len(p['games'][:args.limit])-1:print(json.dumps({'completed':i+1,'total':min(args.limit,len(p['games'])),'elapsedSeconds':round(time.monotonic()-began),'latest':summary['mode']}),flush=True)
  (args.out/'coverage.json').write_text(json.dumps(results,indent=2))
