"""Research-only completion-time outcomes. No forecast, quote or wager writes."""
import math,re,statistics
from pathlib import Path
from courtside_replay import event_frames,quarter_frames,box_players,clock_seconds,digest
from live_tracker import count
VERSION='time-to-milestone-descriptive-v2'
CHECKPOINTS=(12.,24.,36.,43.,46.,47.,48.)
LABELS=('End Q1','Halftime','End Q3','Final 5 regulation minutes','Final 2 regulation minutes','Final regulation minute','End regulation')
GRID={'PTS':tuple(range(5,51,5)),'REB':tuple(range(1,21)),'AST':tuple(range(1,21)),'FG3M':tuple(range(1,9))}

def elapsed(frame):
 p=frame.get('period') or 0
 if not p:return 0.
 if frame.get('clock') is None:return 12*min(p,4)+5*max(0,p-4)
 return (p-1)*12+(720-clock_seconds(frame['clock'],p))/60 if p<=4 else 48+(p-5)*5+(300-clock_seconds(frame['clock'],p))/60

def participation(raw):
 text=str(raw.get('comment') or '')
 if re.search(r'\bDNP\b|\bDND\b|\bNWT\b|INACTIVE|DID NOT|NOT WITH TEAM',text,re.I):return 'dnp'
 m=re.fullmatch(r'(\d+):(\d+(?:\.\d+)?)',str(raw.get('statistics',{}).get('minutes','')))
 return 'played' if m and int(m[1])*60+float(m[2])>0 else 'unknown'

