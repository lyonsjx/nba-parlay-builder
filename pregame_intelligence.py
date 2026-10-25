"""Descriptive, timestamped pregame evidence; no probability adjustment or fitting."""
from datetime import datetime,timedelta,timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import copy,hashlib,json,math,statistics,threading,time
from points import canonical_name
from player_identity import VERIFIED_NAME_ALIASES
from recommendations import role_context,model_context
from role_detection import detect as detect_rotation,monitored_games,POLICY_SHA as ROTATION_POLICY,VERSION as ROTATION_VERSION
from pregame_sources import PublicSources,instant
VERSION='pregame-availability-role-v1'
ET=ZoneInfo('America/Toronto')
def utc():return datetime.now(timezone.utc)
def fresh_record(r,game,now,limit=3600):
 try:
  tip=instant(game['startsAt']);published=instant(r['reportedAt']);retrieved=instant(r['retrievedAt'])
  return now<tip and game.get('status')==1 and published<tip and retrieved<tip and 0<=(now-published).total_seconds()<=limit and 0<=(now-retrieved).total_seconds()<=1200 and (not r.get('gameScoped') or r.get('gameDate')==tip.astimezone(ET).date().isoformat() and r.get('matchup')==game['away']['abbreviation']+'@'+game['home']['abbreviation'])
 except (KeyError,ValueError,TypeError):return False
def classify(records,game,now,verified=True):
 # Only current official game-scoped Out can exclude a recommendation. ESPN is
 # a timestamped cross-check, never a reason to turn old season injuries into Out.
 active=[r for r in records if fresh_record(r,game,now)] if verified else []
 official=[r for r in active if r.get('confirmed') and r.get('gameScoped')]
 chosen=official or active
 statuses={r['status'] for r in active};conflict=len(statuses)>1
 status='Unknown' if conflict or not chosen else chosen[-1]['status']
 unavailable=any(r['status']=='Out' for r in official)
 deadlines=[min(instant(r['reportedAt'])+timedelta(seconds=3600),instant(r['retrievedAt'])+timedelta(seconds=1200),instant(game['startsAt'])) for r in official if r['status']=='Out']
 valid_until=min((min(instant(r['reportedAt'])+timedelta(seconds=3600),instant(r['retrievedAt'])+timedelta(seconds=1200),instant(game['startsAt'])) for r in active),default=None)
 return {'status':status,'validUntil':valid_until.isoformat() if valid_until else None,'current':bool(active),'conflict':conflict,'confirmedUnavailable':unavailable,'blockedUntil':max(deadlines).isoformat() if deadlines else None,'evidence':records,'warnings':(['Conflicting availability reports; verify before betting'] if conflict else [])+(['Availability information is stale or not pregame'] if records and not active else ['Availability unknown; absence is not confirmation'] if not records else [])+([status+' — participation needs checking'] if status in ('Questionable','Doubtful','Probable') else [])}
def role_summary(current,prior,day,team,team_schedule=(),team_id=None,schedule_current=False):
 def valid(gs):
  return sorted([g for g in gs if str(g.get('date','9999'))<day and isinstance(g.get('MIN'),(int,float)) and math.isfinite(g['MIN']) and 0<g['MIN']<=80],key=lambda g:(g['date'],str(g.get('id',''))),reverse=True)
 current=valid(current);prior=valid(prior);history=sorted(current+prior,key=lambda g:(g['date'],str(g.get('id',''))),reverse=True);recent=history[:10];five=recent[:5]
 values=[g['MIN'] for g in recent];warnings=[]
 role=role_context(current,prior,team);mean=statistics.mean(values) if values else None;sd=statistics.pstdev(values) if values else None
 if len(recent)<5:warnings.append('Limited recent playing-time history')
 if role['roleChanged']:warnings.append('Team or playing-time role changed')
 if mean and sd/mean>=.25:warnings.append('Recent minutes vary substantially')
 delta=statistics.mean([g['MIN'] for g in five])-statistics.mean([g['MIN'] for g in recent[5:]]) if len(recent)==10 else None
 if delta is not None and abs(delta)>=5:warnings.append('Recent minutes shifted '+('up' if delta>0 else 'down'))
 team_n=sum(g.get('team')==team for g in current)
 if team_n<5:warnings.append('Fewer than five current-season appearances with this team')
 previous_dates=[instant(g['startsAt']).astimezone(ET).date() for g in team_schedule if str(team_id) in g.get('teams',[]) and instant(g['startsAt']).astimezone(ET).date().isoformat()<day and g.get('status')==3] if schedule_current else []
 rest=(datetime.fromisoformat(day).date()-max(previous_dates)).days-1 if previous_dates else None
 if rest==0:warnings.append('Team is on a back-to-back')
 quant=lambda q:sorted(values)[round((len(values)-1)*q)] if values else None
 return {'method':'Descriptive completed-appearance minutes; not a minutes projection','sample':len(recent),'last5Mean':statistics.mean([g['MIN'] for g in five]) if five else None,'last10Mean':mean,'last10SD':sd,'p10':quant(.1),'p90':quant(.9),'recentChange':delta,'currentTeamAppearances':team_n,'historyThrough':recent[0]['date'] if recent else None,'teamRestDays':rest,'backToBack':rest==0 if rest is not None else None,'roleIndicators':role,'warnings':warnings}
