"""Read-only audit. Fresh NBA raw counts graded independently of application functions."""
from pathlib import Path
from collections import Counter,defaultdict
import sys,sqlite3,json,math,hashlib,csv
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from recommendations import posterior_parameters,beta_quantile
OUT=Path(__file__).resolve().parent

def write(name,data):
 (OUT/name).write_text(json.dumps(data,indent=2,sort_keys=True,allow_nan=False)+'\n')
def ro():
 db=sqlite3.connect('file:'+str(OUT/'shadow-snapshot.sqlite3')+'?mode=ro',uri=True);db.row_factory=sqlite3.Row;return db
fields={'PTS':['points'],'REB':['reboundsTotal'],'AST':['assists'],'FG3M':['threePointersMade']}
db=ro();records=[]
for row in db.execute('SELECT * FROM forecasts ORDER BY predicted_at,id'):
 f=json.loads(row['payload']);f.update(id=row['id'],primary=bool(row['is_primary']),state=row['state'],settlement=json.loads(row['settlement']));records.append(f)
settled=[r for r in records if r['eligible'] and r['state'] in ('won','lost')];primary=[r for r in settled if r['primary']]
games={};freshChecks=[]
for row in db.execute('SELECT game_id,payload FROM final_games'):
 gid=row['game_id'];stored=json.loads(row['payload']);summary=json.loads((OUT/(gid+'-summary-fresh.json')).read_text());fresh=json.loads((OUT/(gid+'-traditional-fresh.json')).read_text());game=summary['raw']['boxScoreSummary'];box=fresh['raw']['boxScoreTraditional'];assert str(game['gameId'])==str(box['gameId'])==gid and game['gameStatus']==3
 players={str(p['personId']):{**p,'team':box[side]['teamTricode']} for side in ['homeTeam','awayTeam'] for p in box[side]['players']}
 games[gid]=players;diffs=[]
 for pid,p in stored['players'].items():
  q=players.get(pid)
  if not q:diffs.append({'playerId':pid,'field':'player missing in fresh box'});continue
  for metric,keys in fields.items():
   for k in keys:
    if p['statistics'].get(k)!=q['statistics'].get(k):diffs.append({'playerId':pid,'field':k,'cached':p['statistics'].get(k),'fresh':q['statistics'].get(k)})
 freshChecks.append({'gameId':gid,'teams':[box[s]['teamTricode'] for s in ['awayTeam','homeTeam']],'status':game['gameStatus'],'date':game.get('gameTimeUTC'),'retrievedAt':fresh['retrievedAt'],'players':len(players),'cachedStatDifferences':diffs,'sources':[str(OUT/(gid+'-summary-fresh.json')),str(OUT/(gid+'-traditional-fresh.json'))]})

def contract(l,book=False):return ((l['book'],) if book else ())+tuple(l[k] for k in ['gameId','playerId','metric','threshold'])
def actual(l):
 p=games[l['gameId']].get(l['playerId']);assert p,'Missing player'
 assert not any(x in str(p.get('comment','')).upper() for x in ['DNP','DND','NWT','INACTIVE'])
 mins=p['statistics']['minutes'];assert ':' in mins and sum(float(x) for x in mins.split(':'))>0
 vals=[p['statistics'][k] for k in fields[l['metric']]];assert all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) and x>=0 and x==int(x) for x in vals)
 return sum(vals),p
mismatches=[];replay=[];legRows=[];unique={};primaryUnique={};misses=Counter();primaryMisses=Counter();tickets=[];leakage=[]
for r in settled:
 saved={l['id']:l for l in r['settlement']['legs']};results=[];meanProduct=1
 for l in r['legs']:
  value,p=actual(l);hit=value>=l['threshold'];results.append(hit);s=saved[l['id']]
  if value!=s.get('actual') or ('won' if hit else 'lost')!=s['status']:mismatches.append({'forecastId':r['id'],'legId':l['id'],'fresh':value,'saved':s})
  rec=l['recommendation'];cur,prior=rec['current'],rec['prior'];a,b,strength=posterior_parameters(cur['hits'],cur['n'],prior['hits'],prior['n'],rec['roleChanged']);estimate=100*a/(a+b);lo=100*beta_quantile(.05,a,b);hi=100*beta_quantile(.95,a,b)
  diff=max(abs(estimate-rec['estimatedHit']),abs(lo-rec['lower']),abs(hi-rec['upper']));meanProduct*=rec['estimatedHit']/100
  replay.append(diff)
  feature=r['featureReferences'].get(l['key'],{})
  for g in feature.get('earlier',[]):
   if g['date']>=r['slate'] or g['id']==l['gameId']:leakage.append({'forecastId':r['id'],'legId':l['id'],'game':g})
  mins=p['statistics']['minutes'];mm,ss=map(float,mins.split(':'))
  v={'forecastId':r['id'],'primary':r['primary'],'book':r['book'],'origin':r.get('collection',{}).get('origin','manual'),'gameId':l['gameId'],'gameLabel':l['gameLabel'],'playerId':l['playerId'],'name':l['name'],'metric':l['metric'],'threshold':l['threshold'],'estimatedHit':rec['estimatedHit'],'lower':rec['lower'],'actual':value,'hit':hit,'priorN':prior['n'],'currentN':cur['n'],'effectiveGames':rec['effectiveGames'],'roleChanged':rec['roleChanged'],'priorMinutes':rec['priorMinutes'],'currentMinutes':rec['currentMinutes'],'actualMinutes':mm+ss/60,'american':l['american'],'team':l['team'],'boxTeam':p['team'],'evidence':rec['evidence'],'predictedAt':r['predictedAt']}
  if v['team']!=v['boxTeam']:mismatches.append({'forecastId':r['id'],'legId':l['id'],'team':v['team'],'boxTeam':v['boxTeam']})
  legRows.append(v);unique.setdefault(contract(l),v)
  if r['primary']:primaryUnique.setdefault(contract(l),v)
  if not hit:
   misses[contract(l)]+=1
   if r['primary']:primaryMisses[contract(l)]+=1
 expected='won' if all(results) else 'lost'
 if r['state']!=expected or r['settlement']['outcome']!=int(all(results)):mismatches.append({'forecastId':r['id'],'expected':expected,'saved':r['state']})
 assert abs(meanProduct-r['independence']['probability'])<1e-12
 tickets.append({'forecastId':r['id'],'primary':r['primary'],'book':r['book'],'origin':r.get('collection',{}).get('origin','manual'),'n':len(results),'misses':results.count(False),'gameIds':sorted({l['gameId'] for l in r['legs']}),'estimatedHit':meanProduct,'state':r['state'],'groups':[]})