def reconstruct(meta,evidence,grid=GRID):
 gid=meta['gameId'];players,teams=box_players(evidence.get('box',{}),gid);frames=[];bad=set();mode='unavailable';issues=[]
 for key,maker,kind in [('pbp',event_frames,'event'),('quarters',quarter_frames,'interval')]:
  if not evidence.get(key):continue
  try:frames,players,teams,bad=maker(evidence[key],evidence['box'],gid);mode=kind;break
  except (ValueError,KeyError,TypeError) as e:issues.append(str(e))
 raw_players={str(p['personId']):p for s in ('awayTeam','homeTeam') for p in evidence['box']['boxScoreTraditional'][s]['players']}
 duration=elapsed(frames[-1]) if frames else None;periods=frames[-1]['period'] if frames else None
 # A source locator remains tied to the exact downloaded NBA revision.
 locators={(r['period'],r['clock'],r['actionNumber'],r.get('description','')):r.get('actionId') for r in (evidence.get('pbp') or {}).get('game',{}).get('actions',[])}
 rows=[]
 for pid,p in players.items():
  state=participation(raw_players[pid]);minutes=raw_players[pid].get('statistics',{}).get('minutes')
  for metric,targets in grid.items():
   final=p['metrics'][metric]
   for threshold in targets:
    if not count(threshold) or threshold<=0:raise ValueError('Positive integer research threshold required.')
    binary=int(final>=threshold) if state=='played' and count(final) else None
    revision=any(c.get('playerId')==pid and c.get('metric')==metric for f in frames for c in f.get('corrections',[]))
    known=frames and (pid,metric) not in bad and not revision and state=='played' and count(final)
    valid=[(i,f,f.get('values',{}).get(pid,{}).get(metric)) for i,f in enumerate(frames)]
    hits=[(i,f) for i,f,v in valid if count(v) and v>=threshold] if known else []
    first=hits[0] if hits else None
    if known and binary==0 and first:known=False;revision=True
    if known and binary==1 and not first:known=False
    time=elapsed(first[1]) if first and known and mode=='event' else None
    interval=None
    if first and known and mode=='interval':
     index,frame=first;prior=[elapsed(f) for i,f,v in valid[:index] if count(v) and v<threshold]
     interval=[max(prior,default=0.),elapsed(frame)]
    quality='dnp' if state=='dnp' else 'participation-unverified' if state=='unknown' else 'final-stat-unverified' if not count(final) else 'statistical-revision-review' if revision else 'healthy-event' if known and mode=='event' else 'verified-period-interval' if known and mode=='interval' else 'missing-event-data'
    checkpoints=[]
    for t in CHECKPOINTS:
     if not known:checkpoints.append(None)
     elif binary==0:checkpoints.append(0)
     elif time is not None:checkpoints.append(int(time<=t))
     elif interval and interval[1]<=t:checkpoints.append(1)
     elif interval and interval[0]>=t:checkpoints.append(0)
     else:checkpoints.append(None)
    f=first[1] if first and known else {}
    rows.append({**meta,'playerId':pid,'name':p['name'],'team':p['team'],'metric':metric,'threshold':threshold,
     'finalStatistic':final if count(final) else None,'finalHit':binary,'participation':state,'actualMinutesOutcomeOnly':minutes,
     'firstCompletionPeriod':f.get('period') if time is not None else None,'firstCompletionClock':f.get('clock') if time is not None else None,
     'firstObservedPeriod':f.get('period'),'firstCompletionActionNumber':f.get('actionNumber') if time is not None else None,
     'firstCompletionActionId':locators.get((f.get('period'),f.get('clock'),f.get('actionNumber'),f.get('description',''))) if time is not None else None,
     'actualElapsedGameMinutes':time,'regulationClockElapsedMinutes':min(time,48) if time is not None else None,
     'regulationEquivalentElapsedMinutes':48*time/duration if time is not None and duration else None,
     'fractionOfCompletedGame':time/duration if time is not None and duration else None,
     'timeRemainingInCompletedGame':duration-time if time is not None and duration else None,
     'regulationTimeRemaining':max(0,48-time) if time is not None else None,
     'completionIntervalMinutes':interval,'observedGameEndMinutes':duration,'overtime':periods>4 if periods else None,
     'rightCensoredAtGameEnd':duration if known and binary==0 else None,'checkpointOutcomes':checkpoints,
     'dataQuality':quality,'timingEligible':bool(known),'exactTiming':bool(known and mode=='event'),
     'thresholdMargin':final-threshold if count(final) and state=='played' else None,'thresholdSource':'descriptive research grid; not proof of a sportsbook offer',
     'sourceHash':evidence.get('hash') or digest(evidence),'sourceAt':evidence.get('fetchedAt'),'sourceIssues':issues})
 return rows

def describe(rows):
 eligible=[r for r in rows if r['exactTiming']];hits=[r for r in eligible if r['finalHit']==1];n=len(eligible);times=[r['actualElapsedGameMinutes'] for r in hits]
 late=[r for r in hits if 43<=r['actualElapsedGameMinutes']<=48]
 return {'n':n,'hits':len(hits),'misses':n-len(hits),'finalHitRate':len(hits)/n if n else None,
  'medianCompletionMinutesConditionalOnHit':statistics.median(times) if times else None,
  'checkpointRatesAllEligible':{label:sum(r['checkpointOutcomes'][i] for r in eligible)/n if n else None for i,label in enumerate(LABELS)},
  'lateRegulationHits':len(late),'lateShareOfHits':len(late)/len(hits) if hits else None,'lateShareOfAll':len(late)/n if n else None,
  'overtimeHits':sum(r['actualElapsedGameMinutes']>48 for r in hits),'margins':[r['thresholdMargin'] for r in eligible],
  'intervalOnly':sum(r['timingEligible'] and not r['exactTiming'] for r in rows),'unknownTiming':sum(not r['timingEligible'] for r in rows),
  'curves':[[t,sum(v<=t for v in times)/n if n else None] for t in [*CHECKPOINTS,53.,58.,63.]],
  'neverReachedMass':(n-len(hits))/n if n else None}