def lineup_changes(previous,current,games,now):
 """Compare complete pre-tip announcements, never infer a bench from missing rows."""
 try:
  before_at=instant(previous['retrievedAt']);after_at=instant(current['retrievedAt'])
 except (KeyError,ValueError,TypeError):return []
 result=[]
 for game in games:
  if game.get('status')!=1 or not before_at<after_at<=now<instant(game['startsAt']):continue
  old=next((g for g in previous.get('lineups',{}).get('games',[]) if str(g.get('gameId'))==game['id'] and g.get('gameStatus')==1),{})
  new=next((g for g in current.get('lineups',{}).get('games',[]) if str(g.get('gameId'))==game['id'] and g.get('gameStatus')==1),{})
  for side in ('away','home'):
   team=str(game[side]['id'])
   def ids(raw):
    t=raw.get(side+'Team',{})
    if str(t.get('teamId'))!=team:return set()
    return {str(p['personId']) for p in t.get('players',[]) if str(p.get('personId','')).isdigit() and str(p.get('teamId'))==team and p.get('lineupStatus') in ('Confirmed','Projected','Expected')}
   a,b=ids(old),ids(new)
   if len(a)==len(b)==5 and a!=b:result.append({'gameId':game['id'],'teamId':team,'playerIds':sorted(a^b),'previousStarterIds':sorted(a),'currentStarterIds':sorted(b),'observedAt':after_at.isoformat(),'previousObservedAt':before_at.isoformat()})
 return result
def blocked(row,now=None):
 a=(row.get('pregame') or {}).get('availability') or {}
 try:return a.get('confirmedUnavailable') is True and instant(a['blockedUntil'])>(now or utc()) and instant(row['startsAt'])>(now or utc())
 except (KeyError,ValueError,TypeError):return False