def stats(rows):
 return {'n':len(rows),'hits':sum(r['hit'] for r in rows),'observedHit':sum(r['hit'] for r in rows)/len(rows) if rows else None,'meanEstimatedHit':sum(r['estimatedHit'] for r in rows)/100/len(rows) if rows else None,'meanLower':sum(r['lower'] for r in rows)/100/len(rows) if rows else None,'brier':sum((r['estimatedHit']/100-int(r['hit']))**2 for r in rows)/len(rows) if rows else None}
legs=list(primaryUnique.values());per_book={}
for r in legRows:
 if r['primary']:per_book.setdefault((r['book'],r['gameId'],r['playerId'],r['metric'],r['threshold']),r)
breakdowns={}
for field in ['metric','book','gameLabel','roleChanged','currentN','effectiveGames']:
 groups=defaultdict(list)
 for row in (per_book.values() if field=='book' else legs):groups[str(row[field])].append(row)
 breakdowns[field]={k:stats(v) for k,v in groups.items()}
bins=[]
for lo,hi in [(0,60),(60,70),(70,80),(80,90),(90,100.0001)]:
 rows=[r for r in legs if lo<=r['estimatedHit']<hi];bins.append({'from':lo,'to':min(100,hi),**stats(rows)})
dominant=[]
for key,n in primaryMisses.most_common():
 row=primaryUnique[key];dominant.append({**row,'primaryTicketsAffected':n,'allSnapshotsAffected':misses[key]})
member={r['id']:{contract(l) for l in r['legs'] if not actual(l)[0]>=l['threshold']} for r in primary}
covered=set();greedy=[]
for d in dominant:
 key=tuple(d[k] for k in ['gameId','playerId','metric','threshold']);new={tid for tid,keys in member.items() if key in keys}-covered
 covered.update(new);greedy.append({'name':d['name'],'metric':d['metric'],'threshold':d['threshold'],'newTickets':len(new),'coveredTickets':len(covered)})
summary={'snapshotSha256':hashlib.sha256((OUT/'shadow-snapshot.sqlite3').read_bytes()).hexdigest(),'totalSnapshots':len(records),'settledSnapshots':len(settled),'settledPrimaryTickets':len(primary),'settledDates':sorted({r['slate'] for r in settled}),'settledGames':sorted(games),'uniqueSettledContracts':len(unique),'uniquePrimaryContracts':len(primaryUnique),'uniquePrimaryPlayerGames':len({(r['gameId'],r['playerId']) for r in legs}),'ticketStates':dict(Counter(r['state'] for r in settled)),'primaryByBook':dict(Counter(r['book'] for r in primary)),'primaryByOrigin':dict(Counter(r.get('collection',{}).get('origin','manual') for r in primary)),'freshBoxChecks':freshChecks,'gradingMismatches':mismatches,'probabilityArithmetic':{'checks':len(replay),'maxAbsoluteDifferencePercentagePoints':max(replay)},'historyDateLeakage':leakage,'uniquePrimaryLegMetrics':stats(legs),'calibrationBins':bins,'breakdowns':breakdowns,'primaryTicketMissCounts':dict(Counter(t['misses'] for t in tickets if t['primary'])),'primaryMeanIndependentEstimate':sum(r['independence']['probability'] for r in primary)/len(primary),'dominantMisses':dominant,'cumulativeFailureCoverage':greedy,'notes':['Leg statistics deduplicate across books and snapshots using earliest captured game/player/stat/threshold. Different milestones and players in one game remain correlated.','Only one settled slate and two games; no confidence intervals, significance tests, model promotion, or profitability conclusions.','Primary captures retain pre-existing original model and sampler versions; they do not evaluate the newer interactive evidence optimizer.']}
write('summary.json',summary);write('unique-primary-legs.json',legs);write('ticket-audit.json',tickets)
with (OUT/'legs.csv').open('w',newline='') as f:
 w=csv.DictWriter(f,fieldnames=list(legRows[0]));w.writeheader();w.writerows(legRows)
print(json.dumps({k:summary[k] for k in ['settledSnapshots','settledPrimaryTickets','settledDates','uniquePrimaryContracts','uniquePrimaryPlayerGames','gradingMismatches','probabilityArithmetic','uniquePrimaryLegMetrics','primaryTicketMissCounts','primaryMeanIndependentEstimate','breakdowns']},indent=2));print(json.dumps({'dominant':[{k:r[k] for k in ['name','metric','threshold','actual','estimatedHit','primaryTicketsAffected','effectiveGames','priorMinutes','actualMinutes']} for r in dominant[:12]],'coverage':greedy[:12]},indent=2))