def ticket_time(legs,rows):
 if not legs or len({l['gameId'] for l in legs})!=1:raise ValueError('One recorded same-game ticket is required.')
 lookup={(r['gameId'],r['playerId'],r['metric'],r['threshold']):r for r in rows};selected=[lookup.get((l['gameId'],str(l.get('playerId')),l['metric'],l['threshold'])) for l in legs]
 if any(r and r['finalHit']==0 for r in selected):return {'status':'never-completed','completionMinutes':None,'finalHit':0}
 if any(r is None or r['finalHit'] is None for r in selected):return {'status':'unverifiable','completionMinutes':None,'finalHit':None}
 if not all(r['finalHit']==1 for r in selected):return {'status':'unverifiable','completionMinutes':None,'finalHit':None}
 if all(r['exactTiming'] for r in selected):return {'status':'completed','completionMinutes':max(r['actualElapsedGameMinutes'] for r in selected),'finalHit':1}
 if all(r['timingEligible'] for r in selected):
  bounds=[r['completionIntervalMinutes'] or [r['actualElapsedGameMinutes']]*2 for r in selected]
  return {'status':'completed-by-period','completionMinutes':None,'completionInterval':[max(b[0] for b in bounds),max(b[1] for b in bounds)],'finalHit':1}
 return {'status':'won-timing-unavailable','completionMinutes':None,'finalHit':1}


def sweat_score(rows, seed=20261025):
 """Conditional timing descriptor, not risk, expected value or validated forecast."""
 import random
 unique={(r['gameId'],str(r['playerId']),r['metric'],r['threshold']):r for r in rows}
 eligible=[r for r in unique.values() if r.get('exactTiming')]
 hits=[r for r in eligible if r.get('finalHit')==1]
 dates={r.get('date') or r['gameId'] for r in eligible}
 result={'definition':'100 × mean(min(completion minutes,48)/48), conditional on final hit; higher means later',
  'experimental':True,'conditionalOnSuccess':True,'n':len(eligible),'hits':len(hits),'dates':len(dates),
  'score':None,'gameDateBootstrap95':None,'reason':'Requires 10 eligible appearances/dates and 5 final-confirmed hits.',
  'overtimeHits':sum(r['actualElapsedGameMinutes']>48 for r in hits)}
 if len(eligible)<10 or len(dates)<10 or len(hits)<5:return result
 values=[100*min(r['actualElapsedGameMinutes'],48)/48 for r in hits]
 by_date={}
 for r,v in zip(hits,values):by_date.setdefault(r.get('date') or r['gameId'],[]).append(v)
 keys=list(by_date);rng=random.Random(seed);samples=[]
 for _ in range(500):
  selected=[v for key in rng.choices(keys,k=len(keys)) for v in by_date[key]]
  samples.append(statistics.mean(selected))
 samples.sort();result.update(score=statistics.mean(values),gameDateBootstrap95=[samples[12],samples[487]],reason=None)
 return result


def ticket_comfort(legs, rows):
 result=ticket_time(legs,rows)
 lookup={(r['gameId'],str(r['playerId']),r['metric'],r['threshold']):r for r in rows}
 selected=[lookup.get((l['gameId'],str(l.get('playerId')),l['metric'],l['threshold'])) for l in legs]
 result.update(finalProbability=None,earlyCompletionProbability=None,mostLikelyLastLeg=None,
  forecastStatus='No validated exact-ticket timing forecast. Marginal curves are not multiplied.',lastCompletingLegs=[])
 if result['status']=='completed':
  latest=result['completionMinutes']
  result['lastCompletingLegs']=[{'playerId':r['playerId'],'name':r['name'],'metric':r['metric'],'threshold':r['threshold'],
   'period':r['firstCompletionPeriod'],'clock':r['firstCompletionClock']} for r in selected if r['actualElapsedGameMinutes']==latest]
  result['checkpointOutcomes']={label:int(latest<=t) for t,label in zip(CHECKPOINTS,LABELS)}
 return result
