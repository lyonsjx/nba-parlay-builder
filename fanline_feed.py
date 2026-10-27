"""Shared FanLine Wire NBA snapshots, exact full-game X+ contracts, bounded quota."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
import copy,fcntl,hashlib,json,math,os,re,threading,time
import requests
from nba_api.stats.static import teams
from market_coverage import source_coverage,retry_delay
from points import PROP_CATEGORIES,canonical_name,milestone_allowed,decimal_odds

CACHE=Path(__file__).resolve().parent/'.cache'/'fanlinewire'
LOCK=threading.RLock()
SOURCE='FanDuel New Jersey via FanLine Wire'
CORE=('PTS','REB','AST','FG3M')
AUTO_TTL=600;MANUAL_TTL=60;DAILY_LIMIT=90;AUTO_LIMIT=70
MAX_SNAPSHOT_AGE=900
NORMALIZATION_VERSION='native-xplus-labels-v2'
ORDER_ERROR='FanDuel prices could not be verified as current. Saved prices remain unchanged; try again later or choose another sportsbook.'
TEAM_NAMES={canonical_name(t['full_name']):t['abbreviation'] for t in teams.get_teams()}
TEAM_NAMES[canonical_name('LA Clippers')]='LAC'

class FeedError(RuntimeError):
 def __init__(self,message,code='FANLINE_UNAVAILABLE'):super().__init__(message);self.code=code

def enabled():return os.getenv('FANDUEL_ODDS_SOURCE','the-odds-api')=='fanlinewire'
def api_key():
 key=os.getenv('FANLINEWIRE_API_KEY','').strip()
 if not key:raise FeedError('Configure the server’s FanLine Wire API key to load FanDuel prices.','FANLINE_KEY_REQUIRED')
 return key

def instant(value):
 d=datetime.fromisoformat(str(value).replace('Z','+00:00'))
 if d.tzinfo is None:raise ValueError('Missing timezone')
 return d

def read(path):
 try:return json.loads(path.read_text())
 except (ValueError,OSError):return None

def write(path,value):
 path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,allow_nan=False));os.replace(tmp,path)

def usage(state):
 return {'provider':'FanLine Wire','appRequestsToday':state.get('requests',0),'appDailyLimit':DAILY_LIMIT,'providerDailyLimit':100,'automaticLimit':AUTO_LIMIT,'reservedForManual':DAILY_LIMIT-AUTO_LIMIT,'resetAt':(datetime.fromisoformat(state['day'])+timedelta(days=1)).date().isoformat()+'T00:00:00Z' if state.get('day') else None,'scope':'App requests; other uses of this key are not included.'}

def current_usage():
 state=read(CACHE/'usage.json') or {};day=datetime.now(timezone.utc).date().isoformat()
 return usage(state if state.get('day')==day else {'day':day,'requests':0})

def market_clocks(data,now):
 """Strict clocks for a resync proof, not a substitute for market normalization."""
 clocks={}
 try:
  for market in data['markets']:
   key=(str(market['event_id']),str(market['market_id']))
   if not all(key) or any(v=='None' for v in key) or key in clocks:raise ValueError()
   stamp=instant(market['updated_at']).timestamp()
   if not math.isfinite(stamp) or stamp>now+120:raise ValueError()
   clocks[key]=stamp
 except (KeyError,ValueError,TypeError,OverflowError):
  raise FeedError(ORDER_ERROR,'FANLINE_OUT_OF_ORDER') from None
 return clocks

def sequence_metadata(data,saved,now):
 """Recover only a fully post-boundary board; keep that boundary across restarts.

 REST has no documented epoch ID. A lower counter alone proves neither an old
 response nor a restart. Require overlapping identities, strictly newer shared
 clocks, and every candidate clock after the previous fetch. After resync the
 persisted floor also rejects delayed pre-reset responses with higher counters.
 """
 sequence=data.get('sequence')
 if isinstance(sequence,bool) or not isinstance(sequence,int) or sequence<0:
  raise FeedError('FanLine Wire returned an invalid snapshot sequence.')
 if not saved:return {}
 prior=saved['data'].get('sequence')
 lower=isinstance(prior,(int,float)) and not isinstance(prior,bool) and sequence<prior
 floor=saved.get('sourceEpochAfter')
 if not lower and floor is None:return {}
 clocks=market_clocks(data,now);old=market_clocks(saved['data'],now)
 shared=clocks.keys()&old.keys()
 if any(clocks[k]<old[k] for k in shared):raise FeedError(ORDER_ERROR,'FANLINE_OUT_OF_ORDER')
 if floor is not None and any(stamp<=floor for stamp in clocks.values()):raise FeedError(ORDER_ERROR,'FANLINE_OUT_OF_ORDER')
 if not lower:return {k:saved[k] for k in ('sourceEpochAfter','sequenceRecovery') if k in saved}
 boundary=saved['fetchedEpoch']
 if not shared or not clocks or now-boundary<MAX_SNAPSHOT_AGE or min(clocks.values())<=boundary or max(clocks.values())<now-MAX_SNAPSHOT_AGE or any(clocks[k]<=old[k] for k in shared):
  raise FeedError(ORDER_ERROR,'FANLINE_OUT_OF_ORDER')
 return {'sourceEpochAfter':boundary,'sequenceRecovery':{'previousSequence':prior,'sequence':sequence,'previousFetchedAt':saved['fetchedAt'],'verifiedAt':datetime.fromtimestamp(now,timezone.utc).isoformat(),'sharedMarkets':len(shared),'marketCount':len(clocks)}}

def preserve_before_resync():
 """Keep the exact accepted board, including its original timestamps, off Git."""
 raw=(CACHE/'board.json').read_bytes();digest=hashlib.sha256(raw).hexdigest()
 path=CACHE/'resync'/f'{digest}.json';path.parent.mkdir(parents=True,exist_ok=True)
 if path.exists():
  if path.read_bytes()!=raw:raise OSError('Snapshot recovery archive mismatch')
 else:
  temporary=path.with_suffix('.tmp');temporary.write_bytes(raw);os.replace(temporary,path)
 return digest

def snapshot(refresh=False):
 """One lock and persistent budget for all categories, games and processes."""
 key=api_key();fingerprint=hashlib.sha256(key.encode()).hexdigest()[:16]
 CACHE.mkdir(parents=True,exist_ok=True)
 with LOCK,(CACHE/'snapshot.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  now=time.time();day=datetime.fromtimestamp(now,timezone.utc).date().isoformat()
  state=read(CACHE/'usage.json') or {}
  if state.get('day')!=day or state.get('keyId')!=fingerprint:state={'day':day,'keyId':fingerprint,'requests':0,'minute':[]}
  saved=read(CACHE/'board.json')
  if saved and saved.get('keyId')!=fingerprint:saved=None
  age=now-saved['fetchedEpoch'] if saved else math.inf
  if saved and -120<=age<(MANUAL_TTL if refresh else AUTO_TTL):return copy.deepcopy(saved),usage(state)
  limit=DAILY_LIMIT if refresh else AUTO_LIMIT
  if state['requests']>=limit:raise FeedError('FanLine Wire daily app request limit reached'+('. The remaining requests are reserved for explicit refreshes.' if not refresh else '. Wait for the daily reset.'),'FANLINE_DAILY_LIMIT')
  if now<state.get('retryAt',0):raise FeedError(state.get('error','FanLine Wire is waiting before retrying.'),state.get('errorCode','FANLINE_BACKOFF'))
  recent=[t for t in state.get('minute',[]) if now-60<t<=now+120]
  if len(recent)>=20:raise FeedError('FanLine Wire minute limit reached. Retry in a minute.','FANLINE_RATE_LIMIT')
  # Reserve before network I/O: failures and concurrent processes cannot evade
  # the counter. No key or request URL is written to this file.
  state.update(requests=state['requests']+1,minute=recent+[now]);write(CACHE/'usage.json',state)
  try:
   response=requests.get('https://api.fanlinewire.com/v1/nj/markets',params={'league':'nba'},headers={'x-api-key':key},timeout=20)
   if response.status_code in (401,403):raise FeedError('FanLine Wire could not authorize the server key. Check its account status.','FANLINE_AUTH')
   if response.status_code==429:raise FeedError('FanLine Wire request limit reached. The app will back off before retrying.','FANLINE_RATE_LIMIT')
   if not response.ok:raise FeedError('FanLine Wire is temporarily unavailable. Saved prices are references only.')
   if len(response.content)>16*1024*1024:raise FeedError('FanLine Wire NBA snapshot exceeded the supported size.')
   data=response.json()
   if not isinstance(data,dict) or data.get('ok') is not True or data.get('state')!='nj' or not isinstance(data.get('markets'),list) or len(data['markets'])>20000:raise FeedError('FanLine Wire returned an invalid NBA snapshot.')
   at=time.time();metadata=sequence_metadata(data,saved,at)
   if metadata.get('sourceEpochAfter') is not None and metadata.get('sourceEpochAfter')!=(saved or {}).get('sourceEpochAfter'):
    try:metadata['sequenceRecovery']['previousSnapshotSha256']=preserve_before_resync()
    except OSError:raise FeedError('FanDuel refresh could not preserve its saved prices. Saved prices remain unchanged.') from None
   saved={'data':data,'fetchedEpoch':at,'fetchedAt':datetime.fromtimestamp(at,timezone.utc).isoformat(),'keyId':fingerprint,**metadata}
   write(CACHE/'board.json',saved);state.update(retryAt=0,error=None,errorCode=None);write(CACHE/'usage.json',state)
   return copy.deepcopy(saved),usage(state)
  except (requests.RequestException,ValueError,FeedError) as error:
   safe=error if isinstance(error,FeedError) else FeedError('FanLine Wire could not refresh. Saved prices are references only.')
   state.update(retryAt=now+retry_delay(locals().get('response'),3600 if safe.code=='FANLINE_AUTH' else 600,now),error=str(safe),errorCode=safe.code);write(CACHE/'usage.json',state);raise safe from None

def market_contract(m,configured=True):
 if m.get('league')!='nba' or m.get('period')!='game' or m.get('category')!='player_prop':return None
 patterns=[('PTS',r'TO_SCORE_(\d+)\+_POINTS',r'(?:To Score )?(\d+)\+ Points'),('REB',r'TO_RECORD_(\d+)\+_REBOUNDS',r'(?:To Record )?(\d+)\+ Rebounds'),('AST',r'TO_RECORD_(\d+)\+_ASSISTS',r'(?:To Record )?(\d+)\+ Assists'),('FG3M',r'(\d+)\+_MADE_THREES',r'(\d+)\+ (?:Made )?Threes')]
 for metric,code,label in patterns:
  a=re.fullmatch(code,str(m.get('market_type','')));b=re.fullmatch(label,str(m.get('market_name','')),re.I)
  if a and b and a[1]==b[1] and (not configured or milestone_allowed(metric,int(a[1]))):return metric,int(a[1])
 return None

def matching_event(markets,game):
 candidates={}
 for m in markets:
  if m.get('league')!='nba' or not str(m.get('event_id','')).isdigit():continue
  if any(TEAM_NAMES.get(canonical_name(m.get(k+'_team','')))!=game[k]['abbreviation'] for k in ('home','away')):continue
  try:
   if abs((instant(m['start_time'])-instant(game['startsAt'])).total_seconds())>3600:continue
  except (KeyError,ValueError,TypeError):continue
  candidates.setdefault(str(m['event_id']),[]).append(m)
 if len(candidates)!=1:raise FeedError('FanLine Wire has no unique matching NBA matchup. Refresh when its board updates.','FANLINE_MATCHUP_UNAVAILABLE')
 return next(iter(candidates.items()))

def normalize(markets,game,metric,checked):
 event_id,ms=matching_event(markets,game);rows={};duplicates=set();present=False
 for m in ms:
  contract=market_contract(m)
  if not contract or contract[0]!=metric:continue
  present=True;threshold=contract[1]
  try:
   changed=instant(m['updated_at'])
   if changed>instant(checked)+timedelta(seconds=120) or not m.get('market_id'):continue
  except (ValueError,KeyError,TypeError):continue
  for s in m.get('selections',[]):
   name=str(s.get('name') or '').strip();american=s.get('american')
   if not name or not str(s.get('selection_id','')).isdigit() or isinstance(american,bool) or not isinstance(american,(int,float)) or not math.isfinite(american) or not float(american).is_integer() or abs(american)<100 or abs(american)>10000000:continue
   identity=(canonical_name(name),threshold)
   if identity in rows:
    old=rows[identity]
    if old['sourceMarketId']==str(m['market_id']) and old['sourceSelectionId']==str(s['selection_id']) and old['american']==int(american) and old['offerUnavailable']==(m.get('status')!='OPEN' or s.get('status')!='ACTIVE' or (m.get('inplay') is True and game.get('status')==1)):continue
    duplicates.add(identity);continue
   rows[identity]={'name':name,'metric':metric,'threshold':threshold,'american':int(american),'decimal':decimal_odds(american),'breakEven':100/decimal_odds(american),'book':'fanduel','checkedAt':checked,'updatedAt':m['updated_at'],'priceStale':False,'offerUnavailable':m.get('status')!='OPEN' or s.get('status')!='ACTIVE' or (m.get('inplay') is True and game.get('status')==1),'sourceProvider':'fanlinewire','sourceFixtureId':event_id,'sourceMarketId':str(m['market_id']),'sourceSelectionId':str(s['selection_id'])}
 return [r for k,r in rows.items() if k not in duplicates],event_id,present

def coverage_for(markets,game,metric,checked,rows,metadata=None):
 event,ms=matching_event(markets,game);raw=[]
 for m in ms:
  c=market_contract(m,configured=False)
  if not c or c[0]!=metric:continue
  for v in m.get('selections',[]):
   a=v.get('american');valid=isinstance(a,(int,float)) and not isinstance(a,bool) and math.isfinite(a) and float(a).is_integer() and 100<=abs(a)<=10000000
   try:identity=bool(m.get('market_id')) and str(v.get('selection_id','')).isdigit() and instant(m['updated_at'])<=instant(checked)+timedelta(seconds=120)
   except (KeyError,ValueError,TypeError):identity=False
   raw.append({'name':str(v.get('name') or '').strip(),'threshold':c[1],'sourceSelectionId':str(v.get('selection_id','')),'sourceMarketId':str(m.get('market_id','')),'validPrice':valid,'validIdentity':identity,'american':a if valid else None,'active':m.get('status')=='OPEN' and v.get('status')=='ACTIVE'})
 return source_coverage('fanlinewire','fanduel',game,metric,event,raw,rows,checked,metadata)

def reparse_saved_snapshot(game,metric,saved,meter):
 """Repair derived parsing from an already accepted raw snapshot, never its age.
 No provider request or cache write; the caller marks every result as stale.
 """
 if saved and saved.get('normalizationVersion')==NORMALIZATION_VERSION:return saved
 board=read(CACHE/'board.json')
 try:
  if not isinstance(board,dict) or board.get('keyId')!=hashlib.sha256(api_key().encode()).hexdigest()[:16]:return saved
  at=instant(board['fetchedAt']).timestamp()
  if at>time.time()+120 or saved and at<instant(saved['fetchedAt']).timestamp():return saved
  data=board['data']
  if not isinstance(data,dict) or data.get('ok') is not True or data.get('state')!='nj' or not isinstance(data.get('markets'),list) or len(data['markets'])>20000 or any(not isinstance(m,dict) for m in data['markets']):return saved
  rows,event,_=normalize(data['markets'],game,metric,board['fetchedAt'])
  if not rows:return saved
  return {'rows':rows,'metric':metric,'eventId':event,'fetchedAt':board['fetchedAt'],'cachedAt':at,'source':SOURCE,'feedUsage':meter,'sourceProvider':'fanlinewire','normalizationVersion':NORMALIZATION_VERSION,'coverage':coverage_for(data['markets'],game,metric,board['fetchedAt'],rows,data)}
 except (FeedError,KeyError,ValueError,TypeError):return saved

def store_prices(path,value,expected=None,preserve=False):
 """Serialize derived-cache publication; never replace a newer price snapshot.

 A parser repair retains its original cache bytes and source timestamps. The
 shared raw board can subsequently lose in-game props without undoing repair.
 """
 CACHE.mkdir(parents=True,exist_ok=True)
 with LOCK,(CACHE/'prices.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  current=read(path)
  if current:
   try:
    if instant(current['fetchedAt'])>instant(value['fetchedAt']):return current
   except (KeyError,ValueError,TypeError):return value
  if expected is not None and current!=expected:return current or value
  if current==value:return value
  if preserve and path.exists():
   raw=path.read_bytes();archive=CACHE/'normalization-recovery'/(hashlib.sha256(raw).hexdigest()+'.json')
   archive.parent.mkdir(parents=True,exist_ok=True)
   if archive.exists():
    if archive.read_bytes()!=raw:raise OSError('Price recovery archive mismatch')
   else:archive.write_bytes(raw)
  write(path,value)
  return value

def recover_saved_prices(path,game,metric,saved,meter):
 recovered=reparse_saved_snapshot(game,metric,saved,meter)
 if recovered is not saved and recovered!=saved:
  return store_prices(path,recovered,expected=saved,preserve=True)
 return saved

def load_prices(game,day,metric='PTS',refresh=False):
 path=CACHE/f'{day}_{game["id"]}_{metric}.json';saved=read(path)
 if saved and game.get('status')==3:
  saved=recover_saved_prices(path,game,metric,saved,usage(read(CACHE/'usage.json') or {}))
  return {**saved,'stale':True,'warning':'Final game · saved prices remain available for reference and logging.'}
 if metric not in CORE:return {'rows':[],'metric':metric,'source':SOURCE,'fetchedAt':None,'warning':f'FanLine Wire does not currently provide a mapped full-game {PROP_CATEGORIES[metric]["label"]} X+ market.','emptyConfirmed':False}
 try:
  board,meter=snapshot(refresh);rows,event,present=normalize(board['data']['markets'],game,metric,board['fetchedAt'])
  coverage=coverage_for(board['data']['markets'],game,metric,board['fetchedAt'],rows,board['data'])
  if not rows:
   if saved and saved.get('rows'):raise FeedError('FanLine Wire has no priced milestones in this market right now.','FANLINE_MARKET_UNAVAILABLE')
   return {'rows':[],'metric':metric,'eventId':event,'fetchedAt':board['fetchedAt'],'source':SOURCE,'feedUsage':meter,'coverage':coverage,'sourceProvider':'fanlinewire','emptyConfirmed':False,'warning':'FanLine Wire has no priced full-game milestones for this category right now.'}
  result={'rows':rows,'metric':metric,'eventId':event,'fetchedAt':board['fetchedAt'],'cachedAt':board['fetchedEpoch'],'source':SOURCE,'feedUsage':meter,'sourceProvider':'fanlinewire','coverage':coverage,'normalizationVersion':NORMALIZATION_VERSION}
  if time.time()-board['fetchedEpoch']>MAX_SNAPSHOT_AGE:raise FeedError('FanLine Wire snapshot is too old. Saved prices are references only.')
  return store_prices(path,result)
 except FeedError as error:
  state=read(CACHE/'usage.json') or {}
  saved=recover_saved_prices(path,game,metric,saved,usage(state))
  if not saved:raise
  return {**saved,'stale':True,'refreshError':str(error),'refreshErrorCode':error.code,'feedUsage':usage(state),'warning':str(error)+' Showing saved FanDuel prices.'}
