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
   if saved and isinstance(data.get('sequence'),(int,float)) and isinstance(saved['data'].get('sequence'),(int,float)) and data['sequence']<saved['data']['sequence']:raise FeedError('FanLine Wire returned an older sequence; the newer saved snapshot is preserved.','FANLINE_OUT_OF_ORDER')
   at=time.time();saved={'data':data,'fetchedEpoch':at,'fetchedAt':datetime.fromtimestamp(at,timezone.utc).isoformat(),'keyId':fingerprint}
   write(CACHE/'board.json',saved);state.update(retryAt=0,error=None,errorCode=None);write(CACHE/'usage.json',state)
   return copy.deepcopy(saved),usage(state)
  except (requests.RequestException,ValueError,FeedError) as error:
   safe=error if isinstance(error,FeedError) else FeedError('FanLine Wire could not refresh. Saved prices are references only.')
   state.update(retryAt=now+retry_delay(locals().get('response'),3600 if safe.code=='FANLINE_AUTH' else 600,now),error=str(safe),errorCode=safe.code);write(CACHE/'usage.json',state);raise safe from None

def market_contract(m,configured=True):
 if m.get('league')!='nba' or m.get('period')!='game' or m.get('category')!='player_prop':return None
 patterns=[('PTS',r'TO_SCORE_(\d+)\+_POINTS',r'To Score (\d+)\+ Points'),('REB',r'TO_RECORD_(\d+)\+_REBOUNDS',r'To Record (\d+)\+ Rebounds'),('AST',r'TO_RECORD_(\d+)\+_ASSISTS',r'To Record (\d+)\+ Assists'),('FG3M',r'(\d+)\+_MADE_THREES',r'(\d+)\+ Made Threes')]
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

def load_prices(game,day,metric='PTS',refresh=False):
 path=CACHE/f'{day}_{game["id"]}_{metric}.json';saved=read(path)
 if saved and game.get('status')==3:return {**saved,'warning':'Final game · saved prices remain available for reference and logging.'}
 if metric not in CORE:return {'rows':[],'metric':metric,'source':SOURCE,'fetchedAt':None,'warning':f'FanLine Wire does not currently provide a mapped full-game {PROP_CATEGORIES[metric]["label"]} X+ market.','emptyConfirmed':False}
 try:
  board,meter=snapshot(refresh);rows,event,present=normalize(board['data']['markets'],game,metric,board['fetchedAt'])
  coverage=coverage_for(board['data']['markets'],game,metric,board['fetchedAt'],rows,board['data'])
  if not rows:
   if saved and saved.get('rows'):raise FeedError('FanLine Wire has no priced milestones in this market right now.','FANLINE_MARKET_UNAVAILABLE')
   return {'rows':[],'metric':metric,'eventId':event,'fetchedAt':board['fetchedAt'],'source':SOURCE,'feedUsage':meter,'coverage':coverage,'sourceProvider':'fanlinewire','emptyConfirmed':False,'warning':'FanLine Wire has no priced full-game milestones for this category right now.'}
  result={'rows':rows,'metric':metric,'eventId':event,'fetchedAt':board['fetchedAt'],'cachedAt':board['fetchedEpoch'],'source':SOURCE,'feedUsage':meter,'sourceProvider':'fanlinewire','coverage':coverage}
  if time.time()-board['fetchedEpoch']>900:raise FeedError('FanLine Wire snapshot is too old. Saved prices are references only.')
  write(path,result);return result
 except FeedError as error:
  if not saved:raise
  state=read(CACHE/'usage.json') or {}
  return {**saved,**({'coverage':coverage} if 'coverage' in locals() else {}),'stale':True,'refreshError':str(error),'refreshErrorCode':error.code,'feedUsage':usage(state),'warning':str(error)+' Showing saved FanDuel prices.'}