class PregameService:
 def __init__(self,root,roster_loader,log_reader,sources=None,clock=utc):
  self.root=Path(root);self.path=self.root/'data/pregame-intelligence';self.roster=roster_loader;self.logs=log_reader;self.sources=sources or PublicSources();self.clock=clock
  self.lock=threading.RLock();self.active=False;self.next_at=0;self.snapshot={};self.games={};self.rosters={};self.last_error=None;self.annotations={}
  self.rotation_error=None;self.rotation_status={'lastRecordedAt':None,'observedPlayers':0,'newRevisions':0}
  try:self.snapshot=json.loads((self.path/'latest.json').read_text())
  except (OSError,ValueError):pass
 def request(self,schedule):
  now=self.clock();future=[g for g in schedule.get('games',[]) if g.get('status')==1 and instant(g['startsAt'])>now]
  with self.lock:
   self.games.update({g['id']:g for g in schedule.get('games',[])})
   if not future or self.active or time.monotonic()<self.next_at:return
   self.active=True;self.next_at=time.monotonic()+(300 if any((instant(g['startsAt'])-now).total_seconds()<7200 for g in future) else 900)
  threading.Thread(target=self.refresh,args=(future,),name='courtside-pregame-evidence',daemon=True).start()
 def refresh(self,games):
  try:
   now=self.clock();snapshot=self.sources.fetch(now);rosters={}
   present={s['source'] for s in snapshot.get('sources',[])}
   snapshot['sources']=snapshot.get('sources',[])+[s for s in self.snapshot.get('sources',[]) if s['source'] not in present] # retain original timestamps after a source failure
   for game in games:
    try:
     roster=self.roster(game['id']);rosters[game['id']]=roster
    except Exception:continue
   # Keep source rows unmapped until a single exact NBA roster match exists.
   snapshot.update(version=VERSION,rosters=rosters)
   snapshot['lineupChanges']=lineup_changes(self.snapshot,snapshot,games,now)+[c for c in self.snapshot.get('lineupChanges',[]) if 0<=(now-instant(c['observedAt'])).total_seconds()<3600]
   raw=json.dumps(snapshot,sort_keys=True,allow_nan=False);key=hashlib.sha256(raw.encode()).hexdigest();snapshot['snapshotId']=key
   self.path.mkdir(parents=True,exist_ok=True);archive=self.path/(key+'.json')
   if not archive.exists():archive.write_text(json.dumps(snapshot,allow_nan=False))
   tmp=self.path/'latest.tmp';tmp.write_text(json.dumps(snapshot,allow_nan=False));tmp.replace(self.path/'latest.json')
   with self.lock:self.snapshot=snapshot;self.last_error=None
   try:self.record_rotations(games);self.rotation_error=None
   except Exception as e:self.rotation_error=type(e).__name__
  except Exception as e:
   with self.lock:self.last_error=type(e).__name__
  finally:
   with self.lock:self.active=False
 def annotate(self,row,game=None):
  now=self.clock();row=copy.deepcopy(row);game=game or self.games.get(str(row.get('gameId'))) or {'id':row.get('gameId'),'startsAt':row.get('startsAt'),'status':row.get('gameStatus'),'away':{'abbreviation':''},'home':{'abbreviation':''}}
  with self.lock:snapshot=self.snapshot
  cachekey=(game['id'],str(row.get('playerId')),row.get('team'),row.get('teamId'),snapshot.get('snapshotId'),int(now.timestamp()//30))
  with self.lock:cached=self.annotations.get(cachekey)
  if cached and now<instant(cached['nextCheckAt']):return {**row,'pregame':copy.deepcopy(cached)}
  roster=snapshot.get('rosters',{}).get(game['id'],{});side=next((s for s in roster.get('teams',[]) if s.get('team',{}).get('abbreviation')==row.get('team')),None)
  members=[m for m in (side or {}).get('players',[]) if str(m['id'])==str(row.get('playerId'))]
  try:roster_current=0<=(now-instant(side['fetchedAt'])).total_seconds()<=3600 and not side.get('stale') and not roster.get('scheduleStale')
  except (KeyError,TypeError,ValueError):roster_current=False
  verified=bool(str(row.get('playerId') or '').isdigit() and len(members)==1 and roster_current and (not row.get('teamId') or str(row['teamId'])==str((side or {}).get('team',{}).get('id'))))
  name=members[0]['name'] if members else row.get('name','');records=[]
  for source in snapshot.get('sources',[]):
   for r in source.get('records',[]):
    alias=VERIFIED_NAME_ALIASES.get(canonical_name(r['name']))
    exact=canonical_name(r['name'])==canonical_name(name) or alias and alias==str(row.get('playerId'))
    # A duplicate roster name must remain unknown even if IDs are present.
    unique=sum(canonical_name(m['name'])==canonical_name(name) for m in (side or {}).get('players',[]))==1
    if r.get('team')==row.get('team') and exact and unique:records.append(r)
  availability=classify(records,game,now,verified)
  if not verified:availability['warnings'].append('NBA identity or current team assignment is not verified')
  try:
   ctx=model_context(instant(game['startsAt']).astimezone(ET).date().isoformat(),game);day=ctx['asOfDate']
   cur=self.logs(str(row.get('playerId')),ctx['currentSeason'],ctx['seasonType']) or {};prior=self.logs(str(row.get('playerId')),ctx['priorSeason'],ctx['seasonType']) or {}
   sched_current=bool(snapshot.get('scheduleRetrievedAt') and 0<=(now-instant(snapshot['scheduleRetrievedAt'])).total_seconds()<21600)
   role=role_summary(cur.get('games',[]),prior.get('games',[]),day,row.get('team'),snapshot.get('teamSchedule',[]),(side or {}).get('team',{}).get('id'),sched_current)
   rotation=detect_rotation(monitored_games(cur),monitored_games(prior),day,row.get('team'),identity_verified=verified)
   provenance=[{'season':d.get('season'),'fetchedAt':d.get('fetchedAt'),'stale':bool(d.get('stale')),'sha256':hashlib.sha256(json.dumps(d,sort_keys=True,allow_nan=False).encode()).hexdigest()} for d in (cur,prior)]
   history_identity=verified and all(isinstance(d.get('player'),dict) and str(d['player'].get('id'))==str(row.get('playerId')) for d in (cur,prior))
   try:history_current=bool(cur and prior and history_identity and not cur.get('stale') and not prior.get('stale') and 0<=(now-instant(cur['fetchedAt'])).total_seconds()<=21600 and instant(prior['fetchedAt'])<=now)
   except (KeyError,ValueError,TypeError):history_current=False
   rotation.update(historySources=provenance,historyIdentityVerified=history_identity,historyCurrent=history_current,pregameCurrent=game.get('status')==1 and now<instant(game['startsAt']))
   if not history_current:rotation.update(state='insufficient',label='Insufficient evidence',signals=[],warnings=rotation['warnings']+['Minutes/attempt cache missing, stale or player identity unverified; monitor does not fetch additional history.'])
   if not rotation['pregameCurrent']:rotation.update(state='insufficient',label='Insufficient evidence',signals=[],warnings=rotation['warnings']+['Game started; this is not a new pregame role observation.'])
   if cur.get('stale') or prior.get('stale'):role['warnings'].append('Saved minutes history may be stale')
  except (ValueError,KeyError,TypeError):
   role={'warnings':['Minutes context unavailable'],'sample':0}
   rotation={'state':'insufficient','label':'Insufficient evidence','version':ROTATION_VERSION,'policySha256':ROTATION_POLICY,'warnings':['Rotation context unavailable'],'probabilitiesAdjusted':False,'eligibilityAdjusted':False,'historyCurrent':False,'pregameCurrent':False}
  lineup={'status':'Unknown','confirmed':False,'reason':'No current verified pre-tip lineup announcement','warnings':[]}
  for lg in snapshot.get('lineups',{}).get('games',[]):
   if str(lg.get('gameId'))!=str(game['id']) or lg.get('gameStatus')!=1 or not verified:continue
   for key in ('awayTeam','homeTeam'):
    side_data=lg.get(key,{})
    if str(side_data.get('teamId'))!=str(row.get('teamId') or (side or {}).get('team',{}).get('id')):continue
    match=[p for p in side_data.get('players',[]) if str(p.get('personId'))==str(row.get('playerId')) and str(p.get('teamId'))==str(side_data.get('teamId'))]
    try:current=0<=(now-instant(snapshot['retrievedAt'])).total_seconds()<=1200 and instant(snapshot['retrievedAt'])<instant(game['startsAt']) and game.get('status')==1 and now<instant(game['startsAt'])
    except (ValueError,KeyError,TypeError):current=False
    if len(match)==1 and current and match[0].get('lineupStatus') in ('Confirmed','Projected','Expected'):
     p=match[0];confirmed=p.get('lineupStatus')=='Confirmed'
     lineup={'status':'Confirmed starter' if confirmed else 'Projected starter','confirmed':confirmed,'retrievedAt':snapshot['retrievedAt'],'providerTimestamp':p.get('timestamp'),'providerTimestampTimezone':'Unspecified; not used as chronological evidence','sourceUrl':snapshot.get('lineupUrl'),'warnings':[] if confirmed else ['Starting lineup is projected']}
  changes=[c for c in snapshot.get('lineupChanges',[]) if c['gameId']==game['id'] and str(row.get('playerId')) in c['playerIds'] and str(c['teamId'])==str((side or {}).get('team',{}).get('id')) and verified and 0<=(now-instant(c['observedAt'])).total_seconds()<3600 and now<instant(game['startsAt']) and game.get('status')==1]
  if changes:lineup.update(changed=True,changes=changes,warnings=lineup.get('warnings',[])+['Starting lineup changed since the previous pregame check'])
  deadlines=[now+timedelta(seconds=30)]
  if availability.get('validUntil'):deadlines.append(instant(availability['validUntil']))
  if verified:deadlines.append(instant(side['fetchedAt'])+timedelta(seconds=3600))
  if lineup.get('retrievedAt'):deadlines.append(instant(lineup['retrievedAt'])+timedelta(seconds=1200))
  rotation['verifiedContext']={'availability':availability['status'],'availabilityCurrent':availability['current'],'lineup':lineup['status'],'lineupConfirmed':lineup['confirmed'],'evidenceSnapshotId':snapshot.get('snapshotId')}
  row['pregame']={'nextCheckAt':min(deadlines).isoformat(),'version':VERSION,'snapshotId':snapshot.get('snapshotId'),'assessedAt':now.isoformat(),'retrievedAt':snapshot.get('retrievedAt'),'identityVerified':verified,'availability':availability,'role':role,'rotation':rotation,'lineup':lineup,'probabilitiesAdjusted':False}
  with self.lock:
   if len(self.annotations)>4096:self.annotations.clear()
   self.annotations[cachekey]=row['pregame']
  return row
 def record_rotations(self,games):
  """Immutable pre-tip monitoring, in the existing single-flight refresh worker.

  Only cached logs. No new provider requests, daemon, probabilities or DB schema.
  A content identity keeps repeated refreshes of identical evidence idempotent.
  """
  rows=[];now=self.clock();created=0
  for game in games:
   if game.get('status')!=1 or instant(game['startsAt'])<=now:continue
   for side in self.snapshot.get('rosters',{}).get(game['id'],{}).get('teams',[]):
    for m in side.get('players',[]):
     row=self.annotate({'playerId':str(m['id']),'name':m['name'],'team':side['team']['abbreviation'],'teamId':side['team']['id'],'gameId':game['id'],'startsAt':game['startsAt'],'gameStatus':game['status']},game)
     p=row['pregame'];r=p['rotation'];finished=self.clock()
     if finished>=instant(game['startsAt']):continue
     entry={'gameId':game['id'],'playerId':row['playerId'],'team':row['team'],'startsAt':game['startsAt'],'assessedAt':p['assessedAt'],'recordedAt':finished.isoformat(),'rotation':r}
     identity={k:v for k,v in entry.items() if k not in ('assessedAt','recordedAt')}
     # Report IDs change every poll even if status does not. The actual context
     # classifications and history provenance, not poll times, define revisions.
     identity=copy.deepcopy(identity);identity['rotation'].get('verifiedContext',{}).pop('evidenceSnapshotId',None)
     key=hashlib.sha256(json.dumps(identity,sort_keys=True,allow_nan=False).encode()).hexdigest()
     folder=self.path/'rotations';folder.mkdir(parents=True,exist_ok=True)
     stored=False
     try:
      with (folder/(key+'.json')).open('x') as f:json.dump(entry,f,allow_nan=False)
      stored=True;created+=1
     except FileExistsError:pass
     committed=self.clock()
     if stored and committed<instant(game['startsAt']):
      # Missing/post-tip receipt is an excluded prospective record, never
      # repaired with a fabricated historical commit time.
      receipt={'recordId':key,'committedAt':committed.isoformat(),'eligible':True,'earliestTipoff':game['startsAt']}
      with (folder/(key+'.receipt.json')).open('x') as f:json.dump(receipt,f,allow_nan=False)
     rows.append({'gameId':game['id'],'playerId':row['playerId'],'state':r['state'],'recordId':key})
  self.rotation_status={'lastRecordedAt':self.clock().isoformat(),'observedPlayers':len(rows),'newRevisions':created}
  return rows
 def report(self):
  rows=[]
  with self.lock:games=list(self.games.values());snap=self.snapshot
  for game in games:
   for side in snap.get('rosters',{}).get(game['id'],{}).get('teams',[]):
    for m in side.get('players',[]):rows.append(self.annotate({'playerId':str(m['id']),'name':m['name'],'team':side['team']['abbreviation'],'teamId':side['team']['id'],'gameId':game['id'],'startsAt':game['startsAt'],'gameStatus':game['status']},game))
  return {'version':VERSION,'assessedAt':self.clock().isoformat(),'snapshotId':snap.get('snapshotId'),'retrievedAt':snap.get('retrievedAt'),'refreshing':self.active,'error':self.last_error,'sourceErrors':snap.get('errors',[]),'players':rows,'probabilitiesAdjusted':False,'rotationMonitoring':{'version':ROTATION_VERSION,'policySha256':ROTATION_POLICY,'recorderError':self.rotation_error,**self.rotation_status},'lineupCoverage':'NBA public daily lineups; explicit Confirmed only, observed before tipoff'}
