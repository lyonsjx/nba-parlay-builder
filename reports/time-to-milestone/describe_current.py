"""Reserved 2026-27 outcomes are descriptive only; never imported by training."""
import sys,json,sqlite3,collections,statistics
from pathlib import Path
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(Path(__file__).parent))
from ttm import reconstruct,ticket_time,describe,GRID
from betlog import grade_leg
from bet_accounting import financial_record
BASE=Path('/Users/jameslyons/courtside-offhost-backups/hoxbox/daily-20261025T144425.925674Z')
if not (BASE/'OFFHOST-VERIFIED.json').exists():raise SystemExit('Use a completed verified read-only snapshot.')
with sqlite3.connect((BASE/'bets.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
 assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
 tickets=[{'id':r[0],**json.loads(r[1]),'settlement':json.loads(r[2])} for r in db.execute('SELECT id,payload,settlement FROM bets WHERE archived=0')]
folder=ROOT/'reports/courtside-replay/evidence';finals=json.loads((folder/'final-caches.json').read_text());by_game={};current=[]
for t in tickets:
 for l in t['legs']:
  gid=l['gameId']
  if gid not in by_game:
   e=json.loads((folder/(gid+'.json')).read_text());rows=reconstruct({'gameId':gid,'date':datetime.fromisoformat(l['startsAt'].replace('Z','+00:00')).astimezone(ZoneInfo('America/Toronto')).date().isoformat(),'season':'2026-27','phase':'reserved-descriptive-only'},e);by_game[gid]=rows;current.extend(rows)
results=[];example=[]
for t in tickets:
 rows=by_game[t['legs'][0]['gameId']];selected=[]
 for l in t['legs']:
  r=next((dict(r) for r in rows if r['playerId']==str(l['playerId']) and r['metric']==l['metric'] and r['threshold']==l['threshold']),None)
  if r:
   g=grade_leg(l,finals[l['gameId']],datetime.now(timezone.utc).isoformat())
   if g.get('actual')!=r['finalStatistic']:
    r.update(dataQuality='official-reconciliation-review',exactTiming=False,timingEligible=False,actualElapsedGameMinutes=None,completionIntervalMinutes=None)
   if g['status'] in ['won','lost']:r['finalHit']=int(g['status']=='won')
   else:r.update(finalHit=None,exactTiming=False,timingEligible=False)
   selected.append(r)
  if l['name']=='Tre Jones' and l['metric']=='PTS' and l['threshold']==10 and l['gameId']=='0022600099' and r:example.append(r)
 results.append({'ticketId':t['id'],'label':t['legs'][0]['gameLabel'],'book':financial_record(t)['book'],'recordedSettlementStatus':t['settlement']['status'],'bookmakerCashConfirmed':financial_record(t)['confirmed'],'legs':len(t['legs']),'scope':'actual recorded wager; timing is an NBA statistical analysis, not bookmaker settlement','timing':ticket_time(t['legs'],selected)})
groups=collections.defaultdict(list)
for r in current:
 groups[(r['playerId'],r['name'],r['metric'],r['threshold'])].append(r)
profiles=[]
for (pid,name,metric,target),rs in groups.items():
 if not any(r['exactTiming'] for r in rs):continue
 d=describe(rs);margins=d.pop('margins');d['medianMargin']=statistics.median(margins) if margins else None;profiles.append({'playerId':pid,'name':name,'metric':metric,'threshold':target,**d})
result={'version':'ttm-current-descriptive-v1','prospectivePredictionsReconstructed':False,'trainingUseProhibited':True,'snapshot':BASE.name,'tickets':results,'profiles':profiles,'treJones10Example':example,'quality':dict(collections.Counter(r['dataQuality'] for r in current)),'note':'These are reconstructed outcomes from current NBA source revisions, not archived pregame TTM forecasts. No prices, estimates or settlements are changed.'}
(ROOT/'reports/time-to-milestone/current-descriptive.json').write_text(json.dumps(result,indent=2,allow_nan=False));print(json.dumps({'tickets':len(results),'timingStatuses':dict(collections.Counter(t['timing']['status'] for t in results)),'TreJonesExample':[{'clock':r['firstCompletionClock'],'period':r['firstCompletionPeriod'],'elapsed':r['actualElapsedGameMinutes'],'margin':r['thresholdMargin']} for r in example]}))
